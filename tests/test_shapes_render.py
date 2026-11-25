"""Item 104: a forma renderizada vira asset e clipe de sobreposicao (FFmpeg)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_suite import ProjectCreate, ShapeCreate  # noqa: E402

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _opacos(png: Path) -> int:
    proc = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(png), "-pix_fmt", "rgba", "-f", "rawvideo", "-",
        ],
        capture_output=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr[-300:]
    dados = proc.stdout
    return sum(1 for i in range(3, len(dados), 4) if dados[i] > 10)


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_shape_overlay_gera_asset_e_clipe(suite):
    pid = suite.create_project(ProjectCreate(name="SHAPE", width=320, height=240))[
        "projectId"
    ]
    info = suite.add_shape_overlay(
        pid,
        ShapeCreate(
            expectedRevision=_rev(suite, pid),
            shape="ellipse",
            color="0xFF0000",
            duration=2.0,
        ),
    )
    projeto = info["project"]
    asset_id = info["assetId"]
    asset = next(a for a in projeto["assets"] if a["assetId"] == asset_id)
    png = suite.projects_root / pid / asset["relativePath"]
    assert png.is_file()
    assert _opacos(png) > 100

    overlays = [
        c
        for c in projeto["clips"]
        if c.get("track") == "overlay" and c.get("assetId") == asset_id
    ]
    assert len(overlays) == 1
    assert overlays[0]["duration"] == pytest.approx(2.0)
