"""Contratos de composicao hierarquica com midia e referencias reais."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtGui import QGuiApplication

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_suite import (ClipCreate, ClipPatch, ClipEdgeTrim, ClipSplit, FrameCreate, PreviewCreate, ProjectCreate,
                         RenderCreate, SequenceCreate, SequenceNest, SequenceOpen, SequenceFlatten, SelectionExport, SequenceExport,
                         ProjectPatch, SequenceSettings, SubmixPatch, TrackCreate, TrackPatch)
from tests.test_nested_render import wait_job


def run(args):
    return subprocess.run(args, check=True, capture_output=True, timeout=60).stdout


@pytest.fixture
def media_suite(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    source = tmp_path/"source.mp4"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=s=320x240:r=20:d=2", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(source)])
    suite = create_suite(tmp_path/"editor_suite")
    yield suite, source
    shutdown_suite(suite)
    assert app is not None


def seed(suite, source, name, *, nested=False, speed=1, start=0):
    p = suite.create_project(ProjectCreate(name=name, width=320, height=240, fps=20))
    pid = p["projectId"]
    aid = suite.add_local_file(pid, source)["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track="video",
        assetId=aid, sourceStart=0, sourceEnd=2, speed=speed, timelineStart=start))
    if nested:
        p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[p["clips"][0]["clipId"]]))
    return pid, p["clips"][0]["clipId"]


def worker_files(suite, pid, directory, name):
    p = suite.get_project(pid)
    job = suite.start_render(pid, RenderCreate(expectedRevision=p["revision"], encoder="cpu", outputDir=str(directory/name)))
    wait_job(suite, job["jobId"])
    exported = next((directory/name).glob("*.mp4"))
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"], resolutionDivisor=1,
        segmentCache=True, sourceKey=hashlib.sha256(name.encode()).hexdigest()[:32]))
    preview_meta = wait_job(suite, job["jobId"])["result"]["preview"]
    return {"export": exported, "preview": suite._preview_dir(pid)/preview_meta["filename"]}


def inspect(path, *, frames=True):
    info = json.loads(run([resolve_ffprobe(), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    run([resolve_ffmpeg(), "-v", "error", "-i", str(path), "-f", "null", "-"])
    decoded = None
    if frames:
        decoded = np.frombuffer(run([resolve_ffmpeg(), "-v", "error", "-i", str(path), "-an", "-pix_fmt", "rgb24",
            "-f", "rawvideo", "pipe:1"]), np.uint8).reshape(-1, video["height"], video["width"], 3)
    return video, decoded


def pcm(path):
    return np.frombuffer(run([resolve_ffmpeg(), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
        "-ar", "48000", "-f", "f32le", "pipe:1"]), "<f4")


def save_evidence(name, files, values):
    target = os.environ.get("PVS_GROUP_EVIDENCE")
    if not target:
        return
    directory = Path(target)
    directory.mkdir(parents=True, exist_ok=True)
    for kind, path in files.items():
        saved = directory/f"{name}_{kind}{path.suffix}"
        shutil.copy2(path, saved)
        values[kind+"_file"] = str(saved)
    (directory/f"{name}.json").write_text(json.dumps(values, indent=2), encoding="utf-8")


def test_flatten_inherited_effects_and_live_edits_against_independent_boundary(media_suite, tmp_path):
    from editor_core.edit_commands import EditCommandManager, FlattenSequenceCommand, SetCompositionGroupFieldsCommand
    from copilot.task_groups import get_history
    suite, source = media_suite
    pid, _ = seed(suite, source, "Inherited composition")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    parent_id = p["clips"][0]["clipId"]
    p = suite.patch_clip(pid, parent_id, ClipPatch(expectedRevision=p["revision"],
        effects=[{"type": "brightness", "value": .3}, {"type": "contrast", "value": 1.3}], volume=.6))
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, FlattenSequenceCommand(clip_id=parent_id))
    flat = suite._load_project(pid)
    assert len(flat["clips"]) == 2 and {c["assetId"] for c in flat["clips"]} == {aid}
    assert not any(c.get("sequenceId") for c in flat["clips"])
    gid = flat["compositionGroups"][0]["groupId"]
    assert "clips" not in flat["compositionGroups"][0]["sequence"]
    head_id = min(flat["clips"], key=lambda c: c["timelineStart"])["clipId"]
    values = {}
    for stage in ("flatten", "undo", "redo", "split", "member_edit", "group_edit", "group_undo", "group_redo", "trim", "delete"):
        if stage in ("undo", "group_undo"):
            manager.undo(pid)
        elif stage in ("redo", "group_redo"):
            manager.redo(pid)
        elif stage == "split":
            suite.split_clip(pid, head_id, ClipSplit(expectedRevision=suite.get_project(pid)["revision"], atSeconds=1))
        elif stage == "member_edit":
            suite.patch_clip(pid, head_id, ClipPatch(expectedRevision=suite.get_project(pid)["revision"],
                                                   effects=[{"type": "brightness", "value": .1}]))
        elif stage == "group_edit":
            manager.execute(pid, SetCompositionGroupFieldsCommand(group_id=gid,
                fields={"effects": [{"type": "brightness", "value": .15}, {"type": "contrast", "value": 1.3}]}))
        elif stage in ("trim", "delete"):
            tail = next(c for c in suite.get_project(pid)["clips"] if c["clipId"] != head_id and c["timelineStart"] == 1)
            if stage == "trim":
                suite.trim_clip_edge(pid, tail["clipId"], ClipEdgeTrim(expectedRevision=suite.get_project(pid)["revision"],
                                                                    edge="end", atSeconds=1.8))
            else:
                suite.delete_clip(pid, tail["clipId"], suite.get_project(pid)["revision"])
        edited = stage in ("member_edit", "group_edit", "group_undo", "group_redo", "trim", "delete")
        brightness = .15 if stage in ("group_edit", "group_redo", "trim", "delete") else .3
        boundary = tmp_path/(stage+"_boundary.mkv")
        if edited:
            left = "[0:v]split=2[h][t];[h]trim=duration=1,setpts=PTS-STARTPTS,eq=brightness=0.1[head];"
            if stage == "delete":
                left += "[t]nullsink;color=c=black:s=320x240:r=20:d=0.5[tail];[head][tail]concat=n=2:v=1:a=0[left];"
            else:
                left += "[t]trim=start=1:duration="+("0.8" if stage == "trim" else "1")+",setpts=PTS-STARTPTS[tail];"
                left += "[head][tail]concat=n=2:v=1:a=0"+(",tpad=stop_mode=clone:stop_duration=0.2" if stage == "trim" else "")+"[left];"
        else:
            left = "[0:v]trim=duration=2,setpts=PTS-STARTPTS[left];"
        audio_duration = "1" if stage == "delete" else "1.8" if stage == "trim" else "2"
        graph = left+"[left]settb=1/20[l];[1:v]trim=duration=2,setpts=PTS-STARTPTS,settb=1/20[r];" \
            "[l][r]xfade=transition=fade:duration=0.5:offset=1.5[v];" \
            "[0:a]atrim=duration="+audio_duration+",asetpts=PTS-STARTPTS,apad,atrim=duration=2[a0];" \
            "[1:a]atrim=duration=2,asetpts=PTS-STARTPTS[a1];[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[a]"
        if stage == "delete":
            # Um vazio desativa a transicao; B entra com corte seco em 1.5 s.
            graph = graph.replace("[l][r]xfade=transition=fade:duration=0.5:offset=1.5[v]",
                                  "[l][r]concat=n=2:v=1:a=0[v]")
            graph = graph.replace("apad,atrim=duration=2[a0]", "apad,atrim=duration=1.5[a0]")
            graph = graph.replace("[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[a]", "[a0][a1]concat=n=2:v=0:a=1[a]")
        run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source),
             "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "ffv1", "-pix_fmt", "yuv420p",
             "-c:a", "pcm_f32le", "-t", "3.5", str(boundary)])
        bid, bc = seed(suite, boundary, "Independent "+stage)
        suite.patch_clip(bid, bc, ClipPatch(expectedRevision=suite.get_project(bid)["revision"], sourceEnd=3.5,
            effects=[{"type": "brightness", "value": brightness}, {"type": "contrast", "value": 1.3}], volume=.6))
        expected = worker_files(suite, bid, tmp_path, "inherited_reference_"+stage)
        actual = worker_files(suite, pid, tmp_path, "inherited_"+stage)
        observed = {}
        for kind, path in actual.items():
            video, frames = inspect(path)
            _, reference = inspect(expected[kind])
            assert len(frames) == len(reference) == 70 and float(video["duration"]) == 3.5
            difference = float(np.abs(frames.astype(float)-reference.astype(float)).mean())
            assert difference < 2, (stage, kind, difference)
            a, b = pcm(path), pcm(expected[kind])
            assert len(a) == len(b)
            error = float(np.sqrt(np.mean((a-b)**2)))
            assert error < .001, (stage, kind, error)
            observed[kind] = {"frames": 70, "mean_difference": difference, "pcm_rms_error": error}
        values[stage] = observed
        save_evidence("inherited_"+stage, actual, observed)
    save_evidence("inherited_summary", {}, values)


def test_inherited_parent_automation_keeps_origin_after_first_delete_and_group_move(media_suite, tmp_path):
    from editor_core.edit_commands import EditCommandManager, DeleteClipCommand, SetCompositionGroupFieldsCommand, RippleDeleteCommand
    from copilot.task_groups import get_history
    suite, source = media_suite
    pid, _ = seed(suite, source, "Parent automation origin")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    automation = {"volume": [{"t": 0, "v": .1}, {"t": 3.5, "v": 1}]}
    p = suite.patch_clip(pid, p["clips"][0]["clipId"], ClipPatch(expectedRevision=p["revision"], keyframes=automation))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    gid = p["compositionGroups"][0]["groupId"]
    first = min(p["clips"], key=lambda c: c["timelineStart"])["clipId"]
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, DeleteClipCommand(clip_id=first))
    boundary = tmp_path/"origin_boundary.mkv"
    graph = "color=c=black:s=320x240:r=20:d=1.5[l];[0:v]trim=duration=2,setpts=PTS-STARTPTS[r];" \
        "[l][r]concat=n=2:v=1:a=0[v];anullsrc=r=48000:cl=mono,atrim=duration=1.5[al];" \
        "[0:a]atrim=duration=2,asetpts=PTS-STARTPTS[ar];[al][ar]concat=n=2:v=0:a=1[a]"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-filter_complex", graph,
        "-map", "[v]", "-map", "[a]", "-c:v", "ffv1", "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le",
        "-t", "3.5", str(boundary)])
    bid, bc = seed(suite, boundary, "Independent origin")
    suite.patch_clip(bid, bc, ClipPatch(expectedRevision=suite.get_project(bid)["revision"], sourceEnd=3.5, keyframes=automation))
    for stage in ("delete_first", "move", "move_undo", "move_redo", "ripple", "ripple_before_zero", "move_after_crop"):
        if stage == "move":
            manager.execute(pid, SetCompositionGroupFieldsCommand(group_id=gid, fields={"timelineStart": 2}))
        elif stage == "move_undo":
            manager.undo(pid)
        elif stage == "move_redo":
            manager.redo(pid)
        elif stage in ("ripple", "ripple_before_zero"):
            if stage == "ripple_before_zero":
                manager.execute(pid, SetCompositionGroupFieldsCommand(group_id=gid, fields={"timelineStart": 0}))
            current = suite.get_project(pid)
            suite.add_clip(pid, ClipCreate(expectedRevision=current["revision"], track="video", assetId=aid,
                sourceStart=0, sourceEnd=1, timelineStart=0))
            prefix = next(c for c in suite.get_project(pid)["clips"] if not c.get("compositionGroupIds"))
            manager.execute(pid, RippleDeleteCommand(clip_id=prefix["clipId"]))
        elif stage == "move_after_crop":
            manager.execute(pid, SetCompositionGroupFieldsCommand(group_id=gid, fields={"timelineStart": 2}))
        start = 2 if stage in ("move", "move_redo", "move_after_crop") else 1 if stage == "ripple" else 0
        offset = 1 if stage in ("ripple_before_zero", "move_after_crop") else 0
        expected_automation = {"volume": [{"t": 0, "v": .1+.9*offset/3.5}, {"t": 3.5-offset, "v": 1}]}
        suite.patch_clip(bid, bc, ClipPatch(expectedRevision=suite.get_project(bid)["revision"], timelineStart=start,
            sourceStart=offset, sourceEnd=3.5, keyframes=expected_automation))
        expected = worker_files(suite, bid, tmp_path, "origin_reference_"+stage)
        actual = worker_files(suite, pid, tmp_path, "origin_"+stage)
        values = {"origin": start, "source_offset": offset, "duration": 3.5-offset+start}
        for kind, path in actual.items():
            video, frames = inspect(path)
            _, reference = inspect(expected[kind])
            assert len(frames) == len(reference) == round((3.5-offset+start)*20)
            assert float(video["duration"]) == suite.get_project(pid)["duration"] == 3.5-offset+start
            difference = float(np.abs(frames.astype(float)-reference.astype(float)).mean())
            a, b = pcm(path), pcm(expected[kind])
            assert len(a) == len(b)
            error = float(np.sqrt(np.mean((a-b)**2)))
            assert difference < 2 and error < .001, (stage, kind, difference, error)
            values[kind] = {"frames": len(frames), "rgb_mean_error": difference, "pcm_rms_error": error}
        save_evidence("origin_"+stage, actual, values)


def test_flatten_short_incoming_hard_cut_matches_transport_and_independent_media(media_suite, tmp_path):
    suite, source = media_suite
    pid, _ = seed(suite, source, "Short incoming cut")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    incoming = max(p["clips"], key=lambda c: c["timelineStart"])
    p = suite.patch_clip(pid, incoming["clipId"], ClipPatch(expectedRevision=p["revision"],
        sourceEnd=.1, clearTransition=True))
    assert p["duration"] == 1.6
    boundary = tmp_path/"short_cut_boundary.mkv"
    graph = "[0:v]trim=duration=1.5,setpts=PTS-STARTPTS[l];[1:v]trim=duration=0.1,setpts=PTS-STARTPTS[r];" \
        "[l][r]concat=n=2:v=1:a=0[v];[0:a]atrim=duration=1.5,asetpts=PTS-STARTPTS[al];" \
        "[1:a]atrim=duration=0.1,asetpts=PTS-STARTPTS[ar];[al][ar]concat=n=2:v=0:a=1[a]"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source),
        "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "ffv1", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_f32le", "-t", "1.6", str(boundary)])
    reference_project = suite.create_project(ProjectCreate(name="Independent short cut", width=320, height=240, fps=20))
    bid = reference_project["projectId"]
    reference_asset = suite.add_local_file(bid, boundary)["assetId"]
    suite.add_clip(bid, ClipCreate(expectedRevision=suite.get_project(bid)["revision"], track="video",
        assetId=reference_asset, sourceStart=0, sourceEnd=1.6))
    expected = worker_files(suite, bid, tmp_path, "short_cut_reference")
    actual = worker_files(suite, pid, tmp_path, "short_cut")
    values = {"transport_duration": p["duration"]}
    for kind, path in actual.items():
        video, frames = inspect(path)
        _, reference = inspect(expected[kind])
        assert len(frames) == len(reference) == 32 and float(video["duration"]) == p["duration"]
        difference = float(np.abs(frames.astype(float)-reference.astype(float)).mean())
        a, b = pcm(path), pcm(expected[kind])
        assert difference < 2 and len(a) == len(b)
        error = float(np.sqrt(np.mean((a-b)**2)))
        assert error < .001
        values[kind] = {"frames": len(frames), "mean_difference": difference, "pcm_rms_error": error}
    save_evidence("short_cut", actual, values)


def test_inherited_caption_stays_before_parent_fx_in_segment_cache(media_suite, tmp_path):
    suite, source = media_suite
    projects = []
    for name in ("Nested caption reference", "Flattened caption"):
        p = suite.create_project(ProjectCreate(name=name, width=320, height=240, fps=24))
        pid = p["projectId"]
        aid = suite.add_local_file(pid, source)["assetId"]
        p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track="video",
                                          assetId=aid, sourceStart=0, sourceEnd=2, speed=.2))
        p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="caption", text="ANTES",
                                          timelineStart=1, duration=1))
        p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
        suite.patch_clip(pid, p["clips"][0]["clipId"], ClipPatch(expectedRevision=p["revision"],
            effects=[{"type": "brightness", "value": .25}, {"type": "blur", "value": 3}]))
        projects.append((pid, p["activeSequenceId"], p["clips"][0]["sequenceId"], p["clips"][0]["clipId"]))
    pid, _, _, cid = projects[1]
    suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=suite.get_project(pid)["revision"], clipId=cid))
    for stage in ("flatten", "caption_edit"):
        if stage == "caption_edit":
            ref, root, child, _ = projects[0]
            suite.open_sequence(ref, SequenceOpen(expectedRevision=suite.get_project(ref)["revision"], sequenceId=child))
            for project_id in (ref, pid):
                p = suite.get_project(project_id)
                caption = next(c for c in p["clips"] if c["track"] == "caption")
                suite.patch_clip(project_id, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="DEPOIS"))
            suite.open_sequence(ref, SequenceOpen(expectedRevision=suite.get_project(ref)["revision"], sequenceId=root))
        expected = worker_files(suite, projects[0][0], tmp_path, "nested_caption_"+stage)
        actual = worker_files(suite, pid, tmp_path, "flatten_caption_"+stage)
        values = {}
        for kind, path in actual.items():
            _, frames = inspect(path)
            _, reference = inspect(expected[kind])
            assert len(frames) == len(reference) == 240
            difference = float(np.abs(frames.astype(float)-reference.astype(float)).mean())
            assert difference < 2, (stage, kind, difference)
            a, b = pcm(path), pcm(expected[kind])
            assert len(a) == len(b) and np.sqrt(np.mean((a-b)**2)) < .001
            values[kind+"_difference"] = difference
        metadata = json.loads(actual["preview"].with_suffix(".json").read_text(encoding="utf-8"))
        assert metadata["segmentCache"]["textFromCache"] == 0
        assert metadata["segmentCache"]["total"] == 3
        save_evidence("inherited_caption_"+stage, actual, values)


@pytest.mark.parametrize("alignment,child_duration", [("end", 3.5), ("center", 3.75), ("start", 4)])
def test_flatten_composed_transition_preserves_all_frames_audio_followers_and_history(media_suite, tmp_path, alignment, child_duration):
    from editor_core.edit_commands import EditCommandManager, FlattenSequenceCommand
    from copilot.task_groups import get_history
    suite, source = media_suite
    pid, _ = seed(suite, source, "Editable "+alignment)
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2,
        transitionIn={"type": "fade", "duration": .5, "alignment": alignment}))
    ids = [c["clipId"] for c in p["clips"]]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=1, timelineStart=4))
    suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="caption", text="FOLLOWER",
        timelineStart=4, duration=.7))
    expected = worker_files(suite, pid, tmp_path, "original_"+alignment)
    saved = tmp_path/("saved_"+alignment+".mp4")
    shutil.copy2(expected["preview"], saved)
    expected["preview"] = saved
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=suite.get_project(pid)["revision"], clipIds=ids))
    group = next(c for c in p["clips"] if c.get("sequenceId"))
    assert group["duration"] == child_duration
    manager = EditCommandManager(suite, get_history(suite))
    for stage in ("group", "flatten", "undo", "redo"):
        if stage == "flatten":
            manager.execute(pid, FlattenSequenceCommand(clip_id=group["clipId"]))
            flat = suite.get_project(pid)
            assert not any(c.get("sequenceId") for c in flat["clips"])
            assert all(c.get("assetId") == aid for c in flat["clips"] if c.get("track") == "video")
        elif stage == "undo":
            manager.undo(pid)
        elif stage == "redo":
            manager.redo(pid)
        actual = worker_files(suite, pid, tmp_path, alignment+"_"+stage)
        values = {"alignment": alignment, "duration": child_duration+1, "states": stage}
        for kind, path in actual.items():
            video, frames = inspect(path)
            _, reference = inspect(expected[kind])
            assert len(frames) == len(reference) == round((child_duration+1)*20)
            assert float(video["duration"]) == child_duration+1
            diff = float(np.abs(frames.astype(float)-reference.astype(float)).mean())
            assert diff < 2, (alignment, stage, kind, diff)
            a, b = pcm(path), pcm(expected[kind])
            assert len(a) == len(b)
            audio_error = float(np.sqrt(np.mean((a-b)**2)))
            assert audio_error < .001, (alignment, stage, kind, audio_error)
            values[kind] = {"frames": len(frames), "mean_difference": diff, "audio_rms_error": audio_error}
        save_evidence("editable_"+alignment+"_"+stage, actual, values)


@pytest.mark.parametrize("side,at", [(0, 1.0), (0, 1.8), (1, 1.75), (1, 2.5)])
def test_split_flattened_transition_preserves_editable_fragments_and_media(media_suite, tmp_path, side, at):
    from editor_core.edit_commands import EditCommandManager, SplitClipCommand
    from copilot.task_groups import get_history
    suite, source = media_suite
    pid, _ = seed(suite, source, "Split composed")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    group = p["clips"][0]
    reference = worker_files(suite, pid, tmp_path, "group")
    saved = tmp_path/"reference.mp4"
    shutil.copy2(reference["preview"], saved)
    reference["preview"] = saved
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=suite.get_project(pid)["revision"], clipId=group["clipId"]))
    clip = sorted(p["clips"], key=lambda c: c["timelineStart"])[side]
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, SplitClipCommand(clip_id=clip["clipId"], at_seconds=at))
    p = suite.get_project(pid)
    assert len(p["clips"]) == 3
    assert all(c.get("assetId") == aid and not c.get("sequenceId") for c in p["clips"])
    assert suite._load_project(pid)["clips"] == p["clips"]
    for state in ("split", "undo", "redo"):
        if state == "undo":
            manager.undo(pid)
            assert len(suite.get_project(pid)["clips"]) == 2
        elif state == "redo":
            manager.redo(pid)
            assert len(suite.get_project(pid)["clips"]) == 3
        actual = worker_files(suite, pid, tmp_path, state)
        values = {"split_side": side, "at": at, "state": state}
        for kind, path in actual.items():
            video, frames = inspect(path)
            _, expected = inspect(reference[kind])
            values[kind+"_frames"] = len(frames)
            values[kind+"_duration"] = video["duration"]
            assert len(frames) == len(expected) == 70
            assert float(video["duration"]) == 3.5
            diff = float(np.abs(frames.astype(float)-expected.astype(float)).mean())
            assert diff < 2
            a, b = pcm(path), pcm(reference[kind])
            assert len(a) == len(b)
            error = float(np.sqrt(np.mean((a-b)**2)))
            assert error < .001
            values[kind+"_mean_difference"] = diff
            values[kind+"_audio_rms_error"] = error
        save_evidence(f"split_{side}_{at}_{state}", actual, values)


@pytest.mark.parametrize("alignment,duration,fragmented,silent_side", [
    ("end", None, False, None), ("end", None, True, None), ("end", .25, False, None), ("end", .75, True, None),
    ("center", None, True, None), ("start", None, True, None), ("end", None, True, 0), ("end", None, True, 1)])
def test_edit_composed_transition_matches_independent_boundary_and_history(media_suite, tmp_path, alignment, duration, fragmented, silent_side):
    from editor_core.edit_commands import EditCommandManager, SetClipFieldsCommand
    from copilot.task_groups import get_history
    suite, source = media_suite
    offset = {"end": 1.5, "center": 1.75, "start": 2}[alignment]
    total = offset+3
    fade = duration or 0
    left_end = offset+fade
    boundary = tmp_path/"independent_edit.mkv"
    left_video = f"[0:v]trim=duration={left_end},setpts=PTS-STARTPTS,settb=1/20"
    if left_end > 2:
        left_video += f",tpad=stop_mode=clone:stop_duration={left_end-2}"
    graph = left_video+"[v0];[1:v]setpts=PTS-STARTPTS,settb=1/20[v1];"
    graph += (f"[v0][v1]xfade=transition=fade:duration={fade}:offset={offset}[pair];" if fade
              else "[v0][v1]concat=n=2:v=1:a=0[pair];")
    graph += "[2:v]trim=duration=1,setpts=PTS-STARTPTS,settb=1/20[tail];[pair][tail]concat=n=2:v=1:a=0[v];"
    silence_left = ",volume=0" if silent_side == 0 else ""
    silence_right = ",volume=0" if silent_side == 1 else ""
    graph += f"[0:a]atrim=duration=2,asetpts=PTS-STARTPTS{silence_left},apad,atrim=duration={left_end}[a0];[1:a]atrim=duration=2,asetpts=PTS-STARTPTS{silence_right}[a1];"
    graph += (f"[a0][a1]acrossfade=d={fade}:c1=tri:c2=tri[apair];" if fade
              else "[a0][a1]concat=n=2:v=0:a=1[apair];")
    graph += "[2:a]atrim=duration=1,asetpts=PTS-STARTPTS[atail];[apair][atail]concat=n=2:v=0:a=1[a]"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source), "-i", str(source),
         "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "ffv1", "-pix_fmt", "yuv420p",
         "-c:a", "pcm_f32le", "-t", str(total), str(boundary)])
    baseline = suite.create_project(ProjectCreate(name="Independent edit", width=320, height=240, fps=20))
    bid = baseline["projectId"]
    baid = suite.add_local_file(bid, boundary)["assetId"]
    suite.add_clip(bid, ClipCreate(expectedRevision=suite.get_project(bid)["revision"], track="video",
        assetId=baid, sourceStart=0, sourceEnd=total))
    expected = worker_files(suite, bid, tmp_path, "independent")
    pid, _ = seed(suite, source, "Editable transition")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2,
        transitionIn={"type": "fade", "duration": .5, "alignment": alignment}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    incoming = next(c for c in p["clips"] if c.get("transitionIn"))
    if silent_side is not None:
        target = min(p["clips"], key=lambda c: c["timelineStart"]) if silent_side == 0 else incoming
        mute_patch = {"muted": True} if silent_side == 0 else {"audioLinked": False}
        p = suite.patch_clip(pid, target["clipId"], ClipPatch(expectedRevision=p["revision"], **mute_patch))
    if fragmented:
        left = min(p["clips"], key=lambda c: c["timelineStart"])
        p = suite.split_clip(pid, left["clipId"], ClipSplit(expectedRevision=p["revision"], atSeconds=1.8))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=1, timelineStart=offset+2))
    follower_id = max(p["clips"], key=lambda c: c["timelineStart"])["clipId"]
    original = worker_files(suite, pid, tmp_path, "original")
    saved = tmp_path/"original_saved.mp4"
    shutil.copy2(original["preview"], saved)
    original["preview"] = saved
    manager = EditCommandManager(suite, get_history(suite))
    patch = {"clearTransition": True} if duration is None else {"transitionIn": {"type": "fade", "duration": duration, "alignment": alignment}}
    manager.execute(pid, SetClipFieldsCommand(clip_id=incoming["clipId"], fields=patch))
    for stage in ("edit", "undo", "redo"):
        if stage == "undo":
            manager.undo(pid)
        elif stage == "redo":
            manager.redo(pid)
        current = suite.get_project(pid)
        assert next(c for c in current["clips"] if c["clipId"] == follower_id)["timelineStart"] == offset+2
        assert all(c.get("assetId") == aid for c in current["clips"])
        files = worker_files(suite, pid, tmp_path, stage)
        values = {"alignment": alignment, "transition": duration, "fragmented": fragmented, "silent_side": silent_side, "stage": stage}
        reference = original if stage == "undo" else expected
        for kind, path in files.items():
            video, frames = inspect(path)
            _, ref = inspect(reference[kind])
            assert len(frames) == len(ref) == round(total*20)
            assert float(video["duration"]) == total
            diff = float(np.abs(frames.astype(float)-ref.astype(float)).mean())
            assert diff < 2, (alignment, duration, fragmented, stage, kind, diff)
            a, b = pcm(path), pcm(reference[kind])
            assert len(a) == len(b)
            error = float(np.sqrt(np.mean((a-b)**2)))
            assert error < .001, (stage, kind, error)
            values[kind+"_difference"] = diff
            values[kind+"_audio_error"] = error
        save_evidence(f"edit_{alignment}_{duration}_{fragmented}_{silent_side}_{stage}", files, values)


def test_internal_split_span_does_not_consume_eight_user_sequence_levels(media_suite, tmp_path):
    suite, source = media_suite
    pid, _ = seed(suite, source, "Eight editable levels")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    left = min(p["clips"], key=lambda c: c["timelineStart"])
    suite.split_clip(pid, left["clipId"], ClipSplit(expectedRevision=p["revision"], atSeconds=1.8))
    expected = worker_files(suite, pid, tmp_path, "span_reference")
    saved = tmp_path/"eight_reference.mp4"
    shutil.copy2(expected["preview"], saved)
    expected["preview"] = saved
    for level in range(8):
        p = suite.get_project(pid)
        previous = p["activeSequenceId"]
        p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p["revision"], name=f"Outer {level}"))
        sid = next(s["sequenceId"] for s in p["sequences"] if s["name"] == f"Outer {level}")
        p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=sid))
        suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", sequenceId=previous,
            sourceStart=0, sourceEnd=3.5))
    actual = worker_files(suite, pid, tmp_path, "eight_levels")
    values = {"user_levels": 8, "duration": 3.5, "frames": 70}
    for kind, path in actual.items():
        video, frames = inspect(path)
        _, ref = inspect(expected[kind])
        assert len(frames) == len(ref) == 70 and float(video["duration"]) == 3.5
        diff = float(np.abs(frames.astype(float)-ref.astype(float)).mean())
        assert diff < 2
        a, b = pcm(path), pcm(expected[kind])
        assert len(a) == len(b)
        error = float(np.sqrt(np.mean((a-b)**2)))
        assert error < .001
        values[kind+"_difference"] = diff
        values[kind+"_audio_error"] = error
    save_evidence("eight_levels_split", actual, values)


def test_split_composed_span_preserves_effects_mix_and_real_segment_cache(media_suite, tmp_path):
    suite, source = media_suite
    pid, _ = seed(suite, source, "Span cache and mix")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    left = min(p["clips"], key=lambda c: c["timelineStart"])
    p = suite.patch_clip(pid, left["clipId"], ClipPatch(expectedRevision=p["revision"],
        effects=[{"type": "brightness", "value": .12}], volume=.6))
    p = suite.patch_track(pid, left["trackId"], TrackPatch(expectedRevision=p["revision"], volume=.7,
        effects=[{"type": "contrast", "value": 1.1}]))
    p = suite.patch_submix(pid, "master", SubmixPatch(expectedRevision=p["revision"], volume=.5))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=5, freeze=True, timelineStart=3.5))
    suite.patch_project(pid, ProjectPatch(expectedRevision=p["revision"], fps=24))
    expected = worker_files(suite, pid, tmp_path, "cache_reference")
    saved = tmp_path/"cache_reference_saved.mp4"
    shutil.copy2(expected["preview"], saved)
    expected["preview"] = saved
    suite.split_clip(pid, left["clipId"], ClipSplit(expectedRevision=suite.get_project(pid)["revision"], atSeconds=1.75))
    actual = worker_files(suite, pid, tmp_path, "cache_split")
    values = {"duration": 8.5, "fps": 24, "frames": 204, "clip_gain": .6, "track_gain": .7, "master_gain": .5}
    for kind, path in actual.items():
        video, frames = inspect(path)
        _, reference = inspect(expected[kind])
        assert len(frames) == len(reference) == 204
        assert float(video["duration"]) == 8.5
        diff = float(np.abs(frames.astype(float)-reference.astype(float)).mean())
        assert diff < 2
        a, b = pcm(path), pcm(expected[kind])
        assert len(a) == len(b)
        error = float(np.sqrt(np.mean((a-b)**2)))
        assert error < .001
        values[kind+"_mean_difference"] = diff
        values[kind+"_audio_rms_error"] = error
    original_hash = hashlib.sha256(actual["preview"].read_bytes()).hexdigest()
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
        resolutionDivisor=1, segmentCache=True, sourceKey=hashlib.sha256(b"span-cache-reuse").hexdigest()[:32]))
    metadata = wait_job(suite, job["jobId"])["result"]["preview"]
    assert metadata["segmentCache"]["wholeReused"]
    assert hashlib.sha256((suite._preview_dir(pid)/metadata["filename"]).read_bytes()).hexdigest() == original_hash
    values["whole_reused"] = True
    save_evidence("span_mix_cache", {"export": actual["export"], "preview": suite._preview_dir(pid)/metadata["filename"]}, values)


@pytest.mark.parametrize("reverse,variable", [(False, False), (True, False), (True, True)])
def test_transition_child_source_clock_crop_split_trim_against_independent_ffmpeg(media_suite, tmp_path, reverse, variable):
    suite, source = media_suite
    boundary = tmp_path/"independent_fade.mkv"
    # Referencia nao chama o compilador hierarquico nem seu calculo de tempo.
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source),
        "-filter_complex", "[0:v]settb=1/20[v0];[1:v]settb=1/20[v1];"
        "[v0][v1]xfade=transition=fade:duration=0.5:offset=1.5[v];"
        "[0:a]atrim=duration=2,asetpts=PTS-STARTPTS[a0];"
        "[1:a]atrim=duration=2,asetpts=PTS-STARTPTS[a1];"
        "[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "ffv1", "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le",
        "-t", "3.5", str(boundary)])
    assert len(inspect(boundary)[1]) == 70
    pid, _ = seed(suite, source, "Child fade")
    p = suite.get_project(pid)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video",
        assetId=p["clips"][0]["assetId"], sourceStart=0, sourceEnd=2, timelineStart=2,
        transitionIn={"type": "fade", "duration": .5}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    cid = p["clips"][0]["clipId"]
    assert p["clips"][0]["sourceEnd"] == 3.5
    reference = suite.create_project(ProjectCreate(name="Independent fade", width=320, height=240, fps=20))["projectId"]
    aid = suite.add_local_file(reference, boundary)["assetId"]
    q = suite.add_clip(reference, ClipCreate(expectedRevision=suite.get_project(reference)["revision"],
        track="video", assetId=aid, sourceStart=0, sourceEnd=3.5))
    ref_cid = q["clips"][0]["clipId"]
    if not reverse and not variable:
        actual = worker_files(suite, pid, tmp_path, "transition_full")
        expected = worker_files(suite, reference, tmp_path, "reference_transition_full")
        values = {}
        for kind, path in actual.items():
            video, frames = inspect(path)
            _, baseline = inspect(expected[kind])
            assert float(video["duration"]) == 3.5 and len(frames) == len(baseline) == 70
            diff = float(np.abs(frames.astype(float)-baseline.astype(float)).mean())
            assert diff < 2
            assert abs(float(inspect(path)[0]["duration"])-len(pcm(path))/48000) < .05
            values[kind+"_difference"] = diff
        save_evidence("transition_full", actual, values)
    ramp = [{"t": 0, "speed": 1}, {"t": .5, "speed": 2}] if variable else []
    for project_id, clip_id in ((pid, cid), (reference, ref_cid)):
        suite.patch_clip(project_id, clip_id, ClipPatch(expectedRevision=suite.get_project(project_id)["revision"],
            sourceStart=.5, sourceEnd=3, speed=2, speedRamp=ramp, reverse=reverse))
    values = {"child_source_duration": 3.5, "reverse": reverse, "ramp": variable, "stages": {}}
    label = f"transition_{reverse}_{variable}"
    for stage in ("crop", "split", "trim"):
        if stage == "split":
            for project_id, clip_id in ((pid, cid), (reference, ref_cid)):
                suite.split_clip(project_id, clip_id, ClipSplit(expectedRevision=suite.get_project(project_id)["revision"], atSeconds=.6))
        elif stage == "trim":
            for project_id, clip_id in ((pid, cid), (reference, ref_cid)):
                suite.trim_clip_edge(project_id, clip_id, ClipEdgeTrim(expectedRevision=suite.get_project(project_id)["revision"],
                    edge="start", atSeconds=.2))
        actual = worker_files(suite, pid, tmp_path, label+"_"+stage)
        expected = worker_files(suite, reference, tmp_path, "reference_"+label+"_"+stage)
        state = {}
        for kind, path in actual.items():
            video, frames = inspect(path)
            ref_video, baseline = inspect(expected[kind])
            assert len(frames) == len(baseline) == (30 if variable else 25)
            assert video["duration"] == ref_video["duration"]
            difference = float(np.abs(frames.astype(float)-baseline.astype(float)).mean())
            assert difference < 2, (stage, kind, difference)
            a, b = pcm(path), pcm(expected[kind])
            if variable:
                assert np.abs(a).max() < 1e-5 and np.abs(b).max() < 1e-5
            else:
                # A fronteira lossless conserva as amostras antes do encoder final.
                assert len(a) == len(b)
                assert np.sqrt(np.mean((a-b)**2)) < .001
            state[kind] = {"frames": len(frames), "duration": float(video["duration"]), "mean_difference": difference}
        values["stages"][stage] = state
        save_evidence(label+"_"+stage, actual, copy.deepcopy(values))


def test_nesting_transition_preserves_following_video_and_caption_in_real_workers(media_suite, tmp_path):
    from editor_core.edit_commands import EditCommandManager, NestClipsCommand
    from copilot.task_groups import get_history
    suite, source = media_suite
    pid, _ = seed(suite, source, "Fade then follower")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    for start in (2, 4):
        p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
            sourceStart=0, sourceEnd=2, timelineStart=start,
            transitionIn={"type": "fade", "duration": .5} if start == 2 else None))
    selected = [c["clipId"] for c in p["clips"][:2]]
    suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="caption", text="AFTER FADE",
        timelineStart=4, duration=1))
    expected = worker_files(suite, pid, tmp_path, "reference_follower")
    # Renders seguintes podem limpar previas antigas legitimamente. A
    # referencia independente precisa sobreviver ao undo/redo do projeto.
    baseline_preview = tmp_path/"reference_follower_saved.mp4"
    shutil.copy2(expected["preview"], baseline_preview)
    expected["preview"] = baseline_preview
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, NestClipsCommand(clip_ids=selected))
    for stage in ("nested", "undo", "redo"):
        if stage == "undo":
            manager.undo(pid)
        elif stage == "redo":
            manager.redo(pid)
        actual = worker_files(suite, pid, tmp_path, "follower_"+stage)
        values = {"duration": 5.5, "frames": 110}
        for kind, path in actual.items():
            video, frames = inspect(path)
            _, baseline = inspect(expected[kind])
            assert float(video["duration"]) == 5.5 and len(frames) == len(baseline) == 110
            difference = float(np.abs(frames.astype(float)-baseline.astype(float)).mean())
            assert difference < 2, (kind, stage, difference)
            a, b = pcm(path), pcm(expected[kind])
            assert len(a) == len(b)
            assert np.sqrt(np.mean((a-b)**2)) < .001
            values[kind+"_mean_difference"] = difference
        save_evidence("follower_"+stage, actual, values)


def test_parent_effect_freeze_compound_speed_in_real_workers(media_suite, tmp_path):
    suite, source = media_suite
    direct, direct_cid = seed(suite, source, "Reference")
    group, group_cid = seed(suite, source, "Group", nested=True)
    for state, patch in (("brightness", {"effects": [{"type": "brightness", "value": .4}]}),
                         ("freeze", {"freeze": True, "speed": 2})):
        for pid, cid in ((direct, direct_cid), (group, group_cid)):
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)["revision"], **patch))
        reference = worker_files(suite, direct, tmp_path, "reference_"+state)
        files = worker_files(suite, group, tmp_path, "group_"+state)
        values = {}
        for kind, path in files.items():
            video, decoded = inspect(path)
            _, expected = inspect(reference[kind])
            assert float(video["duration"]) == 2 and len(decoded) == 40
            diff = float(np.abs(decoded.astype(float)-expected.astype(float)).mean())
            assert diff < 1, (state, kind, diff)
            values[kind+"_mean_difference"] = diff
        save_evidence(state, files, values)
    slow, cid = seed(suite, source, "Compound .04", nested=True, speed=.2)
    suite.patch_clip(slow, cid, ClipPatch(expectedRevision=suite.get_project(slow)["revision"], speed=.2))
    files = worker_files(suite, slow, tmp_path, "compound_slow")
    for path in files.values():
        video, _ = inspect(path, frames=False)
        assert float(video["duration"]) == 50 and int(video["nb_frames"]) == 1000
    save_evidence("compound_slow", files, {"duration": 50, "frames": 1000, "decode": True})
    fast, cid = seed(suite, source, "Compound 20", nested=True, speed=4)
    suite.patch_clip(fast, cid, ClipPatch(expectedRevision=suite.get_project(fast)["revision"], speed=5))
    files = worker_files(suite, fast, tmp_path, "compound_fast")
    for path in files.values():
        video, _ = inspect(path)
        assert float(video["duration"]) == .1 and int(video["nb_frames"]) == 2
    save_evidence("compound_fast", files, {"duration": .1, "frames": 2, "decode": True})


def test_gaps_between_clips_keep_audio_and_following_transition(media_suite, tmp_path):
    suite, source = media_suite
    pid, _ = seed(suite, source, "Gaps and fades")
    p = suite.get_project(pid)
    aid = p["clips"][0]["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=3))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=aid,
        sourceStart=0, sourceEnd=2, timelineStart=5,
        transitionIn={"type": "fade", "duration": .5}))
    files = worker_files(suite, pid, tmp_path, "gaps_fade")
    for path in files.values():
        video, frames = inspect(path)
        assert float(video["duration"]) == 6.5 and len(frames) == 130
        assert frames[40:60].max() < 5
        samples = pcm(path)
        assert np.abs(samples[int(2.1*48000):int(2.9*48000)]).max() < 1e-5
        for t in (.5, 3.5, 4.8, 5.8):
            chunk = samples[int(t*48000):int((t+.15)*48000)]
            assert np.sqrt(np.mean(chunk**2)) > .015
        command, _ = suite._render_command(suite._load_project(pid), tmp_path/"command.mp4",
            profile="quality", encoder="cpu", work_dir=tmp_path)
        assert "acrossfade" in command[command.index("-filter_complex")+1]
    save_evidence("gaps_fade", files, {"duration": 6.5, "gap": [2, 3], "acrossfade_preserved": True})


def test_project_master_is_applied_once_after_group_mix(media_suite, tmp_path):
    suite, source = media_suite
    direct, _ = seed(suite, source, "Master reference")
    group, _ = seed(suite, source, "Master group", nested=True)
    for pid in (direct, group):
        suite.patch_submix(pid, "master", SubmixPatch(expectedRevision=suite.get_project(pid)["revision"], volume=.5))
    expected = worker_files(suite, direct, tmp_path, "master_reference")
    files = worker_files(suite, group, tmp_path, "master_group")
    values = {}
    for kind, path in files.items():
        a, b = pcm(path)[4800:86400], pcm(expected[kind])[4800:86400]
        ratio = float(np.sqrt(np.mean(a**2)/np.mean(b**2)))
        assert abs(ratio-1) < .009, (kind, ratio)
        values[kind+"_rms_ratio"] = ratio
    save_evidence("master_once", files, values)


@pytest.mark.parametrize("track", ["text", "music"])
def test_child_without_base_video_has_real_canvas_and_content(media_suite, tmp_path, track):
    suite, source = media_suite
    pid = suite.create_project(ProjectCreate(name="Canvas", width=320, height=240, fps=20))["projectId"]
    if track == "music":
        audio = tmp_path/"source.wav"
        run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-vn", "-t", "2",
             "-c:a", "pcm_f32le", str(audio)])
        source = audio
    aid = suite.add_local_file(pid, source)["assetId"]
    options = {"text": "GROUP 42", "duration": 2} if track == "text" else {"assetId": aid, "sourceEnd": 2}
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track=track, **options))
    suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[p["clips"][0]["clipId"]]))
    files = worker_files(suite, pid, tmp_path, "canvas_"+track)
    for path in files.values():
        video, frames = inspect(path)
        assert float(video["duration"]) == 2 and len(frames) == 40
        if track == "text":
            assert all(f.max() > 240 and f.mean() < 30 for f in frames)
        else:
            assert frames.max() < 5
            samples = pcm(path)[4800:86400]
            peak = np.abs(np.fft.rfft(samples)).argmax()*48000/len(samples)
            assert abs(peak-440) < 3 and np.sqrt(np.mean(samples**2)) > .04
    save_evidence("canvas_"+track, files, {"duration": 2, "frames": 40, "content_visible_or_audible": True})


def test_two_levels_repeated_child_and_gap_real_cache(media_suite, tmp_path):
    suite, source = media_suite
    pid, _ = seed(suite, source, "Repeated", nested=True)
    p = suite.get_project(pid)
    child = p["clips"][0]["sequenceId"]
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p["revision"], name="Middle"))
    middle = next(s["sequenceId"] for s in p["sequences"] if s["name"] == "Middle")
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=middle))
    for start in (0, 6):
        p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", sequenceId=child,
            sourceStart=0, sourceEnd=2, timelineStart=start))
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p["revision"], name="Outer"))
    outer = next(s["sequenceId"] for s in p["sequences"] if s["name"] == "Outer")
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=outer))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", sequenceId=middle,
        sourceStart=0, sourceEnd=8))
    suite.patch_project(pid, ProjectPatch(expectedRevision=p["revision"], fps=25))
    files = worker_files(suite, pid, tmp_path, "recursive")
    raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-an", "-vf", "fps=25", "-pix_fmt",
        "rgb24", "-f", "rawvideo", "pipe:1"])
    baseline = np.frombuffer(raw, np.uint8).reshape(-1, 240, 320, 3)
    for path in files.values():
        video, frames = inspect(path)
        assert float(video["duration"]) == 8 and len(frames) == 200
        assert frames[50:150].max() < 5
        for segment in (frames[:50], frames[150:]):
            assert np.abs(segment.astype(float)-baseline.astype(float)).mean() < 2
        samples = pcm(path)
        assert np.abs(samples[int(2.1*48000):int(5.9*48000)]).max() < 1e-5
    # A limpeza pode remover a copia anterior quando o conteudo e duplicado.
    original_hash = hashlib.sha256(files["preview"].read_bytes()).hexdigest()
    saved_preview = tmp_path/"recursive-original.mp4"
    shutil.copy2(files["preview"], saved_preview)
    files["preview"] = saved_preview
    # Uma nova requisicao do mesmo conteudo conserva os bytes compostos.
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
        resolutionDivisor=1, segmentCache=True, sourceKey=hashlib.sha256(b"recursive-reuse").hexdigest()[:32]))
    reused = wait_job(suite, job["jobId"])["result"]["preview"]
    assert reused["segmentCache"]["wholeReused"]
    assert hashlib.sha256((suite._preview_dir(pid)/reused["filename"]).read_bytes()).hexdigest() == original_hash
    save_evidence("recursive", files, {"duration": 8, "frames": 200, "fps": 25, "levels": 2, "whole_reused": True})


@pytest.mark.parametrize("nested", [False, True])
def test_leading_gap_has_silent_audio_until_first_picture(media_suite, tmp_path, nested):
    suite, source = media_suite
    pid, cid = seed(suite, source, "Gap", nested=nested)
    p = suite.get_project(pid)
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"], timelineStart=1))
    files = worker_files(suite, pid, tmp_path, f"gap_{nested}")
    for path in files.values():
        video, frames = inspect(path)
        assert float(video["duration"]) == 3 and len(frames) == 60
        assert frames[:20].max() < 5
        samples = pcm(path)
        assert np.abs(samples[:int(.95*48000)]).max() < 1e-5
        chunk = samples[int(1.1*48000):int(1.9*48000)]
        assert np.sqrt(np.mean(chunk**2)) > .04
        peak = np.abs(np.fft.rfft(chunk)).argmax()*48000/len(chunk)
        assert abs(peak-440) < 3
    save_evidence(f"gap_{nested}", files, {"duration": 3, "silent_until": .95, "fft": 440})


@pytest.mark.parametrize("flattened", [False, True])
def test_group_multitrack_settings_audio_and_parent_effect_against_lossless_boundary(media_suite, tmp_path, flattened):
    suite, source = media_suite
    pid, cid = seed(suite, source, "Layered")
    p = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)["revision"], kind="video"))
    upper = next(t for t in p["tracks"] if t["kind"] == "video" and t["trackId"] != p["clips"][0]["trackId"])
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", trackId=upper["trackId"],
        assetId=p["clips"][0]["assetId"], sourceStart=.5, sourceEnd=1.5, timelineStart=.5, volume=.3,
        effects=[{"type": "brightness", "value": -.2}]))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
    cid, sid = p["clips"][0]["clipId"], p["clips"][0]["sequenceId"]
    p = suite.update_sequence_settings(pid, SequenceSettings(expectedRevision=p["revision"], sequenceId=sid,
        width=640, height=360, fps=25))
    reference_project = copy.deepcopy(suite._load_project(pid))
    child = next(s for s in reference_project["sequences"] if s["sequenceId"] == sid)
    reference_project.update(clips=copy.deepcopy(child["clips"]), tracks=copy.deepcopy(child["tracks"]),
        settings=copy.deepcopy(child["settings"]), activeSequenceId=sid)
    intermediate = tmp_path/"reference_lossless.mkv"
    command, _ = suite._render_flat_command(reference_project, intermediate, profile="quality", encoder="cpu",
        work_dir=tmp_path, composition_duration=2)
    at = command.index("-c:v")
    # A referencia fecha uma fronteira real em FFV1/PCM; nenhum H.264/AAC interno.
    command = command[:at]+["-c:v", "ffv1", "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le", "-t", "2", "-f", "matroska", str(intermediate)]
    run(command)
    reference, ref_cid = seed(suite, intermediate, "Lossless reference")
    for project_id, clip_id in ((pid, cid), (reference, ref_cid)):
        suite.patch_clip(project_id, clip_id, ClipPatch(expectedRevision=suite.get_project(project_id)["revision"],
            effects=[{"type": "brightness", "value": .3}], volume=.5))
    expected = worker_files(suite, reference, tmp_path, "reference_layered")
    if flattened:
        suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=suite.get_project(pid)["revision"], clipId=cid))
    actual = worker_files(suite, pid, tmp_path, "group_layered")
    values = {}
    for kind, path in actual.items():
        video, decoded = inspect(path)
        _, baseline = inspect(expected[kind])
        assert (video["width"], video["height"], video["r_frame_rate"]) == (320, 240, "20/1")
        assert len(decoded) == len(baseline) == 40
        diff = float(np.abs(decoded.astype(float)-baseline.astype(float)).mean())
        assert diff < 2, (kind, diff)
        audio, reference_audio = pcm(path), pcm(expected[kind])
        rms = lambda a: float(np.sqrt(np.mean(a[int(.2*48000):int(1.8*48000)]**2)))
        assert abs(rms(audio)/rms(reference_audio)-1) < .03
        values[kind+"_mean_difference"] = diff
        values[kind+"_audio_rms_ratio"] = rms(audio)/rms(reference_audio)
    # Quadro/seleção/sequência passam pelo mesmo limite de grupo.
    frame = suite.export_frame(pid, FrameCreate(expectedRevision=suite.get_project(pid)["revision"], time=.7))
    assert Path(frame["path"]).is_file()
    selected_ids = [c["clipId"] for c in suite.get_project(pid)["clips"]] if flattened else [cid]
    selected = suite.export_selected_clips(pid, SelectionExport(expectedRevision=suite.get_project(pid)["revision"], clipIds=selected_ids))
    assert float(inspect(Path(selected["path"]))[0]["duration"]) == 2
    root = suite.get_project(pid)["activeSequenceId"]
    sequence = suite.export_sequence(pid, SequenceExport(expectedRevision=suite.get_project(pid)["revision"], sequenceId=root))
    assert float(inspect(Path(sequence["path"]))[0]["duration"]) == 2
    save_evidence("layered_"+str(flattened), actual, values)
