"""FASE 5 (lento): matriz de formatos no Player (QtMultimedia/FFmpeg).

Criterio da fase: H264, H265, MOV e MKV com play/pause/seek/scrub reais.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")
pytest.importorskip("PySide6.QtMultimedia")

from desktop.controllers.player_controller import PlayerController  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

FORMATS = {
    "h264_mp4": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "f_h264.mp4"],
    "h265_mp4": ["-c:v", "libx265", "f_h265.mp4"],
    "mov_h264": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "f_mov.mov"],
    "mkv_h264": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "f_mkv.mkv"],
}


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    lib = tmp_path_factory.mktemp("formats")
    for tail in FORMATS.values():
        *codec_args, filename = tail
        subprocess.run(
            [
                FFMPEG,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=2:size=320x240:rate=10",
                *codec_args,
                str(lib / filename),
            ],
            check=True,
        )
    return lib


@pytest.mark.parametrize("fmt", sorted(FORMATS))
def test_formato_play_pause_seek(fmt, library):
    _app()
    target = library / FORMATS[fmt][-1]
    ctl = PlayerController()
    events: list = []
    loop = QtCore.QEventLoop()
    ctl.mediaLoaded.connect(lambda: (events.append("loaded"), loop.quit()))
    ctl.errorOccurred.connect(lambda m: (events.append(f"error:{m[:50]}"), loop.quit()))
    assert ctl.playFile(str(target)) is True
    QtCore.QTimer.singleShot(20000, loop.quit)
    loop.exec()
    assert events and events[0] == "loaded", f"{fmt}: {events}"
    assert ctl.property("playing") is True
    assert ctl.property("duration") > 0
    ctl.seek(1500)
    wait = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(1500, wait.quit)
    wait.exec()
    assert ctl.property("position") > 0
    ctl.pause()
    assert ctl.property("playing") is False
    ctl.stop()
