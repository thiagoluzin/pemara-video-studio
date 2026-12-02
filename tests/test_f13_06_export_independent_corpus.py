"""F13.06: corpus multi-formato (MP4/MKV/MOV/HEVC-10bit) validado via FFprobe, decode RGB/PCM e player Qt independente."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite  # noqa: E402
from editor_core.color_pipeline import normalize_pipeline  # noqa: E402
from editor_suite import ClipCreate, GradePatch, ProjectCreate, RenderCreate  # noqa: E402
from tests.test_group_composition import run  # noqa: E402
from tests.test_source_frame_native import wait_until  # noqa: E402


def _wait_job(suite, job_id: str, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = suite.get_job(job_id)
        if job["status"] in ("completed", "failed", "canceled"):
            assert job["status"] == "completed", json.dumps(job, ensure_ascii=False, indent=2)
            return job
        time.sleep(0.03)
    raise AssertionError(f"Job {job_id} timed out")


def _make_clip(path: Path, *, color: str, freq_hz: float, duration: float = 1.0, fps: int = 24) -> None:
    run([
        resolve_ffmpeg(), "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x240:r={fps}:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration}",
        "-vf", "format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
        "-c:v", "ffv1", "-c:a", "pcm_s16le", str(path),
    ])


def _dominant_freq_hz(pcm: np.ndarray, sr: int, start_s: float, end_s: float) -> float:
    i0 = max(0, int(round(start_s * sr)))
    i1 = min(len(pcm), int(round(end_s * sr)))
    seg = pcm[i0:i1]
    assert len(seg) >= 512
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    freqs = np.fft.rfftfreq(len(seg), 1.0 / sr)
    return float(freqs[int(np.argmax(spec))])


def _probe_all(path: Path) -> dict:
    raw = run([
        resolve_ffprobe(), "-v", "error",
        "-show_format", "-show_streams", "-count_frames",
        "-of", "json", str(path),
    ])
    return json.loads(raw)


def _independent_qt_play_and_seek(path: Path, expected_duration_s: float) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Abre e busca em um QMediaPlayer + QVideoSink completamente avulso, sem PlayerController."""
    app = QGuiApplication.instance() or QGuiApplication([])
    player = QMediaPlayer()
    audio = QAudioOutput()
    audio.setMuted(True)
    audio.setVolume(0.0)
    sink = QVideoSink()
    player.setAudioOutput(audio)
    player.setVideoSink(sink)
    errors: list[str] = []
    player.errorOccurred.connect(lambda err, msg: errors.append(f"{err}: {msg}"))
    try:
        player.setSource(QUrl.fromLocalFile(str(path)))
        wait_until(
            lambda: player.mediaStatus() in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia)
            and player.duration() > 0,
            timeout=20,
        )
        assert not errors, errors
        assert player.error() == QMediaPlayer.Error.NoError
        assert abs(player.duration() / 1000.0 - expected_duration_s) <= 0.2

        samples = []
        for target_ms in (250, 1450):
            player.pause()
            player.setPosition(target_ms)
            wait_until(
                lambda target_ms=target_ms: sink.videoFrame().isValid()
                and abs(sink.videoFrame().startTime() / 1000.0 - target_ms) <= 150,
                timeout=15,
            )
            img = sink.videoFrame().toImage()
            assert not img.isNull()
            samples.append(img.pixelColor(img.width() // 2, img.height() // 2).getRgb()[:3])
        return samples[0], samples[1]
    finally:
        player.stop()
        player.setSource(QUrl())
        player.setVideoSink(None)
        player.setAudioOutput(None)
        player.deleteLater()
        app.processEvents()


@pytest.mark.ffmpeg
@pytest.mark.parametrize("container,hdr_mode", [
    ("mp4", False),
    ("mkv", False),
    ("mov", False),
    ("mp4", True),
])
def test_f13_06_independent_player_ffprobe_and_reference_decode(tmp_path, container, hdr_mode):
    suite = create_suite(tmp_path / "suite")
    try:
        clip1 = tmp_path / "red.mkv"
        clip2 = tmp_path / "blue.mkv"
        _make_clip(clip1, color="0xD82020", freq_hz=440.0, duration=1.0, fps=24)
        _make_clip(clip2, color="0x2040D8", freq_hz=880.0, duration=1.0, fps=24)

        pid = suite.create_project(ProjectCreate(name="ExportCorpus", width=320, height=240, fps=24))["projectId"]
        a1 = suite.add_local_file(pid, clip1)["assetId"]
        a2 = suite.add_local_file(pid, clip2)["assetId"]

        p = suite.add_clip(
            pid,
            ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track="video", assetId=a1, sourceStart=0.0, sourceEnd=1.0),
        )
        p = suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=p["revision"],
                track="video",
                assetId=a2,
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=1.0,
                transitionIn={"type": "fade", "duration": 0.25},
            ),
        )
        p = suite.add_clip(
            pid,
            ClipCreate(expectedRevision=p["revision"], track="caption", text="EXPORT OK", timelineStart=0.1, duration=1.5),
        )
        if hdr_mode:
            cm = normalize_pipeline({
                "version": 3,
                "enabled": True,
                "input": "bt709",
                "working": "bt2020",
                "output": "bt2020",
                "outputTransfer": "smpte2084",
                "sourcePeakNits": 1000,
                "targetNits": 100,
            })
            p = suite.set_grade(pid, GradePatch(expectedRevision=p["revision"], enabled=True, colorManagement=cm))

        out_dir = tmp_path / f"out_{container}_{'hdr' if hdr_mode else 'sdr'}"
        _wait_job(
            suite,
            suite.start_render(
                pid,
                RenderCreate(expectedRevision=p["revision"], encoder="cpu", container=container, outputDir=str(out_dir)),
            )["jobId"],
        )
        exported = next(out_dir.glob(f"*.{container}"))
        assert exported.exists() and exported.stat().st_size > 0

        # 1) FFprobe independente
        probe = _probe_all(exported)
        v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
        a_stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
        expected_dur = 1.75
        assert v_stream["width"] == 320 and v_stream["height"] == 240
        assert abs(float(probe["format"]["duration"]) - expected_dur) <= 0.12
        assert a_stream["sample_rate"] == "48000" and int(a_stream["channels"]) == 1
        if hdr_mode:
            assert v_stream["codec_name"] == "hevc"
            assert v_stream["pix_fmt"] == "yuv420p10le"
            assert v_stream.get("color_transfer") == "smpte2084"
        else:
            assert v_stream["codec_name"] == "h264"
            assert v_stream["pix_fmt"] == "yuv420p"

        nb_frames = int(v_stream.get("nb_read_frames") or v_stream.get("nb_frames"))
        assert nb_frames == 42, nb_frames  # 1.75s * 24fps

        # 2) Decode integral independente (RGB + PCM FFT)
        run([resolve_ffmpeg(), "-v", "error", "-xerror", "-i", str(exported), "-f", "null", "-"])
        raw_rgb = run([
            resolve_ffmpeg(), "-v", "error", "-i", str(exported),
            "-an", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
        ])
        frames = np.frombuffer(raw_rgb, dtype=np.uint8).reshape(nb_frames, 240, 320, 3)
        seg1_px = frames[5, 120, 160]
        seg2_px = frames[36, 120, 160]
        margin = 35 if hdr_mode else 60
        assert int(seg1_px[0]) > int(seg1_px[2]) + margin, seg1_px
        assert int(seg2_px[2]) > int(seg2_px[0]) + margin, seg2_px

        raw_pcm = run([
            resolve_ffmpeg(), "-v", "error", "-i", str(exported),
            "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "pipe:1",
        ])
        pcm = np.frombuffer(raw_pcm, dtype=np.float32)
        assert abs(_dominant_freq_hz(pcm, 48000, 0.2, 0.6) - 440.0) < 15.0
        assert abs(_dominant_freq_hz(pcm, 48000, 1.25, 1.65) - 880.0) < 15.0

        # 3) Player independente (QMediaPlayer + QVideoSink fora do EditorSuite/PlayerController)
        qt_s1, qt_s2 = _independent_qt_play_and_seek(exported, expected_dur)
        qt_margin = 20 if hdr_mode else 40
        assert qt_s1[0] > qt_s1[2] + qt_margin, (container, hdr_mode, qt_s1)
        assert qt_s2[2] > qt_s2[0] + qt_margin, (container, hdr_mode, qt_s2)
    finally:
        shutdown_suite(suite)
