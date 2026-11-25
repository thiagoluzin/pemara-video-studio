"""Busca pausada: ordinais/PTS reais e pixels independentes do decoder Qt."""
from fractions import Fraction
import json
import os
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QMediaPlayer

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite
from desktop.controllers.player_controller import PlayerController
from desktop.controllers.timeline_controller import TimelineController
from editor_core.frame_ordinals import FrameOrdinalIndex
from editor_suite import ClipCreate, ProjectCreate
from tests.test_group_composition import run
from tests.test_source_frame_native import wait_until


@pytest.mark.ffmpeg
@pytest.mark.parametrize("rate", ["20", "25", "30000/1001", "60", "120"])
def test_paused_seek_matches_observed_frame_in_both_directions_and_at_eof(tmp_path, rate):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / "suite")
    player = PlayerController()
    player.bindSuite(suite)
    timeline = TimelineController(suite)
    errors = []
    player.errorOccurred.connect(errors.append)
    index = None
    try:
        source = tmp_path / "counter.mkv"
        run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
             "nullsrc=s=32x32:r=30:d=2,geq=lum='N+16':cb=128:cr=128",
             "-c:v", "ffv1", str(source)])
        pid = suite.create_project(ProjectCreate(name="Seek CFR", width=320, height=240,
                                                 fps=float(Fraction(rate))))["projectId"]
        aid = suite.add_local_file(pid, source)["assetId"]
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                       track="video", assetId=aid, duration=2))
        timeline.setProjectId(pid)
        player.setProjectId(pid)
        player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
        wait_until(lambda: player.preview.state in ("ready", "error"), timeout=90)
        assert player.preview.state == "ready", player.preview.message
        wait_until(lambda: player.videoSink.videoFrame().isValid() and not player._preroll)
        index = FrameOrdinalIndex.build(suite.ffprobe, player._composed_path, tmp_path / "index")
        rgb = np.frombuffer(run([suite.ffmpeg, "-v", "error", "-i", player._composed_path,
            "-an", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]),
            np.uint8).reshape(index.count, 240, 320, 3)
        records = []
        requests = [(ordinal, float(index.pts_at(ordinal))) for ordinal in
                    (0, 1, 12, 4, 20, 1, index.count - 1, 12, 12)]
        requests.extend([(12, float(index.pts_at(12)) + .3 / float(Fraction(rate))),
                         (index.count - 1, float(player._composed_meta["duration"]))])
        for ordinal, point in requests:
            expected_pts = round(index.pts_at(ordinal) * 1000000)
            player.seekSequence(player._timeline_time(point))
            try:
                wait_until(lambda expected_pts=expected_pts: player.videoSink.videoFrame().isValid() and not player._preroll
                           and abs(player.videoSink.videoFrame().startTime() - expected_pts) <= 1)
            except AssertionError:
                diagnostic = {"rate": rate, "ordinal": ordinal, "point": point, "previous": records,
                    "target": player._paused_preview_target(point), "preview": player._composed_meta,
                    "actual_pts": player.videoSink.videoFrame().startTime(), "preroll": player._preroll,
                    "expected_pts": expected_pts, "seq_time": player._seq_time,
                    "player_ms": player._player.position(), "errors": errors}
                if os.environ.get("PVS_PREVIEW_SEEK_EVIDENCE"):
                    directory = Path(os.environ["PVS_PREVIEW_SEEK_EVIDENCE"])
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / f"failure-{rate.replace('/', '-')}.json").write_text(json.dumps(diagnostic, indent=2), encoding="utf-8")
                raise AssertionError(diagnostic) from None
            frame = player.videoSink.videoFrame()
            image = frame.toImage()
            actual = image.pixelColor(image.width() // 2, image.height() // 2).getRgb()[:3]
            expected = rgb[ordinal, 120, 160].astype(int)
            assert max(abs(int(a) - int(b)) for a, b in zip(actual, expected, strict=True)) <= 3
            assert player._player.playbackState() == QMediaPlayer.PlaybackState.PausedState
            assert not player.sequencePlaying
            assert player._seq_time == pytest.approx(player._timeline_time(point), abs=1e-9)
            assert player.sequenceTime == round(player._seq_time, 6)
            records.append({"request": point, "ordinal": ordinal, "observed_pts": str(index.pts_at(ordinal)),
                            "decoded_pts_us": frame.startTime(), "rgb": actual,
                            "reference_rgb": expected.tolist(), "decoder_position_ms": player._player.position()})
        assert not errors, errors
        if os.environ.get("PVS_PREVIEW_SEEK_EVIDENCE"):
            directory = Path(os.environ["PVS_PREVIEW_SEEK_EVIDENCE"])
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"seek-{rate.replace('/', '-')}.json").write_text(json.dumps({
                "rate": rate, "records": records, "preview": player._composed_meta,
                "observed_count": index.count, "errors": errors}, indent=2), encoding="utf-8")
    finally:
        if index is not None:
            index.close()
        timeline.sourceFrames.shutdown()
        player.preview.shutdown()
        player.pauseSequence()
        player._player.setSource(QUrl())
        app.processEvents()
        shutdown_suite(suite)
