"""Item 124: exportacao de legendas (SRT/VTT/ASS/SSA) pelo nucleo.

Sem FFmpeg: importa um SRT, exporta nos 4 formatos e confere o arquivo pelo
proprio parser (ida e volta), alem dos filtros de origem (cartao de texto).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.caption_formats import parse_caption_text  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import CaptionExport, CaptionImport, ClipCreate, ProjectCreate  # noqa: E402

SRT = (
    "1\n00:00:01,000 --> 00:00:02,500\nOla mundo\n\n"
    "2\n00:00:03,000 --> 00:00:04,000\nTchau\n"
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="EXPORT"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _com_legendas(suite):
    pid = _pid(suite)
    suite.import_captions(
        pid,
        CaptionImport(
            expectedRevision=_rev(suite, pid), filename="fala.srt", content=SRT
        ),
    )
    return pid


def test_export_srt_escreve_e_volta(suite, tmp_path):
    pid = _com_legendas(suite)
    destino = tmp_path / "saida.srt"
    info = suite.export_captions(
        pid, CaptionExport(filename="saida.srt", destination=str(destino))
    )
    assert info["format"] == "srt"
    assert info["count"] == 2
    assert info["bytes"] > 0
    assert destino.is_file()
    voltou = parse_caption_text("saida.srt", destino.read_text(encoding="utf-8"))
    assert [s["text"] for s in voltou["segments"]] == ["Ola mundo", "Tchau"]


def test_export_vtt_ass_ssa(suite, tmp_path):
    pid = _com_legendas(suite)
    for ext, esperado in (("vtt", "vtt"), ("ass", "ass"), ("ssa", "ssa")):
        destino = tmp_path / f"saida.{ext}"
        info = suite.export_captions(
            pid, CaptionExport(filename=f"saida.{ext}", destination=str(destino))
        )
        assert info["format"] == esperado
        texto = destino.read_text(encoding="utf-8")
        voltou = parse_caption_text(destino.name, texto)
        assert [s["text"] for s in voltou["segments"]] == ["Ola mundo", "Tchau"]


def test_export_formato_explicito_vence_a_extensao(suite, tmp_path):
    pid = _com_legendas(suite)
    destino = tmp_path / "sem_extensao"
    info = suite.export_captions(
        pid,
        CaptionExport(filename="x", destination=str(destino), format="vtt"),
    )
    assert info["format"] == "vtt"
    assert destino.read_text(encoding="utf-8").startswith("WEBVTT")


def test_export_cria_pasta_de_destino(suite, tmp_path):
    pid = _com_legendas(suite)
    destino = tmp_path / "nova" / "sub" / "saida.srt"
    suite.export_captions(
        pid, CaptionExport(filename="saida.srt", destination=str(destino))
    )
    assert destino.is_file()


def test_export_sem_legendas_levanta(suite, tmp_path):
    pid = _pid(suite)
    with pytest.raises(EditorSuiteError) as caught:
        suite.export_captions(
            pid,
            CaptionExport(
                filename="x.srt", destination=str(tmp_path / "x.srt")
            ),
        )
    assert caught.value.code == "NO_CAPTIONS_TO_EXPORT"


def test_export_ignora_cartao_de_texto_por_padrao(suite, tmp_path):
    pid = _com_legendas(suite)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="text",
            text="Cartao qualquer",
            timelineStart=0.0,
            duration=1.0,
        ),
    )
    destino = tmp_path / "saida.srt"
    suite.export_captions(
        pid, CaptionExport(filename="saida.srt", destination=str(destino))
    )
    texto = destino.read_text(encoding="utf-8")
    assert "Cartao qualquer" not in texto
    # Com includeTextTrack, o cartao entra.
    suite.export_captions(
        pid,
        CaptionExport(
            filename="tudo.srt",
            destination=str(tmp_path / "tudo.srt"),
            includeTextTrack=True,
        ),
    )
    assert "Cartao qualquer" in (tmp_path / "tudo.srt").read_text(encoding="utf-8")


def test_write_caption_sidecar_grava_ao_lado_do_video(suite, tmp_path):
    # Item 126: o sidecar nasce ao lado do video, com a mesma raiz.
    pid = _com_legendas(suite)
    projeto = suite.get_project(pid)
    video = tmp_path / "filme.mp4"
    video.write_bytes(b"fake")
    info = suite.write_caption_sidecar(projeto, video, "vtt")
    assert info is not None
    assert info["format"] == "vtt" and info["count"] == 2
    destino = tmp_path / "filme.vtt"
    assert destino.is_file()
    assert destino.read_text(encoding="utf-8").startswith("WEBVTT")


def test_write_caption_sidecar_sem_legenda_nao_gera(suite, tmp_path):
    pid = _pid(suite)
    projeto = suite.get_project(pid)
    assert suite.write_caption_sidecar(projeto, tmp_path / "x.mp4", "srt") is None
    assert not (tmp_path / "x.srt").exists()


def test_write_caption_sidecar_formato_invalido_nao_gera(suite, tmp_path):
    pid = _com_legendas(suite)
    projeto = suite.get_project(pid)
    assert suite.write_caption_sidecar(projeto, tmp_path / "x.mp4", "txt") is None
    assert not (tmp_path / "x.txt").exists()
