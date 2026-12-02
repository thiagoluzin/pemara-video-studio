"""F05.01: corpus amplo de scrub/seek CFR/NTSC, cortes/transicoes/gap/legenda e base A/V unificada."""
from __future__ import annotations

from fractions import Fraction
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QMediaPlayer

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_core.frame_ordinals import FrameOrdinalIndex  # noqa: E402
from editor_suite import ClipCreate, ProjectCreate  # noqa: E402
from tests.test_group_composition import run  # noqa: E402
from tests.test_source_frame_native import wait_until  # noqa: E402


def _make_counter_video(path: Path, *, duration: float = 2.0, fps: int = 30) -> None:
    run([
        resolve_ffmpeg(), "-v", "error", "-y",
        "-f", "lavfi", "-i", f"nullsrc=s=64x64:r={fps}:d={duration},geq=lum='N+16':cb=128:cr=128",
        "-c:v", "ffv1", str(path),
    ])


def _make_colored_tone_clip(path: Path, *, color: str, freq_hz: float, duration: float = 1.0, fps: int = 24) -> None:
    run([
        resolve_ffmpeg(), "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=160x120:r={fps}:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration}",
        "-vf", "format=yuv420p",
        "-c:v", "ffv1", "-c:a", "pcm_s16le", str(path),
    ])


def _dominant_freq_hz(pcm: np.ndarray, sr: int, start_s: float, end_s: float) -> float:
    i0 = max(0, int(round(start_s * sr)))
    i1 = min(len(pcm), int(round(end_s * sr)))
    seg = pcm[i0:i1]
    assert len(seg) >= 512, (start_s, end_s, len(seg))
    window = np.hanning(len(seg))
    spec = np.abs(np.fft.rfft(seg * window))
    freqs = np.fft.rfftfreq(len(seg), 1.0 / sr)
    return float(freqs[int(np.argmax(spec))])


def _wait_sink_pts(player: PlayerController, expected_pts_us: int) -> None:
    wait_until(
        lambda: player.videoSink.videoFrame().isValid()
        and not player._preroll
        and abs(player.videoSink.videoFrame().startTime() - expected_pts_us) <= 1,
        timeout=30,
    )


def _ordinal_for_time(index: FrameOrdinalIndex, point: float) -> int:
    frac = Fraction(str(point))
    lb = index.lower_bound(frac)
    if lb < index.count and index.pts_at(lb) <= frac:
        return lb
    return max(0, lb - 1)


