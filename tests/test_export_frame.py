"""Item 273: exportacao de um quadro da timeline (PNG/JPEG/TIFF).

Renderiza pelo MESMO grafo do export e confere o arquivo de verdade (magic
bytes e, no PNG, as dimensoes pelo FFprobe).
"""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    BatchExport,
    ClipCreate,
    FrameCreate,
    ProjectCreate,
    ReviewCopy,
    SelectionExport,
    SequenceDuplicate,
    SequenceExport,
    TimecodeOverlay,
    create_editor_router,
)

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _video(destino: Path, cor: str = "red") -> None:
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=c={cor}:s=160x120:d=2:r=25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", "2", str(destino),
        ],
        check=True, timeout=120,
    )


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _projeto_com_clipe(suite, tmp_path):
    pid = suite.create_project(
        ProjectCreate(name="FRAME", width=320, height=240, fps=25.0)
    )["projectId"]
    arquivo = tmp_path / "base.mp4"
    _video(arquivo)
    upload = SimpleNamespace(
        filename="base.mp4",
        content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset["assetId"],
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    return pid


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_export_frame_png(suite, tmp_path):
    pid = _projeto_com_clipe(suite, tmp_path)
    info = suite.export_frame(pid, FrameCreate(time=0.5, format="png"))
    arquivo = Path(info["path"])
    assert arquivo.is_file() and arquivo.stat().st_size > 0
    assert arquivo.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "nao e PNG"
    assert arquivo.suffix == ".png"
    assert info["bytes"] > 0


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
@pytest.mark.parametrize("formato", ["jpeg", "tiff"])
def test_export_frame_outros_formatos(suite, tmp_path, formato):
    pid = _projeto_com_clipe(suite, tmp_path)
    info = suite.export_frame(pid, FrameCreate(time=1.0, format=formato))
    arquivo = Path(info["path"])
    assert arquivo.is_file() and arquivo.stat().st_size > 0
    assert info["format"] == formato


@pytest.mark.skipif(not FFMPEG or not FFPROBE, reason="FFmpeg/FFprobe ausente")
def test_export_frame_tem_a_geometria_do_projeto(suite, tmp_path):
    pid = _projeto_com_clipe(suite, tmp_path)
    info = suite.export_frame(pid, FrameCreate(time=0.5, format="png"))
    saida = subprocess.run(
        [
            FFPROBE, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0", info["path"],
        ],
        capture_output=True, text=True, timeout=60,
    )
    assert saida.returncode == 0, saida.stderr
    largura, altura = [int(v) for v in saida.stdout.strip().split(",")[:2]]
    assert (largura, altura) == (320, 240)


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_export_frame_recusa_tempo_fora_da_timeline(suite, tmp_path):
    pid = _projeto_com_clipe(suite, tmp_path)
    with pytest.raises(EditorSuiteError) as caught:
        suite.export_frame(pid, FrameCreate(time=9.0, format="png"))
    assert caught.value.code == "INVALID_FRAME_TIME"


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_export_frame_pela_rota(suite, tmp_path):
    pid = _projeto_com_clipe(suite, tmp_path)
    router = create_editor_router(
        suite,
        is_internal_request=lambda request: request.headers.get("x-internal") == "1",
        forbidden_response=lambda: JSONResponse(status_code=403, content={"ok": False}),
    )
    app = FastAPI()
    app.include_router(router)
    cliente = TestClient(app)
    resposta = cliente.post(
        f"/api/editor/projects/{pid}/export-frame",
        json={"time": 0.5, "format": "png"},
        headers={"x-internal": "1"},
    )
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["ok"] is True
    assert Path(corpo["path"]).is_file()


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_export_frame_pelo_copiloto(suite, tmp_path):
    from copilot import tool_router

    pid = _projeto_com_clipe(suite, tmp_path)
    resultado = tool_router.call(
        suite, pid, "render.export_frame", {"time": 0.5, "format": "png"}
    )
    assert resultado["ok"] is True
    assert Path(resultado["path"]).is_file()


def _cinza(imagem: Path, largura: int, altura: int) -> bytes:
    saida = imagem.with_suffix(".gray")
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(imagem), "-pix_fmt", "gray", "-f", "rawvideo", str(saida),
        ],
        check=True, timeout=60,
    )
    return saida.read_bytes()


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_timecode_overlay_aparece_no_quadro(suite, tmp_path):
    """Item 236: o timecode queimado acende pixels que o preto nao tinha."""
    pid = suite.create_project(
        ProjectCreate(name="TC", width=320, height=240, fps=25.0)
    )["projectId"]
    arquivo = tmp_path / "preto.mp4"
    _video(arquivo, "black")
    upload = SimpleNamespace(
        filename="preto.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset["assetId"],
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )

    def brilhos(info):
        dados = _cinza(Path(info["path"]), 320, 240)
        return sum(
            1
            for y in range(120, 240)
            for x in range(160, 320)
            if dados[y * 320 + x] > 180
        )

    sem = brilhos(suite.export_frame(pid, FrameCreate(time=0.5, format="png")))
    suite.set_timecode(
        pid,
        TimecodeOverlay(
            expectedRevision=_rev(suite, pid), enabled=True, position="bottom-right"
        ),
    )
    com = brilhos(suite.export_frame(pid, FrameCreate(time=0.5, format="png")))
    assert sem == 0
    assert com > 10, f"o timecode nao apareceu (pixels claros={com})"


