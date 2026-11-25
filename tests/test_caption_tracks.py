"""Item 122: legendas em faixa PROPRIA (caption track).

A legenda nao divide mais a faixa de texto (cartoes do usuario): ela nasce numa
faixa de tipo "caption", criada sob demanda. Estes testes cobrem o modelo de
faixa, o nao-vazamento para a faixa de texto e a retrocompatibilidade com
projetos antigos (legenda do ASR gravada na faixa "text").

Sem FFmpeg: o projeto e manipulado pelo nucleo.
"""

from __future__ import annotations

import json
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
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    ClipMoveTrack,
    ProjectCreate,
    TrackCreate,
)

SEIS_PADRAO = ["video", "overlay", "text", "voice", "music", "sfx"]


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="LEGENDAS"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _add_texto(suite, pid, track, text, start=0.0, duration=1.0):
    return suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track=track,
            text=text,
            timelineStart=start,
            duration=duration,
        ),
    )


def _clips(suite, pid, track):
    return [
        c for c in suite.get_project(pid)["clips"] if c.get("track") == track
    ]


def test_legenda_ganha_faixa_propria(suite):
    pid = _pid(suite)
    _add_texto(suite, pid, "caption", "Ola legenda")
    loaded = suite.get_project(pid)
    kinds = [t["kind"] for t in loaded["tracks"]]
    assert kinds.count("caption") == 1, kinds
    clip = _clips(suite, pid, "caption")[0]
    lane = next(
        t for t in loaded["tracks"] if t["trackId"] == clip["trackId"]
    )
    assert lane["kind"] == "caption"
    # Nao caiu na faixa de texto nem criou legenda "text".
    assert not _clips(suite, pid, "text")


def test_sem_legenda_nao_cria_faixa_extra(suite):
    pid = _pid(suite)
    kinds = [t["kind"] for t in suite.get_project(pid)["tracks"]]
    assert kinds == SEIS_PADRAO


def test_legenda_e_texto_ficam_separados(suite):
    pid = _pid(suite)
    _add_texto(suite, pid, "text", "Cartao do usuario")
    _add_texto(suite, pid, "caption", "Fala transcrita")
    legenda = _clips(suite, pid, "caption")[0]
    cartao = _clips(suite, pid, "text")[0]
    assert legenda["trackId"] != cartao["trackId"]
    assert legenda["text"] == "Fala transcrita"
    assert cartao["text"] == "Cartao do usuario"


def test_legenda_nao_se_move_para_faixa_de_texto(suite):
    pid = _pid(suite)
    _add_texto(suite, pid, "caption", "Fala")
    legenda = _clips(suite, pid, "caption")[0]
    with pytest.raises(EditorSuiteError) as caught:
        suite.move_clip_to_track(
            pid,
            legenda["clipId"],
            ClipMoveTrack(expectedRevision=_rev(suite, pid), trackId="text"),
        )
    assert caught.value.code == "TRACK_KIND_MISMATCH"


def test_segunda_faixa_de_legenda_e_destino_valido(suite):
    pid = _pid(suite)
    _add_texto(suite, pid, "caption", "Fala")
    suite.add_track(
        pid, TrackCreate(expectedRevision=_rev(suite, pid), kind="caption")
    )
    legenda = _clips(suite, pid, "caption")[0]
    destino = next(
        t["trackId"]
        for t in suite.get_project(pid)["tracks"]
        if t["kind"] == "caption" and t["trackId"] != legenda["trackId"]
    )
    suite.move_clip_to_track(
        pid,
        legenda["clipId"],
        ClipMoveTrack(expectedRevision=_rev(suite, pid), trackId=destino),
    )
    movida = _clips(suite, pid, "caption")[0]
    assert movida["trackId"] == destino


def test_faixa_de_legenda_se_auto_repara_em_json_editado(suite):
    """Projeto com clipe de legenda mas SEM a faixa: o save/decorate cria a
    faixa em vez de deixar o clipe apontando para o vazio."""
    pid = _pid(suite)
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project["clips"].append(
        {
            "clipId": "c" * 32,
            "track": "caption",
            "assetId": None,
            "text": "Legenda orfa",
            "timelineStart": 0.0,
            "duration": 1.0,
        }
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    loaded = suite.get_project(pid)
    assert any(t["kind"] == "caption" for t in loaded["tracks"])
    orfa = next(c for c in loaded["clips"] if c["clipId"] == "c" * 32)
    assert any(t["trackId"] == orfa["trackId"] for t in loaded["tracks"])


def test_legenda_antiga_na_faixa_texto_continua_valida(suite):
    """Retrocompatibilidade: projetos anteriores a item 122 gravaram a legenda
    do ASR na faixa "text". Ela continua editavel e estilizavel."""
    pid = _pid(suite)
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project["clips"].append(
        {
            "clipId": "d" * 32,
            "track": "text",
            "assetId": None,
            "text": "Fala antiga",
            "timelineStart": 0.0,
            "duration": 1.0,
            "generatedBy": "offline_cpu_asr",
        }
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    loaded = suite.get_project(pid)
    antiga = next(c for c in loaded["clips"] if c["clipId"] == "d" * 32)
    assert antiga["track"] == "text"
    # Ainda pode receber estilo de legenda (item 121).
    suite.set_caption_style(
        pid, ["d" * 32], {"position": "top"}, loaded["revision"]
    )
    estilo = next(
        c for c in suite.get_project(pid)["clips"] if c["clipId"] == "d" * 32
    )
    assert estilo["captionStyle"]["position"] == "top"
