"""Prova que a camada global de cor (Onda 7) sai no video, com FFmpeg real.

Nao e teste unitario: sobe a suíte de verdade, cria projeto, sobe um clipe,
aplica o ajuste, exporta e le pixels do MP4. E o que separa "o filtro foi
gerado" de "o filtro aparece na tela".

Roda so aqui (precisa de FFmpeg e leva ~1 min):
    python .workbuddy-ai/verify_grade.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from editor_suite import ClipCreate, EditorSuite, GradePatch, ProjectCreate, RenderCreate  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

checks = 0
failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    global checks
    checks += 1
    if condition:
        print(f"  ok   {label}")
    else:
        failures.append(label)
        print(f"  FAIL {label} {detail}")


def run_ffmpeg(args: list[str]) -> None:
    proc = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou:\n{proc.stderr[-2000:]}")


def geometry(video: Path) -> tuple[int, int]:
    proc = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", str(video)],
        capture_output=True, text=True, check=True,
    )
    stream = json.loads(proc.stdout)["streams"][0]
    return int(stream["width"]), int(stream["height"])


def frame(video: Path, seconds: float) -> tuple[bytes, int, int]:
    width, height = geometry(video)
    proc = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error",
         "-ss", f"{seconds:.3f}", "-i", str(video),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("nao consegui ler um frame do resultado")
    return proc.stdout, width, height


def pixel(data: bytes, width: int, x: int, y: int) -> tuple[int, int, int]:
    index = (y * width + x) * 3
    return data[index], data[index + 1], data[index + 2]


def make_video(target: Path, color: str, extra: list[str] | None = None) -> None:
    run_ffmpeg([
        "-f", "lavfi", "-i", f"color=c={color}:s=320x240:d=2:r=24",
        *(extra or []),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(target),
    ])


def make_square_video(target: Path) -> None:
    """Fundo preto com um quadrado branco: prova o desfoque sem ambiguidade."""
    run_ffmpeg([
        "-f", "lavfi", "-i", "color=c=black:s=320x240:d=2:r=24",
        "-vf", "drawbox=x=120:y=80:w=80:h=80:color=white:t=fill",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(target),
    ])


class Harness:
    def __init__(self, root: Path):
        self.suite = EditorSuite(root / "editor", ffmpeg=FFMPEG, ffprobe=FFPROBE)

    def upload(self, project_id: str, video: Path) -> str:
        upload = SimpleNamespace(
            filename=video.name,
            content_type="video/mp4",
            file=open(video, "rb"),
        )
        try:
            asset = self.suite.add_upload(project_id, upload)
        finally:
            upload.file.close()
        return asset["assetId"]

    def project_with_clip(self, name: str, video: Path) -> tuple[dict, str]:
        project = self.suite.create_project(
            ProjectCreate(name=name, width=320, height=240, fps=24)
        )
        project_id = project["projectId"]
        asset_id = self.upload(project_id, video)
        current = self.suite.get_project(project_id)
        self.suite.add_clip(
            project_id,
            ClipCreate(
                expectedRevision=current["revision"],
                track="video",
                assetId=asset_id,
                sourceStart=0,
                sourceEnd=2,
            ),
        )
        return self.suite.get_project(project_id), project_id

    def export(self, project_id: str, grade: dict | None, text: str = "") -> Path:
        project = self.suite.get_project(project_id)
        if grade is not None:
            # `set_grade` mescla com o que ja existe (o painel manda so o que
            # mudou). Aqui cada passo tem de partir do neutro, senao o teste
            # do brilho herda a vinheta do passo anterior.
            project = self.suite.set_grade(
                project_id,
                GradePatch(expectedRevision=project["revision"], preset="neutro", **grade),
            )
        if text:
            project = self.suite.add_clip(
                project_id,
                ClipCreate(
                    expectedRevision=project["revision"],
                    track="text",
                    text=text,
                    timelineStart=0.1,
                    duration=1.5,
                ),
            )
        job = self.suite.start_render(
            project_id,
            RenderCreate(expectedRevision=project["revision"], profile="preview", encoder="cpu"),
        )
        deadline = time.time() + 120
        state = self.suite.get_job(job["jobId"])
        while time.time() < deadline:
            state = self.suite.get_job(job["jobId"])
            if state["status"] in {"completed", "failed", "canceled"}:
                break
            time.sleep(0.1)
        if state["status"] != "completed":
            raise RuntimeError(f"render falhou: {state}")
        result = state.get("result") or {}
        export = (result.get("export") or {}) if isinstance(result, dict) else {}
        export_id = export.get("exportId") or result.get("exportId")
        path, _meta = self.suite.export_path(project_id, export_id)
        return path


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="pemara-grade-"))
    suite_holder: list[Harness] = []
    try:
        print("1. insumos")
        color_video = work / "cor.mp4"
        square_video = work / "quadrado.mp4"
        make_video(color_video, "#4060a0")
        make_square_video(square_video)
        check("video colorido gerado", color_video.is_file())
        check("video do quadrado gerado", square_video.is_file())

        harness = Harness(work)
        suite_holder.append(harness)

        print("2. referencia: camada desligada")
        project, project_id = harness.project_with_clip("Cor", color_video)
        base_path = harness.export(project_id, {"enabled": False})
        base, width, height = frame(base_path, 1.0)
        centro_base = pixel(base, width, width // 2, height // 2)
        check(
            "sem ajuste o meio do quadro sai na cor original",
            centro_base[2] > centro_base[1] > centro_base[0],
            f"pixel={centro_base}",
        )

        print("3. brilho -0.3 escurece o video inteiro")
        path = harness.export(project_id, {"enabled": True, "brightness": -0.3})
        data, w, h = frame(path, 1.0)
        centro = pixel(data, w, w // 2, h // 2)
        check(
            "brilho negativo derruba os tres canais",
            sum(centro) < sum(centro_base) - 60,
            f"base={centro_base} ajustado={centro}",
        )

        print("4. saturacao 0 tira a cor (R=G=B)")
        path = harness.export(project_id, {"enabled": True, "saturation": 0.0})
        data, w, h = frame(path, 1.0)
        centro = pixel(data, w, w // 2, h // 2)
        check(
            "saturacao zero deixa o pixel cinza",
            max(centro) - min(centro) <= 6,
            f"pixel={centro}",
        )

        print("5. temperatura positiva aquece (sobe R, derruba B)")
        path = harness.export(project_id, {"enabled": True, "temperature": 1.0})
        data, w, h = frame(path, 1.0)
        centro = pixel(data, w, w // 2, h // 2)
        check(
            "quente: R sobe e B cai em relacao a referencia",
            centro[0] > centro_base[0] + 8 and centro[2] < centro_base[2] - 8,
            f"base={centro_base} ajustado={centro}",
        )

        print("6. vinheta escurece a borda e preserva o centro")
        path = harness.export(project_id, {"enabled": True, "vignette": 1.0})
        data, w, h = frame(path, 1.0)
        canto = pixel(data, w, 6, 6)
        meio = pixel(data, w, w // 2, h // 2)
        check(
            "canto fica bem mais escuro que o centro",
            sum(canto) < sum(meio) - 90,
            f"canto={canto} centro={meio}",
        )
        check(
            "centro nao e atingido pela vinheta",
            abs(sum(meio) - sum(centro_base)) < 60,
            f"base={centro_base} centro={meio}",
        )

        print("7. desfoque (video do quadrado)")
        square_project, square_id = harness.project_with_clip("Quadrado", square_video)
        reta_path = harness.export(square_id, {"enabled": False})
        reta, w, h = frame(reta_path, 1.0)
        # A faixa x=100..118 fica FORA do quadrado (x de 120 a 200) sobre
        # fundo preto. Com sigma 3 o vazamento e forte nos primeiros pixels
        # e praticamente nulo a 20 px -- medir num ponto so da falso negativo.
        def vazamento(data: bytes, width: int) -> int:
            return max(sum(pixel(data, width, x, 120)) for x in range(100, 119, 2))

        fora_reto = vazamento(reta, w)
        check("sem desfoque a faixa fora do quadrado e preta", fora_reto < 30, f"valor={fora_reto}")

        borrado_path = harness.export(square_id, {"enabled": True, "blur": 3.0})
        borrado, w, h = frame(borrado_path, 1.0)
        fora_borrado = vazamento(borrado, w)
        centro_quadrado = pixel(borrado, w, 160, 120)
        check(
            "com desfoque a luz do quadrado vaza para fora",
            fora_borrado > fora_reto + 30,
            f"reto={fora_reto} borrado={fora_borrado}",
        )
        check(
            "centro do quadrado continua claro apos o desfoque",
            sum(centro_quadrado) > 300,
            f"pixel={centro_quadrado}",
        )

        print("8. o texto NAO e atingido pela camada global")
        path = harness.export(
            square_id,
            {"enabled": True, "brightness": -0.6, "saturation": 0.0},
            text="LEGENDA",
        )
        data, w, h = frame(path, 1.0)
        fundo = pixel(data, w, 20, 20)
        # A legenda e desenhada em h*0.82; varre a faixa e pega o mais claro.
        faixa_y = int(h * 0.82)
        mais_claro = max(
            sum(pixel(data, w, x, faixa_y + 4)) for x in range(0, w, 2)
        )
        check(
            "fundo do video foi escurecido pelo ajuste",
            sum(fundo) < 40,
            f"pixel={fundo}",
        )
        check(
            "legenda continua clara por cima do ajuste",
            mais_claro > 450,
            f"mais_claro={mais_claro}",
        )

        print()
        print(f"{checks - len(failures)}/{checks} verificacoes OK")
        for item in failures:
            print(f"  falhou: {item}")
        return 1 if failures else 0
    finally:
        for harness in suite_holder:
            try:
                harness.suite.shutdown()
            except Exception:
                pass
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
