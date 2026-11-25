"""Composição real FFmpeg + decoder Qt: imagem, mixagem, revisão e transporte."""
from __future__ import annotations

import os
import json
import sys
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtTest import QTest

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from desktop.controllers.player_controller import PlayerController
from desktop.controllers.timeline_controller import TimelineController
from editor_suite import ClipCreate, GradePatch, ProjectCreate, RenderCreate


def wait_for(predicate, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        QTest.qWait(20)
    assert predicate(), "Condição Qt/job não atingida dentro do prazo"


def run(args):
    return subprocess.run(args, check=True, capture_output=True, timeout=60)


@pytest.fixture()
def composed(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    ff = resolve_ffmpeg()
    run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
         "color=c=0x203040:s=640x360:d=2:r=25", "-f", "lavfi", "-i",
         "sine=frequency=440:duration=2", "-shortest", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", str(tmp_path / "base.mp4")])
    run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
         "color=c=red:s=160x90:d=2:r=25", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", str(tmp_path / "overlay.mp4")])
    run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=frequency=880:duration=2", str(tmp_path / "music.wav")])
    suite = create_suite(tmp_path / "editor_suite")
    pid = suite.create_project(ProjectCreate(name="Composição", width=640, height=360, fps=25))["projectId"]
    for name, track, extra in [("base.mp4", "video", {}), ("overlay.mp4", "overlay",
                              {"overlayScale": .25, "overlayX": 0., "overlayY": 0.}),
                              ("music.wav", "music", {})]:
        asset = suite.add_local_file(pid, tmp_path / name)
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                       track=track, assetId=asset["assetId"], timelineStart=0, duration=2, **extra))
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                   track="caption", text="DIAGNOSTICO", timelineStart=0, duration=2))
    suite.set_grade(pid, GradePatch(expectedRevision=suite.get_project(pid)["revision"],
                                   enabled=True, brightness=.2))
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    player = PlayerController()
    player.bindSuite(suite)
    player.preview._timer.setInterval(30)
    player.preview._debounce.setInterval(30)
    frames, errors = [], []
    player.videoSink.videoFrameChanged.connect(
        lambda f: frames.append(f.toImage()) if f.isValid() else None)
    player.errorOccurred.connect(errors.append)
    player.setProjectId(pid)
    player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
    try:
        yield app, suite, pid, player, frames, errors, ff, tmp_path
    finally:
        player.preview.shutdown()
        player.pauseSequence()
        player._player.setSource(QUrl())
        QTest.qWait(50)
        shutdown_suite(suite)


def ready(player, frames):
    wait_for(lambda: player.preview.state in ("ready", "error"))
    assert player.preview.state == "ready", player.preview.message
    wait_for(lambda: bool(frames) and not player._preroll)
    assert player.composedActive



def test_composed_matches_export_image_audio_and_paused_seek(tmp_path):
    """A imagem deve vir do contexto gráfico nativo, como no aplicativo.

    Qt 6.11.2 offscreen cai num conversor CPU YUV com coeficientes fixos,
    mesmo quando o quadro reporta BT.709. O processo separado usa QPA
    windows, sem janela visível, e executa o contrato inteiro intacto.
    """
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    env["TESTES_COMPLETOS"] = "1"
    if sys.platform == "win32":
        env["QT_QPA_PLATFORM"] = "windows"
    env["PVS_NATIVE_PREVIEW_ARTIFACT"] = str(tmp_path / "native-media")
    result = subprocess.run([sys.executable, "-m", "pytest",
        "tests/preview_desktop_native_case.py", "-q", "--junitxml=" + str(tmp_path / "native.xml")],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, timeout=150)
    (tmp_path / "native.log").write_bytes(result.stdout + result.stderr)
    assert result.returncode == 0, (result.stdout + result.stderr).decode(errors="replace")


