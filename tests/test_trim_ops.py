"""Itens 298/323/331/332: slip, nudge e agrupar clipes (nucleo, sem FFmpeg)."""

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
    ClipAssumeFrameRate,
    ClipCreate,
    ClipExtend,
    ClipFrameHold,
    ClipGroup,
    ClipNudge,
    ClipRateStretch,
    ClipRoll,
    ClipSlide,
    ClipSlip,
    ClipSync,
    ProjectCreate,
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="TRIM"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _inject_asset(suite, pid, asset_id, kind, duration, fps=None):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    relativo = f"media/{asset_id}.x"
    arquivo = suite.projects_root / pid / relativo
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(b"x")
    asset = {
        "assetId": asset_id,
        "kind": kind,
        "duration": duration,
        "name": f"{asset_id}.x",
        "relativePath": relativo,
    }
    if fps is not None:
        asset["fps"] = fps
    project.setdefault("assets", []).append(asset)
    path.write_text(json.dumps(project), encoding="utf-8")


def _add_video(suite, pid, asset_id, start, ss, se):
    return suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset_id,
            sourceStart=ss,
            sourceEnd=se,
            timelineStart=start,
        ),
    )


def _clips(suite, pid):
    return suite.get_project(pid)["clips"]


def test_slip_move_a_fonte_sem_mexer_na_timeline(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10.0)
    _add_video(suite, pid, "vidfake01", 0.0, 0.0, 2.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    suite.slip_clip(pid, clip_id, ClipSlip(expectedRevision=_rev(suite, pid), delta=1.0))
    clip = _clips(suite, pid)[0]
    assert clip["sourceStart"] == 1.0 and clip["sourceEnd"] == 3.0
    assert clip["timelineStart"] == 0.0 and clip["duration"] == 2.0
    # Clamp no fim da fonte.
    suite.slip_clip(pid, clip_id, ClipSlip(expectedRevision=_rev(suite, pid), delta=100.0))
    clip = _clips(suite, pid)[0]
    assert clip["sourceStart"] == 8.0 and clip["sourceEnd"] == 10.0


def test_frame_hold_divide_e_congela_no_meio(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake02", "video", 10.0)
    _add_video(suite, pid, "vidfake02", 0.0, 0.0, 4.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    info = suite.add_frame_hold(
        pid,
        clip_id,
        ClipFrameHold(expectedRevision=_rev(suite, pid), atSeconds=1.5, duration=0.8),
    )
    por_id = {c["clipId"]: c for c in _clips(suite, pid)}
    head = por_id[clip_id]
    hold = por_id[info["clipIds"][1]]
    tail = por_id[info["clipIds"][2]]

    assert head["timelineStart"] == 0.0
    assert head["duration"] == pytest.approx(1.5)
    assert head["sourceEnd"] == pytest.approx(1.5)

    assert hold["freeze"] is True
    assert hold["duration"] == pytest.approx(0.8)
    assert hold["timelineStart"] == pytest.approx(1.5)
    assert hold["sourceStart"] == pytest.approx(1.5)
    assert hold["speed"] == pytest.approx(1.0)

    assert tail["timelineStart"] == pytest.approx(2.3)
    assert tail["sourceStart"] == pytest.approx(1.5)
    assert tail["sourceEnd"] == pytest.approx(4.0)
    assert tail["duration"] == pytest.approx(2.5)


def test_frame_hold_empurra_o_que_vem_depois(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake03", "video", 10.0)
    _add_video(suite, pid, "vidfake03", 0.0, 0.0, 2.0)
    primeiro = _clips(suite, pid)[0]["clipId"]
    _add_video(suite, pid, "vidfake03", 3.0, 0.0, 1.0)
    segundo = next(c for c in _clips(suite, pid) if c["clipId"] != primeiro)["clipId"]

    suite.add_frame_hold(
        pid,
        primeiro,
        ClipFrameHold(expectedRevision=_rev(suite, pid), atSeconds=1.0, duration=0.5),
    )
    por_id = {c["clipId"]: c for c in _clips(suite, pid)}
    # O clipe que comecava em 3,0 s agora comeca em 3,5 s.
    assert por_id[segundo]["timelineStart"] == pytest.approx(3.5)


def test_frame_hold_recusa_ponto_nas_bordas(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake04", "video", 10.0)
    _add_video(suite, pid, "vidfake04", 0.0, 0.0, 2.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.add_frame_hold(
            pid,
            clip_id,
            ClipFrameHold(expectedRevision=_rev(suite, pid), atSeconds=0.0, duration=0.5),
        )
    assert caught.value.code == "INVALID_HOLD_POINT"


def test_frame_hold_aumenta_a_duracao_do_render(suite, tmp_path):
    """O congelamento ENTRA no grafo: a duracao total cresce em `duration`."""
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake05", "video", 10.0)
    _add_video(suite, pid, "vidfake05", 0.0, 0.0, 4.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    _cmd, antes = suite._render_command(
        suite.get_project(pid),
        tmp_path / "antes.mp4",
        profile="quality",
        encoder="cpu",
        work_dir=tmp_path,
    )
    suite.add_frame_hold(
        pid,
        clip_id,
        ClipFrameHold(expectedRevision=_rev(suite, pid), atSeconds=1.5, duration=0.8),
    )
    _cmd, depois = suite._render_command(
        suite.get_project(pid),
        tmp_path / "depois.mp4",
        profile="quality",
        encoder="cpu",
        work_dir=tmp_path,
    )
    assert depois == pytest.approx(antes + 0.8, abs=1e-3)


def test_frame_hold_recusa_audio(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "audfake01", "audio", 10.0)
    info = suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="voice",
            assetId="audfake01",
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    clip_id = next(c["clipId"] for c in info["clips"] if c["track"] == "voice")
    with pytest.raises(EditorSuiteError) as caught:
        suite.add_frame_hold(
            pid,
            clip_id,
            ClipFrameHold(expectedRevision=_rev(suite, pid), atSeconds=1.0, duration=0.5),
        )
    assert caught.value.code == "FRAME_HOLD_REQUIRES_VIDEO"


def test_slip_recusa_clipe_de_texto(suite):
    pid = _pid(suite)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="text",
            text="X",
            timelineStart=0.0,
            duration=1.0,
        ),
    )
    clip_id = _clips(suite, pid)[0]["clipId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.slip_clip(pid, clip_id, ClipSlip(expectedRevision=_rev(suite, pid), delta=0.5))
    assert caught.value.code == "SLIP_REQUIRES_MEDIA"


def test_nudge_move_e_prefixa_em_zero(suite):
    pid = _pid(suite)
    for start in (0.0, 1.0):
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=_rev(suite, pid),
                track="text",
                text="X",
                timelineStart=start,
                duration=0.5,
            ),
        )
    ids = [c["clipId"] for c in _clips(suite, pid)]
    suite.nudge_clips(
        pid, ClipNudge(expectedRevision=_rev(suite, pid), clipIds=ids, delta=0.5)
    )
    assert sorted(c["timelineStart"] for c in _clips(suite, pid)) == [0.5, 1.5]
    suite.nudge_clips(
        pid, ClipNudge(expectedRevision=_rev(suite, pid), clipIds=ids, delta=-5.0)
    )
    assert [c["timelineStart"] for c in _clips(suite, pid)] == [0.0, 0.0]


def test_group_e_ungroup(suite):
    pid = _pid(suite)
    for start in (0.0, 1.0):
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=_rev(suite, pid),
                track="text",
                text="X",
                timelineStart=start,
                duration=0.5,
            ),
        )
    ids = [c["clipId"] for c in _clips(suite, pid)]
    resultado = suite.group_clips(
        pid, ClipGroup(expectedRevision=_rev(suite, pid), clipIds=ids)
    )
    grupo = resultado["groupId"]
    assert all(c.get("groupId") == grupo for c in _clips(suite, pid))
    suite.ungroup_clips(pid, ClipGroup(expectedRevision=_rev(suite, pid), clipIds=ids))
    assert all("groupId" not in c for c in _clips(suite, pid))


def _add_text(suite, pid, start, duration=1.0):
    return suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="text",
            text="X",
            timelineStart=start,
            duration=duration,
        ),
    )


