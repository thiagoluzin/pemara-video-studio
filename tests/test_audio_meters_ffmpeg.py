"""Item 188: medidores de audio com arquivo real (FFmpeg)."""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_mede_um_tom(suite, tmp_path):
    arquivo = tmp_path / "tom.wav"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=1000:duration=1",
            "-ac", "1", str(arquivo),
        ],
        check=True, timeout=60,
    )
    pid = suite.create_project(ProjectCreate(name="METERS"))["projectId"]
    upload = SimpleNamespace(
        filename="tom.wav", content_type="audio/wav",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)

    info = suite.audio_meters(pid, asset["assetId"])
    assert info["count"] == 1
    canal = info["channels"][0]
    # O `sine` default do FFmpeg sai por volta de -18 dB de pico.
    assert -24.0 < canal["peakDb"] < -10.0, canal
    assert canal["rmsDb"] <= canal["peakDb"]
    assert info["clipping"] is False