def _exercise_composed_matches_export_image_audio_and_paused_seek(composed):
    _, suite, pid, player, frames, errors, ff, folder = composed
    revision = suite.get_project(pid)["revision"]
    ready(player, frames)
    preview = Path(player._composed_path)
    assert suite.cache_info(pid)["cache"]["previews"]["bytes"] >= preview.stat().st_size
    assert player._composed_meta["fps"] == 25
    assert (frames[-1].width(), frames[-1].height()) == (640, 360)
    assert suite.get_project(pid)["revision"] == revision
    assert player._player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    assert not player.sequencePlaying
    count = len(frames)
    timestamps = []
    notified_positions = []
    player.positionChanged.connect(lambda: notified_positions.append(player.position))
    player.videoSink.videoFrameChanged.connect(
        lambda f: timestamps.append(f.startTime()) if f.isValid() else None)
    player.seekSequence(.8)
    assert 800 in notified_positions
    # Os dois callbacks podem ser entregues separadamente sob carga. Esperar
    # também a medição do timestamp antes de conferir o quadro buscado.
    wait_for(lambda: len(frames) > count and bool(timestamps) and not player._preroll)
    assert player.sequenceTime == .8
    assert abs(player._player.position() - 800) < 90
    assert abs(timestamps[-1] / 1_000_000 - .8) < .06
    preview_image = frames[-1]
    job = suite.start_render(pid, RenderCreate(expectedRevision=revision, encoder="cpu",
                            profile="quality", outputDir=str(folder / "out")))
    wait_for(lambda: suite.get_job(job["jobId"])["status"] in ("completed", "failed"))
    assert suite.get_job(job["jobId"])["status"] == "completed"
    export = next((folder / "out").glob("*.mp4"))
    png = folder / "export.png"
    run([ff, "-v", "error", "-y", "-ss", "0.8", "-i", str(export), "-frames:v", "1", str(png)])
    output = QImage(str(png))
    assert output.size() == preview_image.size()
    # Centro da base e centro do overlay reduzido; o decoder antigo mostrava tudo vermelho.
    for x, y in [(320, 180), (60, 35)]:
        actual = preview_image.pixelColor(x, y).getRgb()[:3]
        expected = output.pixelColor(x, y).getRgb()[:3]
        assert max(abs(a - b) for a, b in zip(actual, expected, strict=True)) <= 10
    # Comparação do quadro inteiro inclui texto queimado, dimensões e posição.
    a = preview_image.convertToFormat(QImage.Format.Format_RGB888)
    b = output.convertToFormat(QImage.Format.Format_RGB888)
    diff = np.abs(np.frombuffer(a.bits(), dtype=np.uint8).astype(float)
                  - np.frombuffer(b.bits(), dtype=np.uint8).astype(float))
    assert diff.mean() < 4
    for path in (preview, export):
        raw = run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
                   "-f", "f32le", "pipe:1"]).stdout
        samples = np.frombuffer(raw, dtype="<f4")[12000:60000]
        spectrum = np.abs(np.fft.rfft(samples))
        for hz in (440, 880):
            assert spectrum[hz] > spectrum.max() * .25
    player.playSequence()
    wait_for(lambda: player.sequenceTime == 2 and not player.sequencePlaying, timeout=15)
    assert player.sequenceTime == 2
    QTest.qWait(2200)
    assert errors == []