def _por_tempo(suite, pid):
    return sorted(_clips(suite, pid), key=lambda c: c["timelineStart"])


def test_roll_move_o_corte(suite):
    pid = _pid(suite)
    _add_text(suite, pid, 0.0)
    _add_text(suite, pid, 1.0)
    a, b = _por_tempo(suite, pid)
    suite.roll_clip(
        pid, a["clipId"], ClipRoll(expectedRevision=_rev(suite, pid), delta=0.5)
    )
    a, b = _por_tempo(suite, pid)
    assert a["duration"] == 1.5
    assert b["timelineStart"] == 1.5 and b["duration"] == 0.5


def test_slide_os_vizinhos_acompanham(suite):
    pid = _pid(suite)
    _add_text(suite, pid, 0.0)
    _add_text(suite, pid, 1.0)
    _add_text(suite, pid, 2.0)
    a, b, c = _por_tempo(suite, pid)
    suite.slide_clip(
        pid, b["clipId"], ClipSlide(expectedRevision=_rev(suite, pid), delta=0.25)
    )
    a, b, c = _por_tempo(suite, pid)
    assert a["duration"] == 1.25
    assert b["timelineStart"] == 1.25 and b["duration"] == 1.0
    assert c["timelineStart"] == 2.25 and c["duration"] == 0.75


