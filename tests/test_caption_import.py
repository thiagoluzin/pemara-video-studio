"""Item 123: importacao de legendas (SRT/VTT/ASS/SSA) pelo nucleo.

Sem FFmpeg e sem disco de midia: cria o projeto, importa o texto do arquivo
e confere que os clipes nascem na faixa de legendas com tempo/estilo certos.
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
from editor_suite import CaptionImport, ClipCreate, ProjectCreate  # noqa: E402

SRT = (
    "1\n00:00:01,000 --> 00:00:02,500\nOla mundo\n\n"
    "2\n00:00:03,000 --> 00:00:04,000\nTchau\n"
)
VTT = (
    "WEBVTT\n\n00:00:10.000 --> 00:00:11.000\nSegundo arquivo\n"
)
ASS = (
    "[Events]\n"
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    "Dialogue: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,,{\\i1}Importado{\\i0}\\NASS\n"
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="IMPORT"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _import(suite, pid, filename, content, **extra):
    return suite.import_captions(
        pid,
        CaptionImport(
            expectedRevision=_rev(suite, pid),
            filename=filename,
            content=content,
            **extra,
        ),
    )


def _captions(suite, pid):
    return [
        c for c in suite.get_project(pid)["clips"] if c.get("track") == "caption"
    ]


def test_import_srt_cria_clipes_na_faixa_caption(suite):
    pid = _pid(suite)
    info = _import(suite, pid, "fala.srt", SRT)
    assert info["format"] == "srt"
    assert info["imported"] == 2
    loaded = suite.get_project(pid)
    caps = _captions(suite, pid)
    assert [c["text"] for c in caps] == ["Ola mundo", "Tchau"]
    assert caps[0]["timelineStart"] == 1.0
    assert caps[0]["duration"] == 1.5
    assert caps[1]["timelineStart"] == 3.0
    assert all(c["generatedBy"] == "caption_import" for c in caps)
    assert all(c["label"] == "fala.srt" for c in caps)
    assert all(c["captionStyle"] for c in caps)
    # Faixa de legenda criada e os ids batem.
    assert any(t["kind"] == "caption" for t in loaded["tracks"])
    assert {c["clipId"] for c in caps} == set(info["captionClipIds"])


def test_import_desloca_com_timeline_start(suite):
    pid = _pid(suite)
    _import(suite, pid, "fala.srt", SRT, timelineStart=10.0)
    caps = _captions(suite, pid)
    assert caps[0]["timelineStart"] == 11.0
    assert caps[1]["timelineStart"] == 13.0


def test_import_vtt_e_ass(suite):
    pid = _pid(suite)
    _import(suite, pid, "b.vtt", VTT)
    _import(suite, pid, "c.ass", ASS)
    caps = _captions(suite, pid)
    assert [c["text"] for c in caps] == ["Importado\nASS", "Segundo arquivo"]
    assert {c["label"] for c in caps} == {"b.vtt", "c.ass"}


def test_import_substitui_automaticas_sem_mexer_no_texto(suite):
    pid = _pid(suite)
    # Uma legenda "automatica" previa + um cartao de texto do usuario.
    _import(suite, pid, "antiga.srt", SRT)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="text",
            text="Cartao do usuario",
            timelineStart=0.0,
            duration=1.0,
        ),
    )
    info = _import(suite, pid, "nova.vtt", VTT, replaceExisting=True)
    assert info["imported"] == 1
    caps = _captions(suite, pid)
    assert [c["text"] for c in caps] == ["Segundo arquivo"]
    assert all(c["label"] == "nova.vtt" for c in caps)
    # O cartao do usuario continua intacto.
    textos = [c["text"] for c in suite.get_project(pid)["clips"] if c["track"] == "text"]
    assert textos == ["Cartao do usuario"]


def test_reimportar_sem_replace_acrescenta(suite):
    pid = _pid(suite)
    _import(suite, pid, "um.srt", SRT)
    _import(suite, pid, "dois.vtt", VTT)
    assert len(_captions(suite, pid)) == 3


def test_import_por_formato_forcado(suite):
    pid = _pid(suite)
    # Sem extensao conhecida: o formato forcado decide o parser.
    info = _import(suite, pid, "legenda", SRT, format="srt")
    assert info["format"] == "srt"
    assert info["imported"] == 2


def test_caption_import_is_one_history_action_and_restores_replaced_captions(suite):
    from copilot.task_groups import get_history
    from editor_core.edit_commands import EditCommandManager
    pid = _pid(suite)
    old = _import(suite, pid, "first.srt", SRT)
    history = get_history(suite)
    manager = EditCommandManager(suite, history)
    assert manager.can_undo(pid)
    first = suite.get_edit_state(pid)
    _import(suite, pid, "second.vtt", VTT, replaceExisting=True)
    second = suite.get_edit_state(pid)
    assert len(manager.describe_stack(pid)) == 2
    assert len(_captions(suite,pid)) == 1
    assert manager.undo(pid)["label"] == "Importar legendas"
    assert suite.get_edit_state(pid)["clips"] == first["clips"]
    assert manager.redo(pid)["label"] == "Importar legendas"
    assert suite.get_edit_state(pid)["clips"] == second["clips"]
    assert suite.get_project(pid)["revision"] > first["revision"]
    assert old["captionClipIds"]


def test_failed_caption_import_preserves_project_and_history(suite):
    from copilot.task_groups import get_history
    from editor_core.edit_commands import EditCommandManager
    pid = _pid(suite)
    _import(suite,pid,"first.srt",SRT)
    manager = EditCommandManager(suite,get_history(suite))
    before = suite._project_path(pid).read_bytes()
    stack = manager.describe_stack(pid)
    from editor_core.common import EditorSuiteError
    with pytest.raises(EditorSuiteError) as error:
        _import(suite,pid,"broken.srt","no timestamps",replaceExisting=True)
    assert error.value.code == "EMPTY_CAPTION_FILE"
    assert suite._project_path(pid).read_bytes() == before
    assert manager.describe_stack(pid) == stack
