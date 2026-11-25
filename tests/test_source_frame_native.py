"""Job -> timeline -> player/decoder reais; identidade nao vem de mock."""
from fractions import Fraction
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QTimer, QEventLoop  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402
from PySide6.QtMultimedia import QMediaPlayer  # noqa: E402

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ClipCreate, ClipPatch, ProjectCreate  # noqa: E402
from tests.test_group_composition import run  # noqa: E402


def wait_until(condition, timeout=12):
    loop = QEventLoop()
    poll, limit = QTimer(), QTimer()
    poll.setInterval(10)
    poll.timeout.connect(lambda: loop.quit() if condition() else None)
    limit.setSingleShot(True)
    limit.timeout.connect(loop.quit)
    poll.start()
    limit.start(round(timeout * 1000))
    if not condition():
        loop.exec()
    poll.stop()
    limit.stop()
    assert condition()


@pytest.fixture
def source_stage(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / "suite")
    timeline = TimelineController(suite)
    player = PlayerController()
    timeline.bindSourcePlayer(player)
    errors = []
    player.errorOccurred.connect(errors.append)
    timeline.sourceFrames.errorOccurred.connect(errors.append)
    yield app, suite, timeline, player, errors
    timeline.sourceFrames.shutdown()
    player.cancelSourceFrameCue()
    player.stop()
    player._player.setSource("")
    shutdown_suite(suite)


def seed(source_stage, tmp_path, *, rate="30", vfr=False, fields=None, offset=0):
    _, suite, timeline, _, _ = source_stage
    source = tmp_path / "observed.mkv"
    generator = f"nullsrc=s=32x32:r={rate}:d=2,geq=lum='N+16':cb=128:cr=128"
    if vfr:
        generator += ",setpts=(N+floor(N/3))/(30*TB)"
    args = [resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", generator,
            "-fps_mode", "passthrough", "-c:v", "ffv1", "-pix_fmt", "yuv420p"]
    if offset:
        args += ["-output_ts_offset", str(offset)]
    run([*args, str(source)])
    project = suite.create_project(ProjectCreate(name="Source frame", width=320, height=240, fps=24))
    pid = project["projectId"]
    aid = suite.add_local_file(pid, source)["assetId"]
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
        track="video", assetId=aid, sourceStart=.113, sourceEnd=1.817))
    cid = project["clips"][0]["clipId"]
    if fields:
        suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"], **fields))
    timeline.setProjectId(pid)
    return pid, cid, source


@pytest.mark.parametrize("rate,vfr,offset,fields,output", [
    ("30", False, 0, {"reverse": True}, 0),
    ("30", False, 0, {"freeze": True}, .7),
    ("30000/1001", False, 0, {"reverse": True, "speed": .5}, 2.8),
    ("30", True, 0, {"reverse": True}, .4),
    ("30", False, 5, {"freeze": True}, .7),
    ("30", False, 0, {"reverse": True, "speedRamp": [{"t": 0, "speed": .5}, {"t": .35, "speed": 2}]}, .6),
])
def test_real_job_cues_the_observed_source_frame(source_stage, tmp_path, rate, vfr, offset, fields, output):
    _, _, timeline, player, errors = source_stage
    _, cid, source = seed(source_stage, tmp_path, rate=rate, vfr=vfr, fields=fields, offset=offset)
    ready = []
    observed = []
    player._player.videoSink().videoFrameChanged.connect(lambda frame: observed.append(frame.startTime()) if frame.isValid() else None)
    player.sourceFrameReady.connect(ready.append)
    heartbeat = []
    timer = QTimer()
    timer.setInterval(5)
    timer.timeout.connect(lambda: heartbeat.append(True))
    timer.start()
    assert timeline.sourceFrames.requestFrame(cid, output)
    try:
        wait_until(lambda: bool(ready) or bool(errors))
    except AssertionError:
        pytest.fail(f"state={timeline.sourceFrames.state}, result={timeline.sourceFrames.result}, cue={player._source_cue}, pending={player._pending}, errors={errors}")
    timer.stop()
    assert not errors, (errors, observed, timeline.sourceFrames.result)
    assert ready and ready[0]["decodedFrameVerified"]
    result = ready[0]
    assert player.mode == "file" and not player.sourceFrameCueBusy
    assert player._player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    assert abs(result["decodedPtsUs"] - round(Fraction(result["sourcePts"]) * 1000000)) <= 500
    frame = player._player.videoSink().videoFrame()
    image = frame.toImage().convertToFormat(QImage.Format_RGB888)
    actual = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())[:, :image.width()*3]
    expected = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-vf",
                    f"select=eq(n\\,{result['sourceOrdinal']})", "-frames:v", "1",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
    expected = np.frombuffer(expected, np.uint8).reshape(32, 32 * 3)
    assert actual.shape == expected.shape
    assert np.abs(actual.astype(int) - expected.astype(int)).max() <= 2
    assert len(heartbeat) >= 3