def test_quality_cache_invalidation_cancel_and_project_switch(composed):
    _, suite, pid, player, frames, _, _, _ = composed
    ready(player, frames)
    full_image = frames[-1].copy()
    original_path = player._composed_path
    original_revision = suite.get_project(pid)["revision"]
    player.preview.setDivisor(2)
    assert not player.composedActive

    frames.clear()
    ready(player, frames)
    assert (frames[-1].width(), frames[-1].height()) == (320, 180)
    # A menor resolução não pode aumentar a fonte mínima ou mudar a composição.
    def text_bounds(img):
        image = img.convertToFormat(QImage.Format.Format_RGB888)
        pixels = np.frombuffer(image.bits(), dtype=np.uint8).reshape(image.height(), image.width(), 3)
        y, x = np.where(np.all(pixels[image.height() // 2:] > 180, axis=2))
        return np.array([x.min(), x.max(), y.min(), y.max()])
    expected = full_image.scaled(320, 180)
    assert np.max(np.abs(text_bounds(frames[-1]) - text_bounds(expected))) <= 2
    assert player._composed_path != original_path
    assert suite.get_project(pid)["revision"] == original_revision
    # Alternar de volta usa o cache identificado, sem novo job.
    player.preview.setDivisor(1)
    assert player.preview.state == "ready"
    assert player._composed_path == original_path
    assert not player.preview._job
    suite.set_grade(pid, GradePatch(expectedRevision=original_revision, enabled=True, brightness=0))
    player.refreshPreview()
    assert not player.composedActive
    player.preview.cancel()
    QTest.qWait(100)
    assert player.preview.state == "canceled"
    player.preview.retry()
    frames.clear()
    ready(player, frames)
    assert player._composed_path != original_path
    assert frames[-1].pixelColor(320, 180).red() < 50
    identity = player.preview._identity
    project = suite.get_project(pid)
    path = suite._asset_local_path(project, project["assets"][0]["assetId"])
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000))
    player.refreshPreview()
    assert player.preview._identity != identity
    assert not player.composedActive
    # Trocar de projeto durante o debounce cancela geração e limpa o quadro antigo.
    other = suite.create_project(ProjectCreate(name="Vazio"))["projectId"]
    player.setProjectId(other)
    player.setSequence([], 0, 30)
    QTest.qWait(150)
    assert player.preview.state == "idle"
    assert not player.preview.managed
    assert not player.hasSequence
    assert not player.composedActive


def test_playback_and_paused_resolution_are_independent_and_keep_playhead(composed):
    _, _, _, player, frames, _, _, _ = composed
    ready(player, frames)
    full_path = player._composed_path
    assert player._composed_meta["width"] == 640

    player.preview.setPlaybackDivisor(2)
    assert player.preview.playbackDivisor == 2
    assert player.preview.pausedDivisor == 1
    assert player.preview.divisor == 1  # seleção de reprodução não degrada quadro pausado
    assert player._composed_path == full_path

    player.seekSequence(.4)
    player.playSequence()
    wait_for(lambda: player.sequencePlaying and player._composed_meta.get("width") == 320)
    wait_for(lambda: bool(frames) and not player._preroll)
    assert player.preview.divisor == 2
    frames.clear()

    paused_at = player.sequenceTime
    player.pauseSequence()
    assert player.sequenceTime == paused_at
    assert player.preview.divisor == 1
    assert player.preview.playbackDivisor == 2
    assert player.preview.pausedDivisor == 1
    wait_for(lambda: player.preview.state == "ready" and player._composed_meta.get("width") == 640)
    wait_for(lambda: bool(frames) and not player._preroll)
    assert player._composed_path == full_path
    assert player.sequenceTime == paused_at
    assert (frames[-1].width(), frames[-1].height()) == (640, 360)


def test_playback_resolution_measures_composition_and_decoder_without_changing_export(composed):
    _, suite, pid, player, frames, _, ff, folder = composed
    expected_dimensions = {1: (640, 360), 2: (320, 180), 4: (160, 90), 8: (80, 44)}
    original = suite.get_project(pid)
    measured = []
    ready(player, frames)

    for divisor, dimensions in expected_dimensions.items():
        if divisor != 1:
            player.preview.setDivisor(divisor)
            frames.clear()
            ready(player, frames)
        assert (player._composed_meta["width"], player._composed_meta["height"]) == dimensions
        assert player.preview.compositionDurationMs >= 0
        assert not player.preview.compositionCacheHit

        frames.clear()
        player.playSequence()
        deadline = time.monotonic() + .35
        while time.monotonic() < deadline:
            QTest.qWait(20)
        rate_window = dict(player.frameDropMetrics)
        player.pauseSequence()
        assert rate_window["measurementFrames"] > 1
        assert rate_window["measuredFps"] > 0
        decoder_state = player.decoderAccelerationState
        if sys.platform == "win32":
            assert decoder_state in {"hardware", "software"}, player.decoderAccelerationDetail
        measured.append({
            "divisor": divisor,
            "width": dimensions[0],
            "height": dimensions[1],
            "compositionMs": player.preview.compositionDurationMs,
            "decoderFps": round(rate_window["measuredFps"], 2),
            "decoder": player.decoderAccelerationLabel,
            "frames": rate_window["measurementFrames"],
            "dropped": rate_window["dropped"],
        })

    assert suite.get_project(pid)["revision"] == original["revision"]
    export_dir = folder / "resolution-export"
    job = suite.start_render(pid, RenderCreate(expectedRevision=original["revision"],
                             encoder="cpu", profile="quality", outputDir=str(export_dir)))
    wait_for(lambda: suite.get_job(job["jobId"])["status"] in ("completed", "failed"))
    result = suite.get_job(job["jobId"])
    assert result["status"] == "completed", result.get("message")
    export = next(export_dir.glob("*.mp4"))
    ffprobe = resolve_ffprobe()
    probe = json.loads(run([ffprobe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "json",
                            str(export)]).stdout)
    stream = probe["streams"][0]
    assert (stream["width"], stream["height"]) == (640, 360)
    print("PLAYBACK_RESOLUTION_BENCHMARK=" + json.dumps(measured, sort_keys=True))


def test_clean_output_receives_same_decoded_pixels_pts_and_audio_without_restart(composed):
    _, _, _, player, frames, errors, _, _ = composed
    ready(player, frames)
    primary = player._player.videoSink()
    decoder, audio = player._player, player._audio
    output = QVideoSink()
    player.programOutput.attachSink(output)
    assert player.programOutput.toggleSelected()
    assert output.videoFrame().isValid()
    assert output.videoFrame().toImage() == primary.videoFrame().toImage()
    assert output.videoFrame().startTime() == primary.videoFrame().startTime()
    primary_pts, output_pts = [], []
    primary.videoFrameChanged.connect(lambda f: primary_pts.append(f.startTime()) if f.isValid() else None)
    output.videoFrameChanged.connect(lambda f: output_pts.append(f.startTime()) if f.isValid() else None)
    player.playSequence()
    QTest.qWait(300)
    player.pauseSequence()
    assert len(output_pts) >= 3 and output_pts == primary_pts
    assert decoder.audioOutput() is audio and decoder.videoSink() is primary
    source, position, clock = decoder.source(), decoder.position(), player.sequenceTime
    player.programOutput.close()
    assert not output.videoFrame().isValid()
    assert decoder.source() == source and decoder.position() == position
    assert player.sequenceTime == clock
    assert player.programOutput.toggleSelected()
    assert output.videoFrame().toImage() == primary.videoFrame().toImage()
    player._invalidate_preview()
    assert not output.videoFrame().isValid()
    player.programOutput.close()
    player.programOutput.attachSink(None)
    assert not errors


def test_transition_time_map_end_and_retry_with_open_decoder(composed):
    _, suite, pid, player, frames, errors, _, _ = composed
    ready(player, frames)
    path = player._composed_path
    player.preview.retry()
    frames.clear()
    ready(player, frames)
    assert player._composed_path == path
    project = suite.get_project(pid)
    asset_id = next(c["assetId"] for c in project["clips"] if c["track"] == "video")
    suite.add_clip(pid, ClipCreate(expectedRevision=project["revision"], track="video",
                   assetId=asset_id, timelineStart=2, duration=2,
                   transitionIn={"type": "fade", "duration": .5}))
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
    frames.clear()
    ready(player, frames)
    assert player._composed_meta["duration"] == pytest.approx(3.5)
    assert player._timeline_time(2.5) == 3
    count = len(frames)
    player.seekSequence(3)
    wait_for(lambda: len(frames) > count and not player._preroll)
    assert abs(player._player.position() - 2500) < 90
    player.playSequence()
    wait_for(lambda: player.sequenceTime == 4 and not player.sequencePlaying, timeout=10)
    assert errors == []


@pytest.mark.parametrize("divisor, dimensions, display", [(4, (160, 90), (160, 90)),
                                                        (8, (80, 44), (80, 45))])
def test_quarter_eighth_and_failure_recovery(composed, divisor, dimensions, display):
    _, suite, pid, player, frames, _, _, _ = composed
    ready(player, frames)
    player.preview.setDivisor(divisor)
    frames.clear()
    ready(player, frames)
    assert (player._composed_meta["width"], player._composed_meta["height"]) == dimensions
    # O decoder aplica o SAR: a dimensão codificada precisa ser par para
    # yuv420p, enquanto o QImage preserva a proporção original de 16:9.
    assert (frames[-1].width(), frames[-1].height()) == display
    # Fonte indisponível: erro explícito, sem quadro obsoleto; restaurar a
    # mídia muda o fingerprint e recupera a prévia automaticamente.
    project = suite.get_project(pid)
    path = suite._asset_local_path(project, project["assets"][0]["assetId"])
    held = path.with_name(path.name + ".held")
    path.rename(held)
    try:
        player.refreshPreview()
        assert not player.composedActive
        wait_for(lambda: player.preview.state == "error")
        assert player.preview.message
        assert not player.playing
    finally:
        held.rename(path)
    player.refreshPreview()
    frames.clear()
    ready(player, frames)
