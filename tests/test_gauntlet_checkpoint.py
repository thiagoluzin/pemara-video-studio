"""CHECKPOINT A (lento): GAUNTLET DE REGRESSAO 1-13 num fluxo so.

1 criar / 2 importar / 3 timeline / 4 play / 5 seek / 6 split / 7 move /
8 delete / 9 save / 10 restart / 11 open / 12 export / 13 abrir exportado.
Qualquer falha = STOP (regra de parada).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")
pytest.importorskip("PySide6.QtMultimedia")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def _video(path: Path, seconds: int = 2) -> None:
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
            f"testsrc=duration={seconds}:size=320x240:rate=10",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}",
            "-shortest",
            str(path),
        ],
        check=True,
    )


def _wait(loop_holder: dict, signal, timeout_ms: int = 30000) -> None:
    loop = QtCore.QEventLoop()
    signal.connect(loop.quit)
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    loop_holder["done"] = True


def test_checkpoint_a_regressao_1_a_13(tmp_path):
    _app()
    root = tmp_path / "data"
    origin = tmp_path / "orig.mp4"
    _video(origin)

    suite = create_suite(root / "editor_suite")
    try:
        project = suite.create_project(ProjectCreate(name="CheckpointA"))  # 1
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)  # 2
        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        assert timeline.addClipFromAsset("video", asset["assetId"], 0.0)  # 3

        player = PlayerController()
        loaded: dict = {}
        loop = QtCore.QEventLoop()
        player.mediaLoaded.connect(lambda: (loaded.update(ok=True), loop.quit()))
        assert player.playFile(str(origin))  # 4 play
        QtCore.QTimer.singleShot(20000, loop.quit)
        loop.exec()
        assert loaded.get("ok")
        player.seek(1000)  # 5 seek
        assert player.property("duration") > 0
        player.stop()

        clip_id = suite.get_project(pid)["clips"][0]["clipId"]
        assert timeline.splitClip(clip_id, 1.0)  # 6 split
        clips = suite.get_project(pid)["clips"]
        assert len(clips) == 2
        assert timeline.moveClip(clips[0]["clipId"], 999.0)  # 7 move
        victim = suite.get_project(pid)["clips"][0]["clipId"]
        assert timeline.deleteClip(victim)  # 8 delete
        assert len(suite.get_project(pid)["clips"]) == 1
        expected = suite.get_project(pid)["clips"]  # 9 save (cada op salva)
    finally:
        player.stop()
        shutdown_suite(suite)  # 10 restart (fecha)

    suite2 = create_suite(root / "editor_suite")
    try:
        reopened = suite2.get_project(pid)  # 11 open
        assert [c["clipId"] for c in reopened["clips"]] == [c["clipId"] for c in expected]
        export = ExportController(suite2)
        export.setProjectId(pid)
        finished: dict = {}
        eloop = QtCore.QEventLoop()
        export.exportFinished.connect(lambda p: (finished.update(path=p), eloop.quit()))
        export.exportFailed.connect(lambda _m: eloop.quit())
        assert export.startExport("480p", "mp4", "cpu", 30.0, str(tmp_path / "out"))  # 12
        QtCore.QTimer.singleShot(180000, eloop.quit)
        eloop.exec()
        out = Path(finished.get("path", ""))
        assert out.is_file() and out.stat().st_size > 0

        player2 = PlayerController()  # 13 abrir o exportado
        opened: dict = {}
        oloop = QtCore.QEventLoop()
        player2.mediaLoaded.connect(lambda: (opened.update(ok=True), oloop.quit()))
        assert player2.playFile(str(out))
        QtCore.QTimer.singleShot(20000, oloop.quit)
        oloop.exec()
        assert opened.get("ok")
        player2.stop()
    finally:
        shutdown_suite(suite2)
