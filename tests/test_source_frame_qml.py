"""Propriedade/slot publico QML e VideoOutput da janela, com fonte real."""
import json
import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QObject

from app.bootstrap import resolve_ffmpeg
from editor_suite import ClipCreate, ClipPatch, ProjectCreate
from tests.test_commands_desktop import stage, evaluate  # noqa: F401
from tests.test_group_composition import run
from tests.test_source_frame_native import wait_until


def test_qml_request_reaches_the_source_frame_on_the_visible_video_output(request, tmp_path):
    # VideoOutput necessita RHI. Isolar o renderer evita alterar o backend
    # da QGuiApplication ja criada por outros modulos da suite.
    if os.environ.get("PVS_SOURCE_QML_CHILD") != "1":
        env = dict(os.environ, TESTES_COMPLETOS="1", PVS_SOURCE_QML_CHILD="1",
                   QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="rhi",
                   QSG_RHI_BACKEND="d3d11", QSG_RENDER_LOOP="basic")
        env.pop("PYTEST_ADDOPTS", None)
        report = tmp_path / "source-qml.xml"
        completed = subprocess.run([sys.executable, "-m", "pytest",
            f"{Path(__file__).resolve()}::{request.node.name}", "-q", f"--junitxml={report}"],
            cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert report.is_file()
        return
    ui = request.getfixturevalue("stage")
    suite = ui["suite"]
    timeline, player = ui["timelineController"], ui["playerController"]
    timeline.bindSourcePlayer(player)
    source = tmp_path / "qt-visible.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "nullsrc=s=32x32:r=30:d=2,geq=lum='N+16':cb=128:cr=128",
         "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(source)])
    project = suite.create_project(ProjectCreate(name="Source UI", width=320, height=240, fps=24))
    pid = project["projectId"]
    aid = suite.add_local_file(pid, source)["assetId"]
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
        track="video", assetId=aid, sourceStart=.113, sourceEnd=1.817))
    cid = project["clips"][0]["clipId"]
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"], reverse=True))
    ui["projectController"].openProject(pid)
    ready, errors = [], []
    observed = []
    player._player.videoSink().videoFrameChanged.connect(lambda frame: observed.append(frame.startTime()) if frame.isValid() else None)
    player.sourceFrameReady.connect(ready.append)
    player.errorOccurred.connect(errors.append)
    try:
        assert evaluate(ui, f"timelineController.sourceFrames.requestFrame({json.dumps(cid)}, 0)")
        wait_until(lambda: bool(ready) or bool(errors))
        assert not errors, (errors, observed, timeline.sourceFrames.result, player._player.position(), player.mode)
        assert ready and ready[0]["decodedFrameVerified"]
        assert evaluate(ui, "timelineController.sourceFrames.state") == "resolved"
        assert evaluate(ui, "playerController.mode") == "file"
        video = ui["win"].findChild(QObject, "programVideoOutput")
        assert video is not None and video.property("visible")
        assert video.property("videoSink") == player._player.videoSink()
        grab = video.grabToImage()
        done = []
        grab.ready.connect(lambda: done.append(True))
        wait_until(lambda: bool(done))
        image = grab.image()
        assert not image.isNull()
        source_image = player._player.videoSink().videoFrame().toImage()
        center = image.pixelColor(image.width() // 2, image.height() // 2)
        expected = source_image.pixelColor(source_image.width() // 2, source_image.height() // 2)
        assert center.alpha() == 255
        assert abs(center.red() - expected.red()) <= 3
        assert abs(center.green() - expected.green()) <= 3
        assert abs(center.blue() - expected.blue()) <= 3
        assert not ui["warnings"], ui["warnings"]
        if os.environ.get("PVS_SOURCE_FRAME_EVIDENCE"):
            directory = Path(os.environ["PVS_SOURCE_FRAME_EVIDENCE"])
            directory.mkdir(parents=True, exist_ok=True)
            assert image.save(str(directory / "qml-video-output.png"))
            assert source_image.save(str(directory / "decoder-source-frame.png"))
            (directory / "qml-proof.json").write_text(json.dumps({
                "result": ready[0], "video_center_rgba": center.getRgb(),
                "source_center_rgba": expected.getRgb(), "qml_warnings": ui["warnings"],
                "renderer": "offscreen/rhi/d3d11/basic", "physical_display_verified": False
            }, indent=2), encoding="utf-8")
    finally:
        timeline.sourceFrames.shutdown()