def resolved_barrier(monkeypatch, controller):
    entered, release = threading.Event(), threading.Event()
    original = controller._resolve
    first = [True]

    def resolve(job):
        result = original(job)  # Sempre executar FFprobe/indice reais.
        if first[0]:
            first[0] = False
            entered.set()
            assert release.wait(timeout=5)
        return result

    monkeypatch.setattr(controller, "_resolve", resolve)
    return entered, release


def test_latest_request_replaces_pending_work_and_only_latest_reaches_player(source_stage, tmp_path, monkeypatch):
    _, _, timeline, player, errors = source_stage
    _, cid, _ = seed(source_stage, tmp_path)
    entered, release = resolved_barrier(monkeypatch, timeline.sourceFrames)
    ready = []
    player.sourceFrameReady.connect(ready.append)
    assert timeline.sourceFrames.requestFrame(cid, 0)
    wait_until(entered.is_set)
    try:
        for n in range(50):
            assert timeline.sourceFrames.requestFrame(cid, n / 100)
        with timeline.sourceFrames._condition:
            assert timeline.sourceFrames._pending["output"] == .49
        assert not ready
    finally:
        release.set()
    wait_until(lambda: bool(ready) or bool(errors))
    assert not errors, errors
    assert len(ready) == 1 and ready[0]["outputTime"] == .49


@pytest.mark.parametrize("change", ["project", "revision", "source"])
def test_stale_real_result_cannot_reach_source_player(source_stage, tmp_path, monkeypatch, change):
    _, suite, timeline, player, _ = source_stage
    pid, cid, _ = seed(source_stage, tmp_path)
    entered, release = resolved_barrier(monkeypatch, timeline.sourceFrames)
    ready = []
    player.sourceFrameReady.connect(ready.append)
    assert timeline.sourceFrames.requestFrame(cid, 0)
    wait_until(entered.is_set)
    try:
        if change == "project":
            other = suite.create_project(ProjectCreate(name="Other"))
            timeline.setProjectId(other["projectId"])
        elif change == "revision":
            current = suite.get_project(pid)
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=current["revision"], speed=2))
            # Sem refresh da timeline: o poll precisa detectar revisao nova.
        else:
            clip = suite.get_project(pid)["clips"][0]
            path, _ = suite.asset_path(pid, clip["assetId"])
            path.touch()
    finally:
        release.set()
    wait_until(lambda: timeline.sourceFrames._active is None)
    if change != "project":
        wait_until(lambda: timeline.sourceFrames.state in ("stale", "error"))
    assert not ready and not player.sourceFrameCueBusy
    assert not timeline.sourceFrames.result


