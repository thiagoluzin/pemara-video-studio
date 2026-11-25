"""Trilhas (faixas) multiplas -- item 8 do plano Premiere/PVS Professional.

Cobre o modelo de fundo: faixas ilimitadas de video/audio, retrocompatibilidade
com projetos que nao tem ``tracks``, mover clipe entre faixas respeitando o
tipo de midia, e a ordem de exibicao por faixa.

Sem FFmpeg: os assets sao injetados direto no JSON do projeto.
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

from pydantic import ValidationError  # noqa: E402

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    ClipMoveTrack,
    ProjectCreate,
    TrackCreate,
    TrackDelete,
    TrackPatch,
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    project = s.create_project(ProjectCreate(name="TRACKS"))
    yield s, project["projectId"]
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _inject_asset(suite, pid, asset_id, kind, duration):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": kind, "duration": duration, "name": f"{asset_id}.x"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")


def _tracks(suite, pid):
    return suite.get_project(pid).get("tracks", [])


def _find_clip(suite, pid, clip_id):
    for clip in suite.get_project(pid).get("clips", []):
        if clip.get("clipId") == clip_id:
            return clip
    return None


def test_default_tracks_present(suite):
    s, pid = suite
    tracks = _tracks(s, pid)
    ids = [t["trackId"] for t in tracks]
    # Seis faixas padrao, uma por tipo; o trackId padrao == tipo (retrocompat).
    assert ids == ["video", "overlay", "text", "voice", "music", "sfx"]
    assert all(t["kind"] == t["trackId"] for t in tracks)
    assert [t["index"] for t in tracks] == [0, 1, 2, 3, 4, 5]


def test_add_video_lane(suite):
    s, pid = suite
    out = s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="video"))
    tracks = out["tracks"]
    assert len(tracks) == 7
    new = next(t for t in tracks if t["trackId"] == "video:2")
    assert new["kind"] == "video"
    assert new["name"] == "V2"
    # A nova faixa entra logo abaixo da V1 (mesmo tipo, ordem de exibicao).
    assert new["index"] == 1


def test_add_track_invalid_kind(suite):
    """Tipo invalido e barrado na FRONTEIRA (Literal do Pydantic)."""
    s, pid = suite
    with pytest.raises(ValidationError):
        TrackCreate(expectedRevision=_rev(s, pid), kind="wat")


def test_remove_empty_lane(suite):
    s, pid = suite
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="video"))
    assert len(_tracks(s, pid)) == 7
    s.remove_track(pid, "video:2", _rev(s, pid))
    assert [t["trackId"] for t in _tracks(s, pid)] == [
        "video", "overlay", "text", "voice", "music", "sfx",
    ]


def test_remove_non_empty_lane_refused(suite):
    s, pid = suite
    _inject_asset(s, pid, "fakevid01", "video", 10.0)
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="video"))
    s.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(s, pid), track="video", trackId="video:2",
            assetId="fakevid01", timelineStart=0.0,
        ),
    )
    with pytest.raises(EditorSuiteError):
        s.remove_track(pid, "video:2", _rev(s, pid))
    # A faixa continua la.
    assert any(t["trackId"] == "video:2" for t in _tracks(s, pid))


def test_patch_track_rename_lock_reorder(suite):
    s, pid = suite
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="music"))
    new_id = "music:2"
    out = s.patch_track(
        pid,
        new_id,
        TrackPatch(expectedRevision=_rev(s, pid), name="Trilha MSG", locked=True, index=0),
    )
    track = next(t for t in out["tracks"] if t["trackId"] == new_id)
    assert track["name"] == "Trilha MSG"
    assert track["locked"] is True
    # index=0 a colocou no topo da ordem de exibicao.
    assert track["index"] == 0
    assert out["tracks"][0]["trackId"] == new_id


def test_patch_track_volume_e_pan(suite):
    """Itens 58/59: ganho e pan da faixa (mesa de audio)."""
    s, pid = suite
    out = s.patch_track(
        pid,
        "music",
        TrackPatch(expectedRevision=_rev(s, pid), volume=0.4, pan=-0.5),
    )
    track = next(t for t in out["tracks"] if t["trackId"] == "music")
    assert track["volume"] == pytest.approx(0.4)
    assert track["pan"] == pytest.approx(-0.5)


def test_patch_track_recusa_volume_e_pan_fora_da_faixa(suite):
    """Fora da faixa o FFmpeg recusaria o filtro: a gravacao barra, nao clamp silencioso."""
    s, pid = suite
    with pytest.raises(ValidationError):
        TrackPatch(expectedRevision=_rev(s, pid), volume=99.0)
    with pytest.raises(ValidationError):
        TrackPatch(expectedRevision=_rev(s, pid), pan=-5.0)
    # A faixa segue intacta: nada foi gravado.
    track = next(t for t in _tracks(s, pid) if t["trackId"] == "music")
    assert track["volume"] == pytest.approx(1.0)
    assert track["pan"] == pytest.approx(0.0)


def test_patch_track_pan_nos_extremos(suite):
    """-1 = todo esquerda, +1 = todo direita, 0 = centro."""
    s, pid = suite
    for valor in (-1.0, 0.0, 1.0):
        out = s.patch_track(
            pid,
            "music",
            TrackPatch(expectedRevision=_rev(s, pid), pan=valor),
        )
        track = next(t for t in out["tracks"] if t["trackId"] == "music")
        assert track["pan"] == pytest.approx(valor)


def test_desfazer_devolve_a_faixa(suite):
    """REGRESSAO: o snapshot do historico nao levava `tracks`.

    Mudo/solo/ganho/pan da faixa entravam na pilha (a revisao subia) mas o
    CTRL+Z restaurava so os clipes -- a faixa ficava como estava. O usuario
    via "desfazer" na lista e nada voltar.
    """
    s, pid = suite
    from copilot.task_groups import get_history
    from editor_core.edit_commands import EditCommandManager, SetTrackFieldsCommand

    cmd = EditCommandManager(s, get_history(s))
    s.patch_track(pid, "music", TrackPatch(expectedRevision=_rev(s, pid), volume=1.0))
    cmd.execute(pid, SetTrackFieldsCommand(track_id="music", fields={"muted": True}))
    cmd.execute(pid, SetTrackFieldsCommand(track_id="music", fields={"volume": 0.25}))
    faixa = next(t for t in s.get_project(pid)["tracks"] if t["trackId"] == "music")
    assert faixa["muted"] is True
    assert faixa["volume"] == pytest.approx(0.25)

    cmd.undo(pid)
    faixa = next(t for t in s.get_project(pid)["tracks"] if t["trackId"] == "music")
    assert faixa["volume"] == pytest.approx(1.0), "ganho da faixa nao voltou"
    assert faixa["muted"] is True

    cmd.undo(pid)
    faixa = next(t for t in s.get_project(pid)["tracks"] if t["trackId"] == "music")
    assert faixa["muted"] is False, "mudo da faixa nao voltou"


def test_desfazer_devolve_a_lista_de_faixas(suite):
    """Criar faixa e edicao: coberta pelo historico, tem de voltar no CTRL+Z.

    Mesma raiz do teste anterior -- o snapshot sem `tracks` fazia o desfazer
    devolver os clipes e manter a faixa nova no lugar.
    """
    s, pid = suite
    from copilot.task_groups import get_history
    from editor_core.edit_commands import EditCommandManager

    history = get_history(s)
    cmd = EditCommandManager(s, history)
    antes = [t["trackId"] for t in s.get_project(pid)["tracks"]]

    before = history.capture(s, pid)
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="music"))
    history.commit(s, pid, "Nova faixa", before)
    assert len(s.get_project(pid)["tracks"]) == len(antes) + 1

    cmd.undo(pid)
    assert [t["trackId"] for t in s.get_project(pid)["tracks"]] == antes


def test_move_clip_to_lane(suite):
    s, pid = suite
    _inject_asset(s, pid, "fakevid02", "video", 10.0)
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="video"))
    clip = s.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(s, pid), track="video", assetId="fakevid02",
            timelineStart=1.0,
        ),
    )
    clip_id = clip["clips"][-1]["clipId"]
    out = s.move_clip_to_track(
        pid,
        clip_id,
        ClipMoveTrack(expectedRevision=_rev(s, pid), trackId="video:2", timelineStart=2.0),
    )
    moved = next(c for c in out["clips"] if c["clipId"] == clip_id)
    assert moved["trackId"] == "video:2"
    assert moved["track"] == "video"  # o tipo de midia nao muda
    assert moved["timelineStart"] == 2.0


def test_move_clip_kind_mismatch_refused(suite):
    s, pid = suite
    _inject_asset(s, pid, "fakevid03", "video", 10.0)
    clip = s.add_clip(
        pid,
        ClipCreate(expectedRevision=_rev(s, pid), track="video", assetId="fakevid03"),
    )
    clip_id = clip["clips"][-1]["clipId"]
    with pytest.raises(EditorSuiteError):
        s.move_clip_to_track(
            pid,
            clip_id,
            ClipMoveTrack(expectedRevision=_rev(s, pid), trackId="voice"),
        )
    # O clipe continua na faixa de video.
    assert _find_clip(s, pid, clip_id)["trackId"] == "video"


def test_backward_compat_old_project(suite):
    s, pid = suite
    _inject_asset(s, pid, "fakevid04", "video", 10.0)
    s.add_clip(
        pid,
        ClipCreate(expectedRevision=_rev(s, pid), track="video", assetId="fakevid04"),
    )
    # Remove a chave `tracks` do projeto gravado (projeto antigo).
    path = s.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.pop("tracks", None)
    path.write_text(json.dumps(project), encoding="utf-8")
    # Ao reler, as faixas padrao sao recriadas e o clipe ganha trackId.
    reloaded = s.get_project(pid)
    assert [t["trackId"] for t in reloaded["tracks"]] == [
        "video", "overlay", "text", "voice", "music", "sfx",
    ]
    clip = reloaded["clips"][0]
    assert clip["trackId"] == "video"


def test_reflow_order_by_lane(suite):
    s, pid = suite
    _inject_asset(s, pid, "fakevid05", "video", 10.0)
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="video"))
    # V1: clipe em 0s; V2: clipe em 5s.
    s.add_clip(
        pid,
        ClipCreate(expectedRevision=_rev(s, pid), track="video", trackId="video",
                   assetId="fakevid05", timelineStart=0.0),
    )
    s.add_clip(
        pid,
        ClipCreate(expectedRevision=_rev(s, pid), track="video", trackId="video:2",
                   assetId="fakevid05", timelineStart=5.0),
    )
    # A ordem de exibicao dos clipes respeita a faixa (V1 antes de V2), mesmo
    # com o clipe da V2 comecando DEPOIS: quem manda e a faixa, nao o tempo.
    clips = s.get_project(pid)["clips"]
    assert len(clips) == 2
    assert all(c["track"] == "video" for c in clips)
    assert [c["trackId"] for c in clips] == ["video", "video:2"]
