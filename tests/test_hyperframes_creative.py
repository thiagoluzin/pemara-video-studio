"""FASE 21 (lento): creative render + approval gate + update custom."""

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
from editor_suite import EditorSuiteError, ProjectCreate  # noqa: E402
from engines.hyperframes.creative import render_creative  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

SPEC = {
    "background": "navy",
    "duration": 1.0,
    "width": 320,
    "height": 240,
    "fps": 30,
    "elements": [
        {"kind": "rect", "x": 20, "y": 20, "w": 280, "h": 60, "color": "accent"},
        {"kind": "text", "text": "Ola creative", "x": 40, "y": 90, "size": 20},
    ],
}


def test_render_preview_custom(tmp_path):
    out = tmp_path / "custom.mp4"
    render_creative(FFMPEG, SPEC, out, preview=True)
    probe = subprocess.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "854,480"  # preview reduz


def test_approval_gate_e_update(tmp_path):
    suite = create_suite(tmp_path / "suite")
    try:
        pid = suite.create_project(ProjectCreate(name="CR"))["projectId"]
        with pytest.raises(EditorSuiteError) as exc:
            call(suite, pid, "hyperframes.create_custom", {"spec": SPEC})
        assert exc.value.code == "APPROVAL_REQUIRED"
        preview = call(
            suite, pid, "hyperframes.preview", {"template": "custom", "parameters": {"spec": SPEC}}
        )
        assert Path(preview["path"]).stat().st_size > 1000
        created = call(suite, pid, "hyperframes.create_custom", {"spec": SPEC, "approved": True})
        asset = created["asset"]
        assert asset["hyperframes"]["template"] == "custom"
        updated = call(
            suite,
            pid,
            "hyperframes.update",
            {"assetId": asset["assetId"], "parameters": {"spec": {**SPEC, "background": "ink"}}},
        )
        assert updated["asset"]["hyperframes"]["parameters"]["spec"]["background"] == "ink"
    finally:
        shutdown_suite(suite)
