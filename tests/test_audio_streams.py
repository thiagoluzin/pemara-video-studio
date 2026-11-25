"""Seleção de idioma: contratos e mídia FFmpeg real, sem serviço de IA."""

import json
import subprocess
import time

import numpy as np
import pytest
from PySide6.QtGui import QGuiApplication

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite
from desktop.controllers.timeline_controller import TimelineController
from desktop.controllers.export_controller import ExportController
from editor_core.audio_streams import audio_stream_catalog
from editor_suite import ClipCreate, ClipPatch, EditorSuiteError, PreviewCreate, ProjectCreate


def run(command):
    return subprocess.run(command, check=True, capture_output=True, timeout=60)


@pytest.fixture
def media(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    ff = resolve_ffmpeg()
    path = tmp_path / "idiomas.mkv"
    run(
        [
            ff,
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=25:duration=4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:sample_rate=48000:duration=4",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "pcm_s16le",
            "-metadata:s:a:0",
            "language=eng",
            "-metadata:s:a:1",
            "language=por",
            "-metadata:s:a:1",
            "title=Português",
            str(path),
        ]
    )
    suite = create_suite(tmp_path / "editor")
    p = suite.create_project(ProjectCreate(name="Idiomas", width=320, height=240, fps=25))
    pid = p["projectId"]
    asset = suite.add_local_file(pid, path)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=suite.get_project(pid)["revision"],
            track="video",
            assetId=asset["assetId"],
        ),
    )
    ctl = TimelineController(suite)
    ctl.setProjectId(pid)
    cid = suite.get_project(pid)["clips"][0]["clipId"]
    try:
        yield app, suite, pid, cid, asset, ctl, ff, tmp_path
    finally:
        shutdown_suite(suite)


def frequency(ff, path):
    data = run(
        [
            ff,
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "-",
        ]
    ).stdout
    samples = np.frombuffer(data, dtype="<f4")[8000:24000]
    assert len(samples) == 16000
    return int(np.argmax(np.abs(np.fft.rfft(samples))))


def test_catalog_and_selection_history(media):
    _, suite, pid, cid, asset, ctl, _, _ = media
    assert [s["language"] for s in asset["audioStreams"]] == ["eng", "por"]
    assert [s["index"] for s in asset["audioStreams"]] == [1, 2]
    assert ctl.setClipAudioStream(cid, 1)
    assert suite.get_project(pid)["clips"][0]["audioStream"] == 1
    assert ctl.undoLast()["ok"]
    assert suite.get_project(pid)["clips"][0].get("audioStream") is None
    assert ctl.redoLast()["ok"]
    assert suite.get_project(pid)["clips"][0]["audioStream"] == 1
    assert ctl.splitClip(cid, 2)
    assert [c["audioStream"] for c in suite.get_project(pid)["clips"]] == [1, 1]
    before = suite.get_project(pid)
    with pytest.raises(EditorSuiteError, match="faixa de áudio"):
        suite.patch_clip(pid, cid, ClipPatch(expectedRevision=before["revision"], audioStream=2))
    assert suite.get_project(pid) == before


def test_export_preview_and_transcript_use_chosen_stream(media):
    _, suite, pid, cid, asset, ctl, ff, folder = media
    assert ctl.setClipAudioStream(cid, 1)
    project = suite.get_project(pid)
    for preview in (False, True):
        out = folder / f"output-{preview}.mp4"
        cmd, _ = suite._render_command(
            project,
            out,
            profile="quality",
            encoder="cpu",
            work_dir=folder,
            preview=preview,
            spec={"resolutionDivisor": 1} if preview else {},
        )
        run(cmd)
        assert frequency(ff, out) == 880
        streams = json.loads(
            run([suite.ffprobe, "-v", "error", "-show_streams", "-of", "json", str(out)]).stdout
        )["streams"]
        assert any(s["codec_type"] == "audio" for s in streams)
        run([ff, "-v", "error", "-xerror", "-i", str(out), "-f", "null", "-"])
    job = suite._create_job(pid, "captions", "Validando áudio para transcrever")
    output = folder / "transcricao.wav"
    assert suite._prepare_caption_audio(job["jobId"], project, {"source": "project"}, output)
    assert frequency(ff, output) == 880


def test_cached_preview_invalidates_audio_selection(media):
    app, suite, pid, cid, asset, ctl, ff, folder = media

    def preview():
        p = suite.get_project(pid)
        job = suite.start_preview(
            pid,
            PreviewCreate(expectedRevision=p["revision"], resolutionDivisor=1, segmentCache=True),
        )
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            app.processEvents()
            current = suite.get_job(job["jobId"])
            if current["status"] in ("completed", "failed", "canceled"):
                break
            time.sleep(0.02)
        assert current["status"] == "completed", current
        meta = current["result"]["preview"]
        return suite._preview_dir(pid) / meta["filename"]

    assert frequency(ff, preview()) == 440
    assert ctl.setClipAudioStream(cid, 1)
    assert frequency(ff, preview()) == 880


