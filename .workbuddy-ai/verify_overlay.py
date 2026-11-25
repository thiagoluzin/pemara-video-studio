"""Prova que a sobreposicao (Onda 6) sai no video, com FFmpeg real.

Nao e teste unitario: gera um video vermelho, um PNG com transparencia,
monta o grafo por `editor_core.overlay_graph` e le pixels do arquivo final
para conferir posicao, opacidade e a janela de tempo do `enable`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from editor_core.overlay_graph import build_overlay_graph, overlay_spec_params  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

WIDTH, HEIGHT = 640, 360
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


def frame_rgb(video: Path, seconds: float) -> bytes:
    proc = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error",
            "-ss", f"{seconds:.3f}", "-i", str(video),
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("nao consegui ler um frame do resultado")
    return proc.stdout


def pixel(data: bytes, x: int, y: int) -> tuple[int, int, int]:
    index = (y * WIDTH + x) * 3
    return data[index], data[index + 1], data[index + 2]


def has_alpha(png: Path) -> bool:
    proc = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=pix_fmt", "-of", "csv=p=0", str(png)],
        capture_output=True, text=True,
    )
    return "a" in proc.stdout.strip()


def build_assets(work: Path) -> tuple[Path, Path]:
    base = work / "base.mp4"
    run_ffmpeg([
        "-f", "lavfi", "-i", f"color=c=red:s={WIDTH}x{HEIGHT}:r=30:d=3",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(base),
    ])
    logo = work / "logo.png"
    # Quadrado verde de 60x60 no meio de uma tela 120x120 transparente. O
    # alpha tem de ser escrito por `geq`: o `drawbox` sobre um canvas
    # `color@0.0` desenha a cor mas deixa alpha 0 em todo mundo (a primeira
    # versao deste teste passava por um PNG 100% invisivel).
    run_ffmpeg([
        "-f", "lavfi", "-i", "color=c=green:s=120x120",
        "-vf",
        "format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        "a='255*between(X,30,89)*between(Y,30,89)'",
        "-frames:v", "1", str(logo),
    ])
    return base, logo


def render(work: Path, base: Path, logo: Path, spec: dict, name: str) -> Path:
    filters, out_label = build_overlay_graph([spec], "0:v", WIDTH)
    target = work / name
    run_ffmpeg([
        "-i", str(base),
        "-loop", "1", "-t", "2", "-i", str(logo),
        "-filter_complex", ";".join(filters),
        "-map", f"[{out_label}]",
        "-t", "3",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(target),
    ])
    return target


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="pemara-overlay-"))
    try:
        print("1. insumos (video vermelho + PNG com transparencia)")
        base, logo = build_assets(work)
        check("base gerada", base.is_file())
        check("PNG gerado com canal alpha", logo.is_file() and has_alpha(logo))

        print("2. sobreposicao no canto inferior direito, 25% do quadro, 60% de opacidade")
        spec = {
            "input": 1, "start": 0.5, "end": 2.5,
            **overlay_spec_params({
                "overlayX": 0.97, "overlayY": 0.97,
                "overlayScale": 0.25, "overlayOpacity": 0.6,
                "overlayAnimation": "none",
            }),
        }
        out = render(work, base, logo, spec, "canto.mp4")
        check("render concluido", out.is_file() and out.stat().st_size > 0)

        # scale 0.25 de 640 = 160 px de largura (e 160 de altura para um PNG quadrado)
        left = round((WIDTH - 160) * 0.97)
        top = round((HEIGHT - 160) * 0.97)
        dentro = pixel(frame_rgb(out, 1.0), left + 80, top + 80)
        fora = pixel(frame_rgb(out, 0.2), left + 80, top + 80)
        borda = pixel(frame_rgb(out, 1.0), left + 10, top + 10)

        # O `green` do lavfi e (0,128,0). Com 60% de opacidade sobre vermelho
        # (253,0,0) o esperado e R=0.4*253=101 e G=0.6*128=77.
        check(
            "dentro da janela o pixel fica verde (opacidade aplicada)",
            abs(dentro[0] - 101) < 25 and abs(dentro[1] - 77) < 25 and dentro[2] < 40,
            f"pixel={dentro}",
        )
        check(
            "fora da janela o pixel continua vermelho (enable respeitado)",
            fora[0] > 200 and fora[1] < 40 and fora[2] < 40,
            f"pixel={fora}",
        )
        check(
            "borda transparente do PNG deixa o fundo aparecer",
            borda[0] > 200 and borda[1] < 40,
            f"pixel={borda}",
        )

        print("3. sobreposicao cobrindo o video todo, encostada na borda direita")
        spec_full = {
            "input": 1, "start": 0.0, "end": 3.0,
            **overlay_spec_params({
                "overlayX": 1.0, "overlayY": 0.0,
                "overlayScale": 0.5, "overlayOpacity": 1.0,
                "overlayAnimation": "fade",
            }),
        }
        out_full = render(work, base, logo, spec_full, "faixa.mp4")
        # scale 0.5 de 640 = 320 -> 320x320; x=(640-320)*1.0=320; y=0
        centro = pixel(frame_rgb(out_full, 1.5), 320 + 160, 160)
        canto_esq = pixel(frame_rgb(out_full, 1.5), 20, 160)
        check(
            "logo 50% do quadro encosta na direita (x=1)",
            centro[0] < 60 and centro[1] > 100,
            f"pixel={centro}",
        )
        check(
            "resto do quadro continua vermelho",
            canto_esq[0] > 200 and canto_esq[1] < 40,
            f"pixel={canto_esq}",
        )

        print()
        print(f"{checks - len(failures)}/{checks} verificacoes OK")
        for item in failures:
            print(f"  falhou: {item}")
        return 1 if failures else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