@pytest.mark.skipif(not FFMPEG or not FFPROBE, reason="FFmpeg/FFprobe ausente")
def test_export_review_copy_gera_arquivo_leve(suite, tmp_path):
    """Item 377: copia de revisao em 480p (a partir de uma fonte 640x360)."""
    pid = suite.create_project(
        ProjectCreate(name="REVIEW", width=640, height=360, fps=25.0)
    )["projectId"]
    arquivo = tmp_path / "base.mp4"
    _video(arquivo)
    upload = SimpleNamespace(
        filename="base.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset["assetId"],
            sourceStart=0.0,
            sourceEnd=1.0,
            timelineStart=0.0,
        ),
    )
    info = suite.export_review_copy(pid, ReviewCopy())
    arquivo_saida = Path(info["path"])
    assert arquivo_saida.is_file() and info["bytes"] > 0
    probe = subprocess.run(
        [
            FFPROBE, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "csv=p=0",
            str(arquivo_saida),
        ],
        capture_output=True, text=True, timeout=60,
    )
    largura, altura = [int(v) for v in probe.stdout.strip().split(",")[:2]]
    assert (largura, altura) == (480, 270)


@pytest.mark.skipif(not FFMPEG or not FFPROBE, reason="FFmpeg/FFprobe ausente")
def test_export_selected_clips_rebasa_e_exporta(suite, tmp_path):
    """Item 271: so o clipe escolhido entra, re-baseado para o tempo 0."""
    pid = suite.create_project(
        ProjectCreate(name="SEL", width=640, height=360, fps=25.0)
    )["projectId"]
    arquivo = tmp_path / "base.mp4"
    _video(arquivo, "blue")
    upload = SimpleNamespace(
        filename="base.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    for inicio in (0.0, 3.0):
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=_rev(suite, pid),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=inicio,
            ),
        )
    segundo = max(
        suite.get_project(pid)["clips"], key=lambda c: c["timelineStart"]
    )["clipId"]
    info = suite.export_selected_clips(
        pid, SelectionExport(clipIds=[segundo])
    )
    assert Path(info["path"]).is_file()
    assert info["clips"] == 1
    probe = subprocess.run(
        [
            FFPROBE, "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", info["path"],
        ],
        capture_output=True, text=True, timeout=60,
    )
    assert abs(float(probe.stdout.strip()) - 1.0) < 0.2, probe.stdout


@pytest.mark.skipif(not FFMPEG or not FFPROBE, reason="FFmpeg/FFprobe ausente")
def test_export_sequence_especifica(suite, tmp_path):
    """Item 272: exporta uma sequencia pelo id (a copia, nao a ativa)."""
    pid = suite.create_project(
        ProjectCreate(name="SEQ", width=640, height=360, fps=25.0)
    )["projectId"]
    arquivo = tmp_path / "base.mp4"
    _video(arquivo)
    upload = SimpleNamespace(
        filename="base.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset["assetId"],
            sourceStart=0.0,
            sourceEnd=1.0,
            timelineStart=0.0,
        ),
    )
    original = suite.list_sequences(pid)["activeSequenceId"]
    suite.duplicate_sequence(
        pid,
        SequenceDuplicate(expectedRevision=_rev(suite, pid), sequenceId=original),
    )
    copia = next(
        s["sequenceId"]
        for s in suite.list_sequences(pid)["items"]
        if s["sequenceId"] != original
    )
    info = suite.export_sequence(pid, SequenceExport(sequenceId=copia))
    assert Path(info["path"]).is_file() and info["bytes"] > 0
    assert info["sequenceId"] == copia

    with pytest.raises(EditorSuiteError) as caught:
        suite.export_sequence(pid, SequenceExport(sequenceId="naoexiste"))
    assert caught.value.code == "SEQUENCE_NOT_FOUND"


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_batch_export_duas_sequencias(suite, tmp_path):
    """Item 270: exporta varias sequencias e reporta cada arquivo."""
    pid = suite.create_project(
        ProjectCreate(name="BATCH", width=640, height=360, fps=25.0)
    )["projectId"]
    arquivo = tmp_path / "base.mp4"
    _video(arquivo)
    upload = SimpleNamespace(
        filename="base.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset["assetId"],
            sourceStart=0.0,
            sourceEnd=1.0,
            timelineStart=0.0,
        ),
    )
    original = suite.list_sequences(pid)["activeSequenceId"]
    suite.duplicate_sequence(
        pid,
        SequenceDuplicate(expectedRevision=_rev(suite, pid), sequenceId=original),
    )
    ids = [s["sequenceId"] for s in suite.list_sequences(pid)["items"]]
    info = suite.batch_export_sequences(pid, BatchExport(sequenceIds=ids))
    assert info["count"] == len(ids)
    assert info["errors"] == []
    for exportado in info["exports"]:
        assert Path(exportado["path"]).is_file()


def test_export_frame_modelo_recusa_formato_desconhecido():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        FrameCreate(time=0.0, format="webp")