def test_empty_catalog_and_sparse_absolute_indices():
    assert audio_stream_catalog([]) == []
    rows = audio_stream_catalog(
        [{"codec_type": "video", "index": 0}, {"codec_type": "audio", "index": 4, "channels": 6}]
    )
    assert rows[0]["ordinal"] == 0 and rows[0]["index"] == 4


def test_legacy_asset_discovery_is_async_and_preserves_project(media):
    app, suite, pid, cid, asset, ctl, _, _ = media
    with suite.lock:
        project = suite._load_project(pid)
        project["assets"][0].pop("audioStreams")
        suite._save_project(project)
    ctl.refresh()
    assert ctl.loadClipAudioStreams(cid)
    assert ctl.audioStreamsLoading
    deadline = time.monotonic() + 10
    while ctl.audioStreamsLoading and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert not ctl.audioStreamsLoading
    restored = suite.get_project(pid)
    assert [s["language"] for s in restored["assets"][0]["audioStreams"]] == ["eng", "por"]
    assert restored["clips"] == project["clips"]
    assert ctl.setClipAudioStream(cid, 1)
    ctl.setProjectId("")
    ctl.setProjectId(pid)
    assert suite.get_project(pid)["clips"][0]["audioStream"] == 1


def test_unlinked_video_not_transcribed(media):
    _, suite, pid, cid, _, ctl, _, _ = media
    assert ctl.setAudioLinked(cid, False)
    assert suite._caption_audio_clips(suite.get_project(pid)) == []


def test_selected_audio_preserves_initial_delay(media):
    _, suite, pid, _, _, _, ff, folder = media
    delayed = folder / "delayed.mkv"
    run(
        [
            ff,
            "-v",
            "error",
            "-y",
            "-i",
            str(folder / "idiomas.mkv"),
            "-itsoffset",
            "1",
            "-i",
            str(folder / "idiomas.mkv"),
            "-map",
            "0:v",
            "-map",
            "0:a:0",
            "-map",
            "1:a:1",
            "-c",
            "copy",
            str(delayed),
        ]
    )
    project = suite.create_project(ProjectCreate(name="Atraso", width=320, height=240, fps=25))
    pid = project["projectId"]
    asset = suite.add_local_file(pid, delayed)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=suite.get_project(pid)["revision"],
            track="video",
            assetId=asset["assetId"],
            audioStream=1,
            sourceEnd=4,
        ),
    )
    project = suite.get_project(pid)
    output = folder / "delayed-output.mp4"
    cmd, _ = suite._render_command(
        project, output, profile="quality", encoder="cpu", work_dir=folder
    )
    run(cmd)
    data = run(
        [
            ff,
            "-v",
            "error",
            "-i",
            str(output),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "-",
        ]
    ).stdout
    samples = np.frombuffer(data, dtype="<f4")
    assert np.sqrt(np.mean(samples[3200:12800] ** 2)) < 0.001
    assert np.sqrt(np.mean(samples[24000:32000] ** 2)) > 0.02
    clip = project["clips"][0]
    suite.patch_clip(
        pid,
        clip["clipId"],
        ClipPatch(expectedRevision=project["revision"], sourceStart=0.5, sourceEnd=3.5),
    )
    project = suite.get_project(pid)
    cmd, _ = suite._render_command(
        project, output, profile="quality", encoder="cpu", work_dir=folder
    )
    run(cmd)
    job = suite._create_job(pid, "captions", "Validando atraso após corte")
    caption = folder / "delayed-caption.wav"
    assert suite._prepare_caption_audio(job["jobId"], project, {"source": "project"}, caption)
    for path in (output, caption):
        data = run(
            [
                ff,
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "f32le",
                "-",
            ]
        ).stdout
        samples = np.frombuffer(data, dtype="<f4")
        assert np.sqrt(np.mean(samples[1600:4800] ** 2)) < 0.001
        assert np.sqrt(np.mean(samples[11200:16000] ** 2)) > 0.02


def test_tvbox_export_controller_creates_stereo_compatible_file(media):
    app, suite, pid, cid, _, ctl, ff, folder = media
    assert ctl.setClipAudioStream(cid, 1)
    exporter = ExportController(suite)
    exporter.setProjectId(pid)
    exporter.setTvBoxMode(True)
    # Opções da exportação comum não podem furar os limites do perfil.
    assert exporter.startExport("2160p", "mkv", "cpu", 60, str(folder / "tvbox"))
    deadline = time.monotonic() + 45
    while exporter.state == "working" and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert exporter.state == "done", exporter.message
    output = exporter.outputPath
    info = json.loads(
        run(
            [suite.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", output]
        ).stdout
    )
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert video["codec_name"] == "h264" and "Baseline" in video["profile"]
    assert video["level"] == 31 and video["pix_fmt"] == "yuv420p"
    assert (video["width"], video["height"]) == (854, 480)
    assert video["r_frame_rate"] == "25/1"
    assert audio["codec_name"] == "aac" and audio["channels"] == 2
    assert audio["profile"] == "LC" and audio["sample_rate"] == "48000"
    assert "mp4" in info["format"]["format_name"]
    assert abs(float(info["format"]["duration"]) - 4) < 0.1
    assert frequency(ff, output) == 880
    run([ff, "-v", "error", "-xerror", "-i", output, "-f", "null", "-"])