@pytest.mark.ffmpeg
@pytest.mark.parametrize("rate", ["24000/1001", "24", "25", "30000/1001", "30", "50", "60"])
def test_f05_01_wide_fps_corpus_scrub_and_seek(tmp_path, rate):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / "suite")
    player = PlayerController()
    player.bindSuite(suite)
    timeline = TimelineController(suite)
    errors: list[str] = []
    player.errorOccurred.connect(errors.append)
    index = None
    try:
        source = tmp_path / "counter.mkv"
        _make_counter_video(source, duration=1.5, fps=30)
        fps_val = float(Fraction(rate))
        pid = suite.create_project(ProjectCreate(name="CorpusFPS", width=320, height=240, fps=fps_val))["projectId"]
        aid = suite.add_local_file(pid, source)["assetId"]
        suite.add_clip(
            pid,
            ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track="video", assetId=aid, duration=1.5),
        )
        timeline.setProjectId(pid)
        player.setProjectId(pid)
        player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
        wait_until(lambda: player.preview.state in ("ready", "error"), timeout=90)
        assert player.preview.state == "ready", player.preview.message
        wait_until(lambda: player.videoSink.videoFrame().isValid() and not player._preroll)

        index = FrameOrdinalIndex.build(suite.ffprobe, player._composed_path, tmp_path / "index")
        rgb = np.frombuffer(
            run([
                suite.ffmpeg, "-v", "error", "-i", player._composed_path,
                "-an", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
            ]),
            np.uint8,
        ).reshape(index.count, 240, 320, 3)

        mid = index.count // 2
        requests = [
            (0, float(index.pts_at(0))),
            (mid, float(index.pts_at(mid))),
            (1, float(index.pts_at(1))),
            (index.count - 1, float(index.pts_at(index.count - 1))),
            (mid, float(index.pts_at(mid)) + 0.35 / fps_val),
            (index.count - 1, float(player._composed_meta["duration"])),
        ]
        for ordinal, point in requests:
            expected_pts = round(index.pts_at(ordinal) * 1_000_000)
            player.seekSequence(player._timeline_time(point))
            _wait_sink_pts(player, expected_pts)
            frame = player.videoSink.videoFrame()
            image = frame.toImage()
            actual = image.pixelColor(image.width() // 2, image.height() // 2).getRgb()[:3]
            expected = rgb[ordinal, 120, 160].astype(int)
            assert max(abs(int(a) - int(b)) for a, b in zip(actual, expected, strict=True)) <= 3
            assert player._player.playbackState() == QMediaPlayer.PlaybackState.PausedState
            assert not player.sequencePlaying
            assert player._seq_time == pytest.approx(player._timeline_time(point), abs=1e-9)
            assert player.sequenceTime == round(player._seq_time, 6)
        assert not errors, errors
    finally:
        if index is not None:
            index.close()
        timeline.sourceFrames.shutdown()
        player.preview.shutdown()
        player.pauseSequence()
        player._player.setSource(QUrl())
        app.processEvents()
        shutdown_suite(suite)


@pytest.mark.ffmpeg
def test_f05_01_seek_cuts_transition_gap_speed_and_caption_tail(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / "suite")
    player = PlayerController()
    player.bindSuite(suite)
    timeline = TimelineController(suite)
    errors: list[str] = []
    player.errorOccurred.connect(errors.append)
    index = None
    try:
        red = tmp_path / "red.mkv"
        blue = tmp_path / "blue.mkv"
        green = tmp_path / "green.mkv"
        _make_colored_tone_clip(red, color="0xE02020", freq_hz=440.0, duration=1.5, fps=25)
        _make_colored_tone_clip(blue, color="0x2040E0", freq_hz=880.0, duration=1.5, fps=25)
        _make_colored_tone_clip(green, color="0x20D030", freq_hz=1320.0, duration=2.0, fps=25)

        pid = suite.create_project(ProjectCreate(name="ComplexSeek", width=320, height=240, fps=25))["projectId"]
        a_red = suite.add_local_file(pid, red)["assetId"]
        a_blue = suite.add_local_file(pid, blue)["assetId"]
        a_green = suite.add_local_file(pid, green)["assetId"]

        p = suite.add_clip(
            pid,
            ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track="video", assetId=a_red, sourceStart=0.0, sourceEnd=1.2),
        )
        # Transicao de 0.4s -> segmento combinado ate 2.0s
        p = suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=p["revision"],
                track="video",
                assetId=a_blue,
                sourceStart=0.0,
                sourceEnd=1.2,
                timelineStart=1.2,
                transitionIn={"type": "fade", "duration": 0.4},
            ),
        )
        # Gap entre 2.0s e 2.6s; clipe acelerado 2x de 2.6s a 3.6s
        p = suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=p["revision"],
                track="video",
                assetId=a_green,
                sourceStart=0.0,
                sourceEnd=2.0,
                timelineStart=2.6,
                speed=2.0,
            ),
        )
        # Legenda que avanca alem do ultimo quadro de video (3.6s -> 4.2s)
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=p["revision"],
                track="caption",
                text="CAUDA POS VIDEO",
                timelineStart=3.4,
                duration=0.8,
            ),
        )

        timeline.setProjectId(pid)
        player.setProjectId(pid)
        player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
        wait_until(lambda: player.preview.state in ("ready", "error"), timeout=90)
        assert player.preview.state == "ready", player.preview.message
        wait_until(lambda: player.videoSink.videoFrame().isValid() and not player._preroll)

        index = FrameOrdinalIndex.build(suite.ffprobe, player._composed_path, tmp_path / "index")
        rgb = np.frombuffer(
            run([
                suite.ffmpeg, "-v", "error", "-i", player._composed_path,
                "-an", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
            ]),
            np.uint8,
        ).reshape(index.count, 240, 320, 3)
        # Qt CPU toImage() sem RHI aplica matriz BT.601 sobre stream BT.709;
        # gerar referencia decodificada como BT.601 para validacao estrita de pixel.
        rgb_bt601 = np.frombuffer(
            run([
                suite.ffmpeg, "-v", "error", "-i", player._composed_path,
                "-an", "-fps_mode", "passthrough",
                "-vf", "setparams=colorspace=bt470bg:range=tv,format=rgb24",
                "-f", "rawvideo", "pipe:1",
            ]),
            np.uint8,
        ).reshape(index.count, 240, 320, 3)

        # Clipe 1 (0.4s), meio da transicao (1.0s), clipe 2 (1.6s), gap preto (2.1s), speed 2x (2.7s), cauda legenda (3.5s), EOF (3.8s)
        for point in (0.4, 1.0, 1.6, 2.1, 2.7, 3.5, 3.8, 0.4):
            ordinal = _ordinal_for_time(index, point)
            expected_pts = round(index.pts_at(ordinal) * 1_000_000)
            player.seekSequence(player._timeline_time(point))
            _wait_sink_pts(player, expected_pts)
            frame = player.videoSink.videoFrame()
            image = frame.toImage()
            actual = image.pixelColor(image.width() // 2, image.height() // 2).getRgb()[:3]
            expected = rgb_bt601[ordinal, 120, 160].astype(int)
            assert max(abs(int(a) - int(b)) for a, b in zip(actual, expected, strict=True)) <= 4

        # Verificar cores esperadas no frame de referencia BT.709 em cada regiao
        c_red = rgb[_ordinal_for_time(index, 0.4), 120, 160]
        c_blue = rgb[_ordinal_for_time(index, 1.6), 120, 160]
        c_gap = rgb[_ordinal_for_time(index, 2.1), 120, 160]
        c_green = rgb[_ordinal_for_time(index, 2.7), 120, 160]
        assert c_red[0] > 180 and c_red[2] < 80
        assert c_blue[2] > 180 and c_blue[0] < 80
        assert int(c_gap.max()) <= 25
        assert c_green[1] > 160 and c_green[0] < 80
        # Regiao da legenda na cauda (terco inferior) deve conter texto branco visivel sobre fundo escuro
        tail_patch = rgb[_ordinal_for_time(index, 3.5), 150:230, 60:260]
        assert int(tail_patch.max()) > 160
        assert not errors, errors
    finally:
        if index is not None:
            index.close()
        timeline.sourceFrames.shutdown()
        player.preview.shutdown()
        player.pauseSequence()
        player._player.setSource(QUrl())
        app.processEvents()
        shutdown_suite(suite)


@pytest.mark.ffmpeg
def test_f05_01_playhead_video_and_audio_share_same_time_base(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / "suite")
    player = PlayerController()
    player.bindSuite(suite)
    timeline = TimelineController(suite)
    errors: list[str] = []
    player.errorOccurred.connect(errors.append)
    index = None
    try:
        clips = [
            ("seg_red.mkv", "0xE02020", 440.0, 0),
            ("seg_green.mkv", "0x20D030", 880.0, 1),
            ("seg_blue.mkv", "0x2040E0", 1320.0, 2),
        ]
        pid = suite.create_project(ProjectCreate(name="TimeBaseAV", width=320, height=240, fps=25))["projectId"]
        for idx, (fname, color, freq, _dom) in enumerate(clips):
            src = tmp_path / fname
            _make_colored_tone_clip(src, color=color, freq_hz=freq, duration=1.0, fps=25)
            aid = suite.add_local_file(pid, src)["assetId"]
            suite.add_clip(
                pid,
                ClipCreate(
                    expectedRevision=suite.get_project(pid)["revision"],
                    track="video",
                    assetId=aid,
                    sourceStart=0.0,
                    sourceEnd=1.0,
                    timelineStart=float(idx),
                ),
            )

        timeline.setProjectId(pid)
        player.setProjectId(pid)
        player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
        wait_until(lambda: player.preview.state in ("ready", "error"), timeout=90)
        assert player.preview.state == "ready", player.preview.message
        wait_until(lambda: player.videoSink.videoFrame().isValid() and not player._preroll)

        index = FrameOrdinalIndex.build(suite.ffprobe, player._composed_path, tmp_path / "index")
        raw_pcm = run([
            suite.ffmpeg, "-v", "error", "-i", player._composed_path,
            "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "pipe:1",
        ])
        pcm = np.frombuffer(raw_pcm, dtype=np.float32)

        for t_check, expected_freq, dom_channel in ((0.4, 440.0, 0), (1.4, 880.0, 1), (2.4, 1320.0, 2)):
            ordinal = _ordinal_for_time(index, t_check)
            expected_pts = round(index.pts_at(ordinal) * 1_000_000)
            player.seekSequence(player._timeline_time(t_check))
            _wait_sink_pts(player, expected_pts)
            assert math.isclose(player.sequenceTime, t_check, abs_tol=1e-5)

            image = player.videoSink.videoFrame().toImage()
            actual_rgb = image.pixelColor(image.width() // 2, image.height() // 2).getRgb()[:3]
            assert actual_rgb[dom_channel] > 160
            for ch in (0, 1, 2):
                if ch != dom_channel:
                    assert actual_rgb[ch] < 90

            measured_hz = _dominant_freq_hz(pcm, 48000, t_check - 0.12, t_check + 0.12)
            assert abs(measured_hz - expected_freq) < 15.0, (t_check, measured_hz, expected_freq)
        assert not errors, errors
    finally:
        if index is not None:
            index.close()
        timeline.sourceFrames.shutdown()
        player.preview.shutdown()
        player.pauseSequence()
        player._player.setSource(QUrl())
        app.processEvents()
        shutdown_suite(suite)
