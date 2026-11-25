"""Recorte e retiming de sequencias: arquivo real, preview e export."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from copilot.task_groups import get_history
from editor_core.edit_commands import EditCommandManager, SplitClipCommand
from desktop.controllers.timeline_controller import TimelineController
from editor_suite import ClipCreate, ClipPatch, PreviewCreate, ProjectCreate, RenderCreate, SequenceFlatten, SequenceNest


def run(args):
    return subprocess.run(args, capture_output=True, check=True, timeout=60).stdout


def wait_job(suite, job_id):
    for _ in range(3000):
        job = suite.get_job(job_id)
        if job["status"] in {"completed", "failed", "canceled"}:
            assert job["status"] == "completed", job
            return job
        QTest.qWait(20)
    raise AssertionError("Job nao terminou em 60 s")


def test_nested_crop_speed_reverse_split_flatten_preview_export(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    source = tmp_path / "fonte.mp4"
    colors = ["red", "green", "blue", "yellow"]
    tones = [440, 660, 880, 1100]
    inputs = []
    for color in colors:
        inputs += ["-f", "lavfi", "-i", f"color={color}:s=320x240:r=20:d=1"]
    for tone in tones:
        inputs += ["-f", "lavfi", "-i", f"sine=frequency={tone}:sample_rate=48000:duration=1"]
    run([ff, "-v", "error", "-y", *inputs, "-filter_complex",
         "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v];[4:a][5:a][6:a][7:a]concat=n=4:v=0:a=1[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(source)])
    suite = create_suite(tmp_path / "editor_suite")
    evidence = {"stages": {}, "scope": "single video track; crop, speed, reverse, split, flatten"}
    try:
        ramp = [{"t": 0, "speed": 1}, {"t": .5, "speed": 2}]
        for reverse, variable in ((False, False), (True, False), (False, True), (True, True)):
            pid = suite.create_project(ProjectCreate(name=f"Nested {reverse}", width=320, height=240, fps=20))["projectId"]
            aid = suite.add_local_file(pid, source)["assetId"]
            p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                track="video", assetId=aid, sourceStart=0, sourceEnd=4))
            p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[p["clips"][0]["clipId"]]))
            cid = p["clips"][0]["clipId"]
            p = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"],
                sourceStart=.5, sourceEnd=3.5, speed=2, reverse=reverse, speedRamp=ramp if variable else []))
            manager = EditCommandManager(suite, get_history(suite))

            def validate(stage, pid=pid, reverse=reverse, variable=variable):
                name = f"{'reverse' if reverse else 'forward'}_{'ramp_' if variable else ''}{stage}"
                directory = tmp_path / name
                p = suite.get_project(pid)
                job = suite.start_render(pid, RenderCreate(expectedRevision=p["revision"], encoder="cpu",
                    profile="quality", outputDir=str(directory)))
                wait_job(suite, job["jobId"])
                export = next(directory.glob("*.mp4"))
                job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
                    resolutionDivisor=1, segmentCache=True, sourceKey=hashlib.sha256(name.encode()).hexdigest()[:32]))
                meta = wait_job(suite, job["jobId"])["result"]["preview"]
                preview = suite._preview_dir(pid) / meta["filename"]
                expected_indices = [3]*5+[2]*10+[1]*10+[0]*5 if reverse else [0]*5+[1]*10+[2]*10+[3]*5
                if variable:
                    expected_indices = [3]*10+[2]*10+[1]*10+[0]*5 if reverse else [0]*10+[1]*10+[2]*10+[3]*5
                expected_rgb = np.array([[253, 0, 0], [0, 127, 0], [0, 0, 254], [253, 253, 0]])
                files = {}
                for kind, path in (("export", export), ("preview", preview)):
                    streams = json.loads(run([probe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
                    video = next(s for s in streams["streams"] if s["codec_type"] == "video")
                    audio = next((s for s in streams["streams"] if s["codec_type"] == "audio"), None)
                    assert (video["width"], video["height"]) == (320, 240)
                    assert abs(float(video["duration"])-(1.75 if variable else 1.5)) < .06
                    if not variable:
                        assert audio is not None
                        assert abs(float(video["duration"])-float(audio["duration"])) < .06
                    frames = np.frombuffer(run([ff, "-v", "error", "-i", str(path), "-an", "-pix_fmt", "rgb24",
                        "-f", "rawvideo", "pipe:1"]), dtype=np.uint8).reshape(-1, 240, 320, 3)
                    assert len(frames) == len(expected_indices)
                    distances = np.abs(frames[:, 120, 160].astype(float)[:, None, :]-expected_rgb[None, :, :]).mean(axis=2)
                    assert distances.argmin(axis=1).tolist() == expected_indices, (name, kind, distances.argmin(axis=1).tolist())
                    pcm = (np.frombuffer(run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
                        "-f", "f32le", "pipe:1"]), dtype="<f4") if audio else np.array([]))
                    if variable:
                        assert not pcm.size or np.max(np.abs(pcm)) < 1e-5, "Split reativou audio de rampa"
                    segments = [(.125, 0), (.5, 1), (1, 2), (1.375, 3)]
                    if reverse:
                        segments = [(1.5-t, i) for t, i in segments]
                    peaks = []
                    for t, i in ([] if variable else segments):
                        chunk = pcm[round((t-.08)*48000):round((t+.08)*48000)]
                        peak = np.abs(np.fft.rfft(chunk)).argmax()*48000/len(chunk)
                        assert abs(peak-tones[i]) <= 7, (name, kind, peak, tones[i])
                        peaks.append(float(peak))
                    files[kind] = {"path": str(path), "frames": len(frames), "fft_peaks": peaks,
                                   "streams": streams, "all_frames_expected": True}
                    target = os.environ.get("PVS_NESTED_EVIDENCE", "")
                    if target:
                        dst = Path(target)
                        dst.mkdir(parents=True, exist_ok=True)
                        saved = dst / f"{name}_{kind}.mp4"
                        shutil.copy2(path, saved)
                        files[kind]["savedPath"] = str(saved)
                evidence["stages"][name] = files

            validate("crop")
            manager.execute(pid, SplitClipCommand(clip_id=cid, at_seconds=.7 if variable else .75))
            validate("split")
            if variable:
                continue
            manager.undo(pid)
            validate("undo")
            manager.redo(pid)
            validate("redo")
            for clip in list(suite.get_project(pid)["clips"]):
                p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=suite.get_project(pid)["revision"], clipId=clip["clipId"]))
            assert len(p["sequences"]) == 1
            validate("flatten")
        target = os.environ.get("PVS_NESTED_EVIDENCE", "")
        if target:
            (Path(target)/"media_validation.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    finally:
        shutdown_suite(suite)
        assert app is not None


def test_normal_trim_gesture_ramp_reverse_and_freeze_real_media(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    source = tmp_path / "trim-colors.mp4"
    inputs = []
    for color in ("red", "green", "blue", "yellow"):
        inputs += ["-f", "lavfi", "-i", f"color={color}:s=320x240:r=20:d=1"]
    inputs += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4"]
    run([ff, "-v", "error", "-y", *inputs, "-filter_complex",
         "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v]", "-map", "[v]", "-map", "4:a",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(source)])
    suite = create_suite(tmp_path / "editor_suite")
    evidence = {"scope": "normal output-time trim via controller: direct/nested, reverse/ramp, freeze extension",
                "stages": {}}
    palette = np.array([[0, 0, 0], [253, 0, 0], [0, 127, 0], [0, 0, 254], [253, 253, 0]])

    def validate(pid, name, expected):
        directory = tmp_path / name
        p = suite.get_project(pid)
        job = suite.start_render(pid, RenderCreate(expectedRevision=p["revision"], encoder="cpu",
            profile="quality", outputDir=str(directory)))
        wait_job(suite, job["jobId"])
        output = next(directory.glob("*.mp4"))
        job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
            resolutionDivisor=1, segmentCache=True, sourceKey=hashlib.sha256(name.encode()).hexdigest()[:32]))
        meta = wait_job(suite, job["jobId"])["result"]["preview"]
        preview = suite._preview_dir(pid)/meta["filename"]
        checked = {}
        for kind, path in (("export", output), ("preview", preview)):
            info = json.loads(run([probe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
            video = next(s for s in info["streams"] if s["codec_type"] == "video")
            audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
            assert (video["width"], video["height"], video["r_frame_rate"]) == (320, 240, "20/1")
            assert float(video["duration"]) == len(expected)/20
            frames = np.frombuffer(run([ff, "-v", "error", "-i", str(path), "-an", "-pix_fmt", "rgb24",
                "-f", "rawvideo", "pipe:1"]), dtype=np.uint8).reshape(-1, 240, 320, 3)
            distances = np.abs(frames[:, 120, 160].astype(float)[:, None, :]-palette[None, :, :]).mean(axis=2)
            assert distances.argmin(axis=1).tolist() == expected, (name, kind, distances.argmin(axis=1).tolist())
            assert np.max(distances.min(axis=1)) < 5
            peak = 0.0
            if audio:
                pcm = np.frombuffer(run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
                    "-f", "f32le", "pipe:1"]), dtype="<f4")
                peak = float(np.max(np.abs(pcm)))
                assert peak < 1e-5, "Trim reativou audio silenciado por rampa/congelamento"
                assert abs(float(video["duration"])-float(audio["duration"])) < .06
            checked[kind] = {"frames": len(frames), "all_frames_expected": True, "audio_peak": peak,
                             "streams": info}
            target = os.environ.get("PVS_TRIM_EVIDENCE", "")
            if target:
                dst = Path(target)
                dst.mkdir(parents=True, exist_ok=True)
                saved = dst/f"{name}_{kind}.mp4"
                shutil.copy2(path, saved)
                checked[kind]["savedPath"] = str(saved)
        evidence["stages"][name] = checked

    try:
        for nested, reverse in ((False, False), (False, True), (True, False), (True, True)):
            pid = suite.create_project(ProjectCreate(name=f"Trim {nested} {reverse}", width=320, height=240, fps=20))["projectId"]
            aid = suite.add_local_file(pid, source)["assetId"]
            p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                track="video", assetId=aid, sourceStart=0, sourceEnd=4))
            if nested:
                p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[p["clips"][0]["clipId"]]))
            cid = p["clips"][0]["clipId"]
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"], reverse=reverse,
                speedRamp=[{"t": 0, "speed": 1}, {"t": 1, "speed": 2}]))
            ctl = TimelineController(suite)
            ctl.setProjectId(pid)
            prefix = f"{'nested' if nested else 'direct'}_{'reverse' if reverse else 'forward'}"
            assert ctl.dragBegin(cid)
            ctl.dragTo(1, "start")
            assert ctl.dragCommit()
            colors = [3]*10+[2]*10+[1]*10 if reverse else [2]*10+[3]*10+[4]*10
            head = [0]*20+colors
            validate(pid, prefix+"_head", head)
            assert ctl.dragBegin(cid)
            ctl.dragTo(2, "end")
            assert ctl.dragCommit()
            tail = head[:40]
            validate(pid, prefix+"_tail", tail)
            assert ctl.undoLast()["ok"]
            validate(pid, prefix+"_undo", head)
            assert ctl.redoLast()["ok"]
            validate(pid, prefix+"_redo", tail)
            ctl.deleteLater()
        pid = suite.create_project(ProjectCreate(name="Freeze extended", width=320, height=240, fps=20))["projectId"]
        aid = suite.add_local_file(pid, source)["assetId"]
        p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
            track="video", assetId=aid, sourceStart=1.25, sourceEnd=2))
        cid = p["clips"][0]["clipId"]
        suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"], freeze=True, speed=2))
        ctl = TimelineController(suite)
        ctl.setProjectId(pid)
        assert ctl.commitTrim(cid, "end", 5)
        validate(pid, "freeze_extended", [2]*100)
        ctl.deleteLater()
        target = os.environ.get("PVS_TRIM_EVIDENCE", "")
        if target:
            (Path(target)/"media_validation.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    finally:
        shutdown_suite(suite)
        assert app is not None