def test_cancel_after_real_ffprobe_start_closes_it_and_no_partial_index(source_stage, tmp_path, monkeypatch):
    from editor_core import frame_index
    _, _, timeline, player, _ = source_stage
    _, cid, _ = seed(source_stage, tmp_path)
    entered, release = threading.Event(), threading.Event()
    processes = []
    original = frame_index.subprocess.Popen

    def capture(*args, **kwargs):
        process = original(*args, **kwargs)
        processes.append(process)
        entered.set()
        assert release.wait(timeout=5)
        return process

    monkeypatch.setattr(frame_index.subprocess, "Popen", capture)
    assert timeline.sourceFrames.requestFrame(cid, .4)
    wait_until(entered.is_set)
    timeline.sourceFrames.cancel()
    release.set()
    wait_until(lambda: timeline.sourceFrames._active is None)
    assert processes and all(p.poll() is not None for p in processes)
    assert not list((timeline.sourceFrames._suite.root / "cache/source_frames").glob("*"))
    assert timeline.sourceFrames.state == "canceled" and not player.sourceFrameCueBusy


def test_cancel_decoder_cue_during_load_discards_pending_seek(source_stage, tmp_path):
    _, _, timeline, player, errors = source_stage
    _, cid, _ = seed(source_stage, tmp_path)
    ready, canceled = [], []
    player.sourceFrameReady.connect(ready.append)

    def cancel(_):
        player.cancelSourceFrameCue()
        canceled.append(True)

    timeline.sourceFrames.ready.connect(cancel)
    assert timeline.sourceFrames.requestFrame(cid, .4)
    wait_until(lambda: bool(canceled))
    assert player._pending is None and not player.sourceFrameCueBusy
    assert not ready and not errors


def test_invalid_source_query_surfaces_on_timeline_and_preserves_project(source_stage, tmp_path):
    _, suite, timeline, player, _ = source_stage
    pid, cid, _ = seed(source_stage, tmp_path)
    before = suite.get_project(pid)
    errors = []
    timeline.errorOccurred.connect(errors.append)
    assert not timeline.sourceFrames.requestFrame(cid, -1)
    assert errors and "tempo de saida" in errors[-1]
    assert timeline.sourceFrames.state == "error"
    assert not player.sourceFrameCueBusy
    assert suite.get_project(pid) == before


@pytest.mark.parametrize("change", ["project", "edit"])
def test_context_change_during_decoder_load_cancels_old_frame(source_stage, tmp_path, change):
    _, suite, timeline, player, _ = source_stage
    pid, cid, _ = seed(source_stage, tmp_path)
    ready, changed = [], []
    player.sourceFrameReady.connect(ready.append)

    def change_context(_):
        assert player.sourceFrameCueBusy
        if change == "project":
            timeline.setProjectId(suite.create_project(ProjectCreate(name="New context"))["projectId"])
        else:
            project = suite.get_project(pid)
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"], reverse=True))
            timeline.refresh()
        changed.append(True)

    timeline.sourceFrames.ready.connect(change_context)
    assert timeline.sourceFrames.requestFrame(cid, .4)
    wait_until(lambda: bool(changed))
    assert not ready and not player.sourceFrameCueBusy
    assert player._pending is None and not timeline.sourceFrames.result


def test_revision_change_without_refresh_during_decode_rejects_old_frame(source_stage, tmp_path):
    _, suite, timeline, player, errors = source_stage
    pid, cid, _ = seed(source_stage, tmp_path)
    ready, changed = [], []
    player.sourceFrameReady.connect(ready.append)

    def edit_without_refresh(_):
        assert player.sourceFrameCueBusy
        project = suite.get_project(pid)
        suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"], reverse=True))
        changed.append(True)

    timeline.sourceFrames.ready.connect(edit_without_refresh)
    assert timeline.sourceFrames.requestFrame(cid, .4)
    wait_until(lambda: bool(changed))
    wait_until(lambda: not player.sourceFrameCueBusy)
    assert not ready, "Resultado antigo foi confirmado apos mudanca real da revisao"
    assert errors and "timeline mudou" in errors[-1]
    assert player._pending is None