def test_extend_ate_o_tempo(suite):
    pid = _pid(suite)
    _add_text(suite, pid, 0.0)
    clip = _clips(suite, pid)[0]
    suite.extend_clip(
        pid,
        clip["clipId"],
        ClipExtend(expectedRevision=_rev(suite, pid), toSeconds=2.5, edge="end"),
    )
    assert _clips(suite, pid)[0]["duration"] == 2.5


def test_rate_stretch_encaixa_na_duracao(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10.0)
    _add_video(suite, pid, "vidfake01", 0.0, 0.0, 4.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    suite.rate_stretch(
        pid,
        clip_id,
        ClipRateStretch(expectedRevision=_rev(suite, pid), targetDuration=2.0),
    )
    assert _clips(suite, pid)[0]["speed"] == 2.0


def test_rate_stretch_recusa_texto(suite):
    pid = _pid(suite)
    _add_text(suite, pid, 0.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.rate_stretch(
            pid,
            clip_id,
            ClipRateStretch(expectedRevision=_rev(suite, pid), targetDuration=0.5),
        )
    assert caught.value.code == "RATE_STRETCH_REQUIRES_MEDIA"


def test_synchronize_alinha_inicios_e_fins(suite):
    pid = _pid(suite)
    _add_text(suite, pid, 0.0, 1.0)
    _add_text(suite, pid, 2.0, 1.0)
    ids = [c["clipId"] for c in _clips(suite, pid)]
    suite.synchronize_clips(
        pid,
        ClipSync(expectedRevision=_rev(suite, pid), clipIds=ids, mode="start"),
    )
    assert [c["timelineStart"] for c in _clips(suite, pid)] == [0.0, 0.0]
    suite.synchronize_clips(
        pid,
        ClipSync(expectedRevision=_rev(suite, pid), clipIds=ids, mode="end"),
    )
    fins = [c["timelineStart"] + c["duration"] for c in _clips(suite, pid)]
    assert fins[0] == fins[1]


def test_assume_frame_rate_vira_slow_motion(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake60", "video", 10.0, fps=60.0)
    _add_video(suite, pid, "vidfake60", 0.0, 0.0, 4.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    info = suite.assume_frame_rate(
        pid,
        clip_id,
        ClipAssumeFrameRate(expectedRevision=_rev(suite, pid), fps=24.0),
    )
    clip = _clips(suite, pid)[0]
    assert clip["speed"] == 0.4
    assert clip["interpretFps"] == 24.0
    assert info["sourceFps"] == 60.0


def test_assume_frame_rate_sem_fps_do_asset(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10.0)
    _add_video(suite, pid, "vidfake01", 0.0, 0.0, 4.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.assume_frame_rate(
            pid,
            clip_id,
            ClipAssumeFrameRate(expectedRevision=_rev(suite, pid), fps=24.0),
        )
    assert caught.value.code == "ASSET_FPS_UNKNOWN"


def test_assume_frame_rate_recusa_texto(suite):
    pid = _pid(suite)
    _add_text(suite, pid, 0.0)
    clip_id = _clips(suite, pid)[0]["clipId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.assume_frame_rate(
            pid,
            clip_id,
            ClipAssumeFrameRate(expectedRevision=_rev(suite, pid), fps=24.0),
        )
    assert caught.value.code == "INTERPRET_REQUIRES_MEDIA"


def test_group_exige_dois_clipes(suite):
    pid = _pid(suite)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="text",
            text="X",
            timelineStart=0.0,
            duration=0.5,
        ),
    )
    clip_id = _clips(suite, pid)[0]["clipId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.group_clips(
            pid, ClipGroup(expectedRevision=_rev(suite, pid), clipIds=[clip_id])
        )
    assert caught.value.code == "GROUP_REQUIRES_TWO"

