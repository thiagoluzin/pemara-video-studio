"""FASE 22 (lento): Scene Text planar — tracking real + callout queimado.

Fixture deterministica via OpenCV (quadrado andando); sem rede neural.
Pula se OpenCV/FFmpeg indisponiveis.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.tool_router import call  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import EditorSuiteError, ProjectCreate  # noqa: E402
from engines.scene_text.planar import track_planar  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


@pytest.fixture()
def moving(tmp_path):
    target = tmp_path / "move.mp4"
    writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for frame_index in range(40):
        img = np.zeros((240, 320, 3), dtype=np.uint8)
        x = 20 + frame_index * 4
        img[100:140, x : x + 40] = 255
        writer.write(img)
    writer.release()
    assert target.stat().st_size > 1000
    return target


def test_track_planar_segue_quadrado(moving):
    track = track_planar(FFMPEG, moving, (20.0, 100.0, 40.0, 40.0))
    assert len(track) == 20
    xs = [p["x"] for p in track if p["x"] is not None]
    assert len(xs) == 20  # nenhum perdido
    assert xs[0] == 20.0
    assert abs(xs[-1] - 172.0) < 6.0  # 20 + 3.8s * 40px/s
    assert min(p["score"] for p in track) > 0.8


def test_callout_queimado_e_timeline(moving, tmp_path):
    suite = create_suite(tmp_path / "suite")
    try:
        pid = suite.create_project(ProjectCreate(name="ST"))["projectId"]
        asset = suite.add_local_file(pid, moving)
        callout = suite.create_tracked_callout(
            pid, asset["assetId"], [20.0, 100.0, 40.0, 40.0], "VRAM"
        )
        assert callout["source"] == "scene_text"
        assert len(callout["scene_text"]["track"]) == 20
        out = suite.asset_path(pid, callout["assetId"])[0]
        probe = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(out),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert abs(float(probe.stdout.strip()) - 4.0) < 0.3
        # Drop na timeline como video normal.
        tl = TimelineController(suite)
        tl.setProjectId(pid)
        assert tl.addClipFromAsset("video", callout["assetId"], 0.0) is True
        # ROI invalido e texto vazio: erros limpos, sem crash.
        with pytest.raises(EditorSuiteError):
            suite.create_tracked_callout(pid, asset["assetId"], [1.0], "X")
        with pytest.raises(EditorSuiteError):
            suite.create_tracked_callout(pid, asset["assetId"], [20.0, 100.0, 40.0, 40.0], "  ")
    finally:
        shutdown_suite(suite)


def test_router_scene_text(moving, tmp_path):
    suite = create_suite(tmp_path / "suite2")
    try:
        pid = suite.create_project(ProjectCreate(name="ST2"))["projectId"]
        asset = suite.add_local_file(pid, moving)
        tracked = call(
            suite,
            pid,
            "scene_text.track_object",
            {"assetId": asset["assetId"], "roi": [20.0, 100.0, 40.0, 40.0]},
        )
        assert len(tracked["track"]) == 20
        created = call(
            suite,
            pid,
            "scene_text.create_callout",
            {"assetId": asset["assetId"], "roi": [20.0, 100.0, 40.0, 40.0], "text": "chip"},
        )
        assert created["asset"]["source"] == "scene_text"
    finally:
        shutdown_suite(suite)
