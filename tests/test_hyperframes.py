"""FASES 19-20 (lento): HyperFrames real — 5 templates, asset editavel,
timeline e router. Render 320x240 ----------------------------
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.tool_router import call  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import EditorSuiteError, ProjectCreate  # noqa: E402
from engines.hyperframes.bridge import list_templates, render_template  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

PARAMS = {
    "title": {"title": "Aula GPU", "subtitle": "VRAM"},
    "technical_card": {"title": "RTX", "lines": ["32 GB", "512-bit"]},
    "chart": {"title": "FPS", "bars": [{"label": "A", "value": 60}, {"label": "B", "value": 120}]},
    "comparison": {"left": "Antiga", "right": "Nova"},
    "callout": {"text": "Olha aqui"},
}


def _probe_ok(path: Path) -> bool:
    probe = subprocess.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    width, height, duration = probe.stdout.strip().split(",")
    return width == "320" and height == "240" and abs(float(duration) - 1.0) < 0.2


def test_templates_renderizam(tmp_path):
    # Os cinco originais continuam; o item 33 acrescentou mais seis
    # (ver `tests/test_motion_graphics_templates.py`).
    assert {"callout", "chart", "comparison", "technical_card", "title"} <= set(
        list_templates()
    )
    for name, params in PARAMS.items():
        out = tmp_path / f"{name}.mp4"
        render_template(FFMPEG, name, params, out, width=320, height=240, duration=1.0, fps=30)
        assert out.stat().st_size > 1000
        assert _probe_ok(out), name
    with pytest.raises(ValueError):
        render_template(FFMPEG, "inexistente", {}, tmp_path / "x.mp4")
    with pytest.raises(ValueError):
        render_template(FFMPEG, "chart", {"title": "sem barras"}, tmp_path / "y.mp4")


def test_asset_editavel_e_timeline(tmp_path):
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="HF"))
        pid = project["projectId"]
        asset = suite.create_hyperframe(
            pid, "title", PARAMS["title"], width=320, height=240, duration=1.0
        )
        assert asset["source"] == "hyperframes"
        assert asset["hyperframes"] == {"template": "title", "parameters": PARAMS["title"]}
        assert asset["kind"] == "video" and asset["duration"] > 0
        before = suite.asset_path(pid, asset["assetId"])[0].stat().st_mtime_ns
        updated = suite.update_hyperframe(pid, asset["assetId"], {"title": "Aula CPU"})
        assert updated["hyperframes"]["parameters"]["title"] == "Aula CPU"
        assert updated["hyperframes"]["parameters"]["subtitle"] == "VRAM"  # merge
        after = suite.asset_path(pid, asset["assetId"])[0].stat().st_mtime_ns
        assert after >= before
        # Nao-hyperframe recusa update.
        with pytest.raises(EditorSuiteError) as exc:
            suite.update_hyperframe(pid, "0123456789abcdef", {"title": "X"})
        assert exc.value.code in ("ASSET_NOT_FOUND", "NOT_HYPERFRAME")
        # Drop na timeline como video normal.
        from desktop.controllers.timeline_controller import TimelineController as TC

        tl = TC(suite)
        tl.setProjectId(pid)
        assert tl.addClipFromAsset("video", asset["assetId"], 0.0) is True
        assert suite.get_project(pid)["clips"][0]["assetId"] == asset["assetId"]
    finally:
        shutdown_suite(suite)


def test_router_hyperframes(tmp_path):
    suite = create_suite(tmp_path / "suite2")
    try:
        project = suite.create_project(ProjectCreate(name="HF2"))
        pid = project["projectId"]
        created = call(
            suite,
            pid,
            "hyperframes.create_chart",
            {
                "title": "T",
                "bars": [{"label": "A", "value": 1}],
                "width": 320,
                "height": 240,
                "duration": 1.0,
            },
        )
        assert created["asset"]["source"] == "hyperframes"
        asset_id = created["asset"]["assetId"]
        preview = call(
            suite, pid, "hyperframes.preview", {"template": "title", "parameters": {"title": "P"}}
        )
        assert Path(preview["path"]).suffix == ".mp4"
        updated = call(
            suite, pid, "hyperframes.update", {"assetId": asset_id, "parameters": {"title": "T2"}}
        )
        assert updated["asset"]["hyperframes"]["parameters"]["title"] == "T2"
        with pytest.raises(EditorSuiteError):
            call(suite, pid, "hyperframes.create_chart", {"title": "sem bars"})
    finally:
        shutdown_suite(suite)
