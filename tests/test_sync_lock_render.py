"""Ripple/insercao com audio separado: preview/export e emendas realmente decodadas."""
from __future__ import annotations

import json
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from app.bootstrap import create_suite, shutdown_suite, resolve_ffmpeg, resolve_ffprobe
from editor_suite import ClipCreate, ClipPatch, ProjectCreate, RenderCreate, PreviewCreate, TrackPatch
from editor_core.edit_commands import EditCommandManager, RippleDeleteCommand, InsertClipCommand
from copilot.task_groups import get_history
from editor_core.common import ClipRippleTrim


def run(args):
    return subprocess.run(args, capture_output=True, check=True, timeout=60).stdout


def wait_job(s, jid):
    for _ in range(3000):
        state = s.get_job(jid)
        if state["status"] in {"completed", "failed", "canceled"}:
            assert state["status"] == "completed", state
            return state
        QTest.qWait(20)
    raise AssertionError("Render nao terminou em 60 s")


def test_sync_lock_real_media_preview_export_and_history(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    source, audio = tmp_path / "fonte.mp4", tmp_path / "voz.wav"
    inputs = []
    for color in ("red", "blue", "green"):
        inputs += ["-f", "lavfi", "-i", f"color={color}:s=320x240:r=25:d=1"]
    for hz in (440, 660, 880):
        inputs += ["-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration=1"]
    run([ff, "-v", "error", "-y", *inputs, "-filter_complex",
         "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v];[3:a][4:a][5:a]concat=n=3:v=0:a=1[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(source)])
    run([ff, "-v", "error", "-y", "-i", str(source), "-vn", str(audio)])
    s = create_suite(tmp_path / "editor_suite")
    evidence = {"stages": {}, "assertions": []}
    try:
        pid = s.create_project(ProjectCreate(name="Sync A V", width=320, height=240, fps=25))["projectId"]
        v = s.add_local_file(pid, source)["assetId"]
        a = s.add_local_file(pid, audio)["assetId"]
        ids = {}
        for lane, aid in (("video", v), ("voice", a)):
            for i in range(3):
                before = {c["clipId"] for c in s.get_project(pid)["clips"]}
                result = s.add_clip(pid, ClipCreate(expectedRevision=s.get_project(pid)["revision"],
                    track=lane, assetId=aid, timelineStart=i, sourceStart=i, sourceEnd=i+1))
                ids[lane, i] = next(c["clipId"] for c in result["clips"] if c["clipId"] not in before)
                if lane == "video":
                    s.patch_clip(pid, ids[lane, i], ClipPatch(
                        expectedRevision=s.get_project(pid)["revision"], muted=True))
        s.patch_track(pid, "voice", TrackPatch(expectedRevision=s.get_project(pid)["revision"], syncLock=True))
        manager = EditCommandManager(s, get_history(s))
        manager.execute(pid, RippleDeleteCommand(clip_id=ids["video", 1],
                                                clip_ids=[ids["video", 1], ids["voice", 1]]))

        def validate(stage, colors, tones, durations=None):
            durations = durations or [1] * len(colors)
            total = sum(durations)
            project = s.get_project(pid)
            out = tmp_path / stage
            render = s.start_render(pid, RenderCreate(expectedRevision=project["revision"],
                encoder="cpu", profile="quality", outputDir=str(out)))
            wait_job(s, render["jobId"])
            export = next(out.glob("*.mp4"))
            preview_job = s.start_preview(pid, PreviewCreate(expectedRevision=s.get_project(pid)["revision"],
                resolutionDivisor=1, segmentCache=True,
                sourceKey=hashlib.sha256(stage.encode()).hexdigest()[:32]))
            result = wait_job(s, preview_job["jobId"])
            meta = result["result"]["preview"]
            preview = s._preview_dir(pid) / meta["filename"]
            files = {}
            for kind, path in (("export", export), ("preview", preview)):
                streams = json.loads(run([probe, "-v", "error", "-show_streams", "-show_format",
                                          "-of", "json", str(path)]))
                video_stream = next(t for t in streams["streams"] if t["codec_type"] == "video")
                audio_stream = next(t for t in streams["streams"] if t["codec_type"] == "audio")
                assert (video_stream["width"], video_stream["height"]) == (320, 240)
                assert abs(float(streams["format"]["duration"]) - total) < .1
                assert abs(float(video_stream["duration"]) - float(audio_stream["duration"])) < .1
                raw = run([ff, "-v", "error", "-i", str(path), "-an", "-pix_fmt", "rgb24",
                           "-f", "rawvideo", "pipe:1"])
                frames = np.frombuffer(raw, np.uint8).reshape(-1, 240, 320, 3)
                assert len(frames) == round(total*25)
                cursor = 0
                for i, color in enumerate(colors):
                    count = round(durations[i]*25)
                    pixels = frames[cursor:cursor+count, 120, 160]
                    cursor += count
                    assert np.all(pixels.argmax(axis=1) == color), (stage, kind, i, pixels)
                    assert np.all(pixels[:, color] > 90)
                pcm = np.frombuffer(run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1",
                    "-ar", "48000", "-f", "f32le", "pipe:1"]), dtype="<f4")
                cursor = 0
                for i, hz in enumerate(tones):
                    count = round(durations[i]*48000)
                    chunk = pcm[cursor+count//4:cursor+3*count//4]
                    cursor += count
                    spectrum = np.abs(np.fft.rfft(chunk))
                    peak_hz = int(spectrum.argmax())*48000/len(chunk)
                    assert abs(peak_hz-hz) <= 2, (stage, kind, i, peak_hz)
                files[kind] = {"path": str(path), "frames": len(frames), "streams": streams}
                target = os.environ.get("PVS_SYNC_LOCK_EVIDENCE", "")
                if target:
                    directory = Path(target)
                    directory.mkdir(parents=True, exist_ok=True)
                    copied = directory / f"{stage}_{kind}.mp4"
                    shutil.copy2(path, copied)
                    files[kind]["savedPath"] = str(copied)
            evidence["stages"][stage] = files
            evidence["assertions"].append({"stage": stage, "colors": colors, "tones": tones,
                                           "video_audio_match": True, "decode_errors": False})

        validate("ripple", [0, 1], [440, 880])
        manager.execute(pid, InsertClipCommand(track="video", asset_id=v, at_seconds=1,
                                               source_start=1, source_end=2))
        validate("insert", [0, 2, 1], [440, 660, 880])
        manager.undo(pid)
        validate("undo", [0, 1], [440, 880])
        manager.redo(pid)
        assert max(c["timelineStart"]+c["duration"] for c in s.get_project(pid)["clips"]) == 3
        pid = s.create_project(ProjectCreate(name="Ripple trim A V", width=320, height=240, fps=25))["projectId"]
        aid = s.add_local_file(pid, source)["assetId"]
        result = s.add_clip(pid, ClipCreate(expectedRevision=s.get_project(pid)["revision"],
                           track="video", assetId=aid, sourceStart=0, sourceEnd=1))
        first = result["clips"][0]["clipId"]
        s.add_clip(pid, ClipCreate(expectedRevision=s.get_project(pid)["revision"],
                   track="video", assetId=aid, sourceStart=2, sourceEnd=3, timelineStart=1))
        s.ripple_trim(pid, first, ClipRippleTrim(expectedRevision=s.get_project(pid)["revision"],
                                              edge="end", atSeconds=.8))
        validate("trim", [0, 1], [440, 880], [.8, 1])
        target = os.environ.get("PVS_SYNC_LOCK_EVIDENCE", "")
        if target:
            directory = Path(target)
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "media_validation.json").write_text(json.dumps(evidence, indent=2), "utf-8")
    finally:
        shutdown_suite(s)
        assert app is not None
