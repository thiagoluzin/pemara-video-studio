"""Public Program extraction preserves editable lanes and independent nested graphs."""

import copy
import hashlib
import json
import subprocess
import uuid

import numpy as np
import pytest

from editor_suite import ClipCreate, ClipPatch, SequenceOpen
from editor_core.common import EditorSuiteError
from editor_core.group_composition import sequence_source_clock
from editor_core.program_splice import build
from editor_core.sequence_transcript import capture
from editor_core.transcript_edit import extract_program
from copilot.task_groups import get_history
from tests.test_sequence_transcript_audio import audio_scene as audio_scene
from tests.test_sequence_transcript_review import publish


def scene(data, nested=False, layered=False, paired=False, free=False, alpha=False):
    suite, pid, _, folder = data
    source = folder / "authored.mkv"
    subprocess.run(
        [
            suite.ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=160x90:r=30:d=4",
            "-f",
            "lavfi",
            "-i",
            "aevalsrc=0.1*sin(2*PI*(660*t+30*t*t)):s=48000:d=4",
            "-c:v",
            "ffv1",
            "-c:a",
            "pcm_s16le",
            str(source),
        ],
        capture_output=True,
        check=True,
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    aid = suite.add_local_file(pid, source)["assetId"]
    p = suite._load_project(pid)
    p["clips"] = []
    suite._save_project(p)
    for i in range(2):
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=suite.get_project(pid)["revision"],
                track="video",
                assetId=aid,
                sourceStart=2 * i,
                sourceEnd=2 * i + 2,
                timelineStart=2 * i,
                volume=0.25 + 0.5 * i,
                transitionIn={"type": "fade", "duration": 0.5} if i else None,
            ),
        )
    p = suite._load_project(pid)
    p["clips"][0]["keyframes"] = {"volume": [{"t": 0, "v": 0.25}, {"t": 2, "v": 0.75}]}
    if nested:
        child = copy.deepcopy(p["clips"][1])
        child.update(clipId="deep-video", timelineStart=0, transitionIn=None)
        deep = dict(
            sequenceId="deep-source",
            name="Deep",
            clips=[child],
            tracks=copy.deepcopy(p["tracks"]),
            settings=copy.deepcopy(p["settings"]),
            compositionGroups=[],
        )
        inner = dict(
            sequenceId="inner-source",
            name="Inner",
            clips=[
                dict(
                    clipId="deep-parent",
                    sequenceId="deep-source",
                    sequenceSourceClock="composed-v1",
                    track="video",
                    trackId="video",
                    sourceStart=0,
                    sourceEnd=2,
                    duration=2,
                    timelineStart=0,
                    speed=1,
                    volume=1,
                    audioLinked=True,
                )
            ],
            tracks=copy.deepcopy(p["tracks"]),
            settings=copy.deepcopy(p["settings"]),
            compositionGroups=[],
        )
        p["sequences"].extend([deep, inner])
        parent = p["clips"][1]
        parent.pop("assetId")
        parent.update(
            sequenceId="inner-source",
            sequenceSourceClock="composed-v1",
            sourceStart=0,
            sourceEnd=2,
            duration=2,
            volume=1,
        )
    if paired:
        visual = p["clips"][1]
        visual.update(audioLinked=False, avLinkId=uuid.uuid4().hex, avLinkRole="video")
        audio = copy.deepcopy(visual)
        audio.update(
            clipId=uuid.uuid4().hex,
            track="voice",
            trackId="voice",
            mediaComponent="audio",
            avLinkRole="audio",
            transitionIn=None,
        )
        p["clips"].append(audio)
    if free:
        p["clips"][1].update(timelineStart=1.5, transitionIn=None)
    if alpha:
        p["clips"][0]["keyframes"]["opacity"] = [{"t": 0, "v": 0.6}, {"t": 2, "v": 1}]
    if layered:
        track = copy.deepcopy(next(t for t in p["tracks"] if t["trackId"] == "video"))
        track.update(trackId="upper", index=1, volume=0.4)
        p["tracks"].append(track)
        upper = copy.deepcopy(p["clips"][0])
        upper.update(
            clipId="upper-video",
            trackId="upper",
            timelineStart=0.4,
            sourceEnd=0.6,
            duration=0.6,
            transitionIn=None,
            keyframes={},
        )
        p["clips"].append(upper)
    next(t for t in p["tracks"] if t["trackId"] == "video")["volume"] = 0.5
    next(b for b in p["submixes"] if b["id"] == "master")["volume"] = 0.6
    suite._save_project(p)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=suite.get_project(pid)["revision"],
            track="caption",
            text="CORTE",
            timelineStart=1.2,
            duration=1,
        ),
    )
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=suite.get_project(pid)["revision"],
            track="music",
            assetId=aid,
            mediaComponent="audio",
            sourceStart=0,
            sourceEnd=3.5,
            timelineStart=0,
            volume=0.1,
        ),
    )
    p = suite._load_project(pid)
    p["markers"] = [dict(markerId="after-marker", time=3, label="After", color="accent")]
    p["region"] = {"in": 0.5, "out": 3}
    p["clips"] = [suite._normalize_clip(p, c) for c in p["clips"]]
    suite._save_project(p)
    publish(
        suite,
        pid,
        [dict(start=1.4, end=1.6, text="Corte", words=[dict(start=1.4, end=1.6, text="Corte")])],
        sequence_source_clock(suite._load_project(pid)).duration,
    )
    return suite, pid, aid, folder


def render(suite, pid, folder, name, project=None, resolution="source"):
    work = folder / name
    work.mkdir()
    target = work / "output.nut"
    command, duration = suite._render_command(
        project or suite._load_project(pid),
        target,
        profile="quality",
        encoder="cpu",
        work_dir=work,
        spec=dict(resolution=resolution, container="mp4"),
    )
    command[command.index("-c:v") + 1] = "ffv1"
    command[command.index("-c:a") + 1] = "pcm_f32le"
    for option in ("-preset", "-crf", "-b:a", "-movflags"):
        if option in command:
            n = command.index(option)
            del command[n : n + 2]
    n = max(i for i, v in enumerate(command) if v == "-f")
    command[n + 1] = "nut"
    command[1:1] = ["-filter_complex_threads", "1"]
    (work / "command.json").write_text(json.dumps(command))
    run = subprocess.run(
        command, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW
    )
    (work / "stderr.log").write_bytes(run.stderr)
    assert run.returncode == 0, run.stderr[-5000:].decode(errors="replace")
    width, height, _, _ = suite._export_geometry(
        (project or suite._load_project(pid))["settings"], dict(resolution=resolution)
    )

    def raw(options):
        return subprocess.run(
            [suite.ffmpeg, "-v", "error", "-xerror", "-i", str(target), *options, "-"],
            capture_output=True,
            check=True,
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout

    rgb = np.frombuffer(
        raw(["-an", "-pix_fmt", "rgb24", "-f", "rawvideo"]), dtype=np.uint8
    ).reshape(-1, height, width, 3)
    pcm = np.frombuffer(raw(["-vn", "-ac", "1", "-ar", "48000", "-f", "f32le"]), dtype="<f4")
    return rgb, pcm, target, duration


@pytest.mark.parametrize("nested,layered", [(False, False), (True, False), (True, True)])
def test_public_overlap_media_history_and_root_controls(audio_scene, nested, layered):
    suite, pid, _, folder = scene(audio_scene, nested, layered)
    original = copy.deepcopy(suite._load_project(pid))
    (folder / "original-project.json").write_text(
        json.dumps(original, ensure_ascii=False), encoding="utf-8"
    )
    before = render(suite, pid, folder, "before")
    extract_program(suite, capture(suite, pid), 1.4, 1.6)
    changed = suite._load_project(pid)
    for key in ("tracks", "submixes", "grade", "timecode", "settings", "captionStyle"):
        assert changed.get(key) == original.get(key), key
    assert any(c["track"] == "caption" and c["text"] == "CORTE" for c in changed["clips"])
    after = render(suite, pid, folder, "after-marker")
    expected_rgb = np.concatenate([before[0][:42], before[0][48:]])
    expected_pcm = np.concatenate([before[1][:67200], before[1][76800:]])
    assert after[0].shape == expected_rgb.shape and len(after[1]) == len(expected_pcm)
    rgb_error = float(abs(after[0].astype(float) - expected_rgb.astype(float)).mean())
    pcm_error = float(np.sqrt(np.mean((after[1] - expected_pcm) ** 2)))
    assert rgb_error < 0.01, rgb_error
    assert pcm_error < 0.0001, pcm_error
    history = get_history(suite)
    history.undo(suite, pid)
    undo = render(suite, pid, folder, "undo")
    assert np.array_equal(before[0], undo[0]) and np.array_equal(before[1], undo[1])
    history.redo(suite, pid)
    redo = render(suite, pid, folder, "redo")
    assert np.array_equal(after[0], redo[0]) and np.array_equal(after[1], redo[1])
    (folder / "result.json").write_text(
        json.dumps(
            dict(
                rgbError=rgb_error,
                pcmRmsError=pcm_error,
                frames=len(after[0]),
                samples=len(after[1]),
                nested=nested,
                layered=layered,
                files={
                    str(x[2]): hashlib.sha256(x[2].read_bytes()).hexdigest()
                    for x in (before, after, undo, redo)
                },
            ),
            indent=2,
        )
    )


def test_nested_sources_are_independent_editable_and_reopen(audio_scene):
    suite, pid, _, _ = scene(audio_scene, nested=True)
    root = suite._load_project(pid)
    changed = build(suite, root, 1.4, 1.6)
    suite._save_project(changed)
    p = suite._load_project(pid)
    parents = [c for c in p["clips"] if c["track"] == "video"]
    known = {s["sequenceId"]: s for s in p["sequences"]}

    def chain(parent):
        s = known[parent["sequenceId"]]
        ids = []
        while True:
            ids.append(s["sequenceId"])
            refs = [c["sequenceId"] for c in s["clips"] if c.get("sequenceId")]
            if not refs:
                return ids, s
            s = known[refs[0]]

    left, left_deep = chain(parents[0])
    right, right_deep = chain(parents[1])
    assert not set(left) & set(right)
    left_before = copy.deepcopy([known[x] for x in left])
    original_deep = copy.deepcopy(known["deep-source"])
    sid = right_deep["sequenceId"]
    suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=sid))
    p = suite._load_project(pid)
    suite.patch_clip(
        pid, p["clips"][0]["clipId"], ClipPatch(expectedRevision=p["revision"], volume=0.13)
    )
    suite.open_sequence(
        pid,
        SequenceOpen(
            expectedRevision=suite.get_project(pid)["revision"], sequenceId=root["activeSequenceId"]
        ),
    )
    reopened = suite._load_project(pid)
    now = {s["sequenceId"]: s for s in reopened["sequences"]}
    assert [now[x] for x in left] == left_before and now["deep-source"] == original_deep
    assert now[sid]["clips"][0]["volume"] == pytest.approx(0.13)
    assert reopened["submixes"] == root["submixes"] and reopened.get("grade") == root.get("grade")


@pytest.mark.parametrize("where", ["clip", "track", "nested", "owner"])
def test_locked_contributors_refuse_atomically(audio_scene, where):
    suite, pid, _, _ = scene(audio_scene, nested=True)
    p = suite._load_project(pid)
    if where == "clip":
        p["clips"][0]["locked"] = True
    elif where == "track":
        p["tracks"][0]["locked"] = True
    elif where == "nested":
        next(s for s in p["sequences"] if s["sequenceId"] == "deep-source")["clips"][0][
            "locked"
        ] = True
    else:
        # A locked captured ancestor is a contributor even if its child is unlocked.
        p["compositionGroups"] = [
            dict(groupId="locked-owner", parent={"locked": True}, sequence={})
        ]
    suite._save_project(p)
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError):
        extract_program(suite, capture(suite, pid), 1.4, 1.6)
    assert suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize("mode", ["paired", "free", "alpha"])
def test_overlap_variants_keep_media_and_valid_relations(audio_scene, mode):
    suite, pid, _, folder = scene(audio_scene, **{mode: True})
    before = render(suite, pid, folder, "variant-before")
    extract_program(suite, capture(suite, pid), 1.6, 1.8)
    after = render(suite, pid, folder, "variant-after")
    rgb = np.concatenate([before[0][:48], before[0][54:]])
    pcm = np.concatenate([before[1][:76800], before[1][86400:]])
    assert after[0].shape == rgb.shape and len(after[1]) == len(pcm)
    assert abs(after[0].astype(float) - rgb.astype(float)).mean() < 0.01
    assert np.sqrt(np.mean((after[1] - pcm) ** 2)) < 0.0001
    if mode == "paired":
        p = suite._load_project(pid)
        from editor_core.av_links import validate_project

        validate_project(p)
        assert any(c["track"] == "voice" and c.get("sequenceId") for c in p["clips"])
        assert any(c.get("avLinkId") for s in p["sequences"] for c in s["clips"])


def test_undo_while_source_open_restores_root_mix(audio_scene):
    suite, pid, _, _ = scene(audio_scene)
    root = copy.deepcopy(suite._load_project(pid))
    extract_program(suite, capture(suite, pid), 1.4, 1.6)
    changed = suite._load_project(pid)
    sid = next(c["sequenceId"] for c in changed["clips"] if c["track"] == "video")
    suite.open_sequence(pid, SequenceOpen(expectedRevision=changed["revision"], sequenceId=sid))
    assert suite._load_project(pid)["submixes"] != root["submixes"]
    history = get_history(suite)
    history.undo(suite, pid)
    p = suite._load_project(pid)
    assert p["activeSequenceId"] == root["activeSequenceId"] and p["submixes"] == root["submixes"]
    assert not p.get("_programSourceScope") and p["clips"] == root["clips"]
    history.redo(suite, pid)
    assert suite._load_project(pid)["clips"] == changed["clips"]


@pytest.mark.parametrize("failure", ["before_commit", "after_commit", "after_save"])
def test_publication_failure_restores_exact_bytes_versions_and_history(
    audio_scene, monkeypatch, failure
):
    suite, pid, _, _ = scene(audio_scene)
    context = capture(suite, pid)
    before = suite._project_path(pid).read_bytes()
    versions = {p.name: p.read_bytes() for _, p in suite._history_files(pid)}
    history = get_history(suite)
    stack = copy.deepcopy(history.capture_stack(pid))
    commit = history.commit
    save = suite._save_project

    def fail_commit(*args, **kwargs):
        if failure == "after_commit":
            commit(*args, **kwargs)
        raise OSError("injected commit failure")

    def fail_save(*args, **kwargs):
        save(*args, **kwargs)
        raise OSError("injected post-save failure")

    if failure == "after_save":
        monkeypatch.setattr(suite, "_save_project", fail_save)
    else:
        monkeypatch.setattr(history, "commit", fail_commit)
    with pytest.raises(OSError):
        extract_program(suite, context, 1.4, 1.6)
    assert suite._project_path(pid).read_bytes() == before
    assert {p.name: p.read_bytes() for _, p in suite._history_files(pid)} == versions
    assert history.capture_stack(pid) == stack


@pytest.mark.parametrize("animation", ["fade", "keyframe"])
def test_root_overlay_keeps_animation_across_program_cut(audio_scene, animation):
    suite, pid, _, folder = scene(audio_scene)
    from PySide6.QtGui import QImage, QColor

    image = folder / "overlay.png"
    bitmap = QImage(16, 16, QImage.Format.Format_RGBA8888)
    bitmap.fill(QColor("green"))
    assert bitmap.save(str(image))
    aid = suite.add_local_file(pid, image)["assetId"]
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=suite.get_project(pid)["revision"],
            track="overlay",
            assetId=aid,
            timelineStart=0.3,
            duration=2.5,
            overlayAnimation="fade" if animation == "fade" else "none",
            overlayOpacity=0.7,
        ),
    )
    p = suite._load_project(pid)
    if animation == "keyframe":
        overlay = next(c for c in p["clips"] if c["track"] == "overlay")
        overlay["keyframes"] = {
            "x": [{"t": 0, "v": 0.1}, {"t": 2.5, "v": 0.8}],
            "opacity": [{"t": 0, "v": 0.2}, {"t": 2.5, "v": 0.8}],
        }
        p["clips"] = [suite._normalize_clip(p, c) for c in p["clips"]]
        suite._save_project(p)
    publish(
        suite,
        pid,
        [dict(start=1.4, end=1.6, text="Corte", words=[dict(start=1.4, end=1.6, text="Corte")])],
        3.5,
    )
    before = render(suite, pid, folder, "overlay-before")
    extract_program(suite, capture(suite, pid), 1.4, 1.6)
    after = render(suite, pid, folder, "overlay-after")
    expected = np.concatenate([before[0][:42], before[0][48:]])
    assert after[0].shape == expected.shape
    error = float(abs(after[0].astype(float) - expected.astype(float)).mean())
    assert error < 0.01, error

    if animation == "keyframe":
        from editor_core.keyframe_editor import add_keyframe
        from editor_suite import ClipSplit

        p = suite._load_project(pid)
        overlay = next(c for c in p["clips"] if c["track"] == "overlay")
        keys = add_keyframe(overlay["keyframes"], "opacity", 1.4, 0)
        suite.patch_clip(
            pid, overlay["clipId"], ClipPatch(expectedRevision=p["revision"], keyframes=keys)
        )
        p = suite._load_project(pid)
        overlay = next(c for c in p["clips"] if c["track"] == "overlay")
        assert any(
            abs(k["t"] - 1.6) < 1e-6 and k["v"] == 0
            for k in overlay["overlayRenderWindow"]["original"]["keyframes"]["opacity"]
        )
        animated = render(suite, pid, folder, "overlay-edited")
        reference = copy.deepcopy(p)
        item = next(c for c in reference["clips"] if c["track"] == "overlay")
        item["overlayRenderWindow"]["original"]["keyframes"]["opacity"] = [
            {"t": 0, "v": 0},
            {"t": 2.5, "v": 0},
        ]
        zero = render(suite, pid, folder, "overlay-zero", project=reference)
        assert np.array_equal(animated[0][51], zero[0][51])
        suite.split_clip(
            pid, overlay["clipId"], ClipSplit(expectedRevision=p["revision"], atSeconds=1.7)
        )
        split = render(suite, pid, folder, "overlay-split")
        assert np.array_equal(animated[0], split[0])
        p = suite._load_project(pid)
        overlay = next(c for c in p["clips"] if c["track"] == "overlay")
        p = suite.patch_clip(
            pid, overlay["clipId"], ClipPatch(expectedRevision=p["revision"], speed=2)
        )
        assert not next(c for c in p["clips"] if c["clipId"] == overlay["clipId"]).get(
            "overlayRenderWindow"
        )


@pytest.mark.parametrize("mode", ["flattened", "multi-free"])
def test_composition_owner_and_global_overlap_strategy(audio_scene, mode):
    suite, pid, _, folder = scene(
        audio_scene,
        nested=mode == "flattened",
        layered=mode == "multi-free",
        free=mode == "multi-free",
    )
    if mode == "flattened":
        from editor_core.group_composition import mapped_flatten_group

        p = suite._load_project(pid)
        parent = p["clips"][1]
        child = next(seq for seq in p["sequences"] if seq["sequenceId"] == parent["sequenceId"])
        group, members = mapped_flatten_group(child, parent)
        p["clips"] = [c for c in p["clips"] if c["clipId"] != parent["clipId"]] + members
        p["compositionGroups"] = [group]
        suite._save_project(p)
        publish(
            suite,
            pid,
            [
                dict(
                    start=1.4, end=1.6, text="Corte", words=[dict(start=1.4, end=1.6, text="Corte")]
                )
            ],
            sequence_source_clock(suite._load_project(pid)).duration,
        )
    before = render(suite, pid, folder, "scope-before")
    extract_program(suite, capture(suite, pid), 1.4, 1.6)
    after = render(suite, pid, folder, "scope-after")
    rgb = np.concatenate([before[0][:42], before[0][48:]])
    pcm = np.concatenate([before[1][:67200], before[1][76800:]])
    assert after[0].shape == rgb.shape and len(after[1]) == len(pcm)
    assert abs(after[0].astype(float) - rgb.astype(float)).mean() < 0.01
    assert np.sqrt(np.mean((after[1] - pcm) ** 2)) < 0.0001


def test_hot_master_is_reapplied_after_cut_not_hidden_in_sources(audio_scene):
    suite, pid, _, folder = scene(audio_scene)
    original = copy.deepcopy(suite._load_project(pid))
    neutral = copy.deepcopy(original)
    next(b for b in neutral["submixes"] if b["id"] == "master")["volume"] = 1
    before = render(suite, pid, folder, "premaster", project=neutral)
    p = suite._load_project(pid)
    next(b for b in p["submixes"] if b["id"] == "master")["volume"] = 4
    suite._save_project(p)
    publish(
        suite,
        pid,
        [dict(start=1.4, end=1.6, text="Corte", words=[dict(start=1.4, end=1.6, text="Corte")])],
        3.5,
    )
    extract_program(suite, capture(suite, pid), 1.4, 1.6)
    after = render(suite, pid, folder, "hot-after")
    premaster = np.concatenate([before[1][:67200], before[1][76800:]])
    expected = subprocess.run(
        [
            suite.ffmpeg,
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-af",
            "volume=4,aresample=48000,alimiter=limit=0.95:latency=1:level=0",
            "-f",
            "f32le",
            "pipe:1",
        ],
        input=premaster.astype("<f4").tobytes(),
        capture_output=True,
        check=True,
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).stdout
    pcm = np.frombuffer(expected, dtype="<f4")
    assert len(after[1]) == len(pcm)
    assert np.sqrt(np.mean((after[1] - pcm) ** 2)) < 0.0001
    assert (
        next(b for b in suite._load_project(pid)["submixes"] if b["id"] == "master")["volume"] == 4
    )


@pytest.mark.parametrize("at,duration", [(1.4, 0.2), (1.9, 0.2)])
def test_main_timeline_extraction_projects_all_ruler_aliases(audio_scene, at, duration):
    from desktop.controllers.timeline_controller import TimelineController

    suite, pid, _, folder = scene(audio_scene, nested=True)
    before = render(suite, pid, folder, "timeline-before")
    tl = TimelineController(suite)
    tl.setProjectId(pid)
    try:
        assert tl.extractRange(at, duration)
        after = render(suite, pid, folder, "timeline-after")
        # 1.9..2.1 on the legacy ruler covers Program1.9..2 and1.5..1.6.
        ranges = [(1.4, 1.6)] if at == 1.4 else [(1.5, 1.6), (1.9, 2)]
        rgb, pcm = before[:2]
        for a, b in reversed(ranges):
            rgb = np.concatenate([rgb[: round(a * 30)], rgb[round(b * 30) :]])
            pcm = np.concatenate([pcm[: round(a * 48000)], pcm[round(b * 48000) :]])
        assert after[0].shape == rgb.shape and len(after[1]) == len(pcm)
        assert abs(after[0].astype(float) - rgb.astype(float)).mean() < 0.01
        assert np.sqrt(np.mean((after[1] - pcm) ** 2)) < 0.0001
        assert tl.undoLast()["ok"]
        assert sequence_source_clock(suite._load_project(pid)).duration == 3.5
        assert tl.redoLast()["ok"]
    finally:
        tl.sourceFrames.shutdown()


def test_one_retained_frame_and_undo_redo(audio_scene):
    suite, pid, _, folder = scene(audio_scene)
    from editor_core.program_splice import extract

    original = suite._load_project(pid)
    history = get_history(suite)
    before = history.capture(suite, pid)
    result = extract(suite, original, 0, 3.5 - 1 / 30)
    suite._save_project(result)
    history.commit(suite, pid, "One frame", before)
    output = render(suite, pid, folder, "one-frame")
    assert len(output[0]) == 1
    history.undo(suite, pid)
    history.redo(suite, pid)
    assert len(suite._load_project(pid)["clips"]) == len(result["clips"])


def test_source_track_effect_remains_live_in_root(audio_scene):
    from editor_suite import TrackPatch

    suite, pid, _, folder = scene(audio_scene, nested=True)
    extract_program(suite, capture(suite, pid), 1.4, 1.6)
    base = suite._load_project(pid)
    before = render(suite, pid, folder, "effect-before")
    parent = max(
        (c for c in base["clips"] if c["track"] == "video"), key=lambda c: c["timelineStart"]
    )
    suite.open_sequence(
        pid, SequenceOpen(expectedRevision=base["revision"], sequenceId=parent["sequenceId"])
    )
    local = suite._load_project(pid)
    suite.patch_track(
        pid,
        "video",
        TrackPatch(
            expectedRevision=local["revision"], effects=[{"type": "brightness", "value": 0.2}]
        ),
    )
    suite.open_sequence(
        pid,
        SequenceOpen(
            expectedRevision=suite.get_project(pid)["revision"], sequenceId=base["activeSequenceId"]
        ),
    )
    after = render(suite, pid, folder, "effect-after")
    assert np.array_equal(before[0][:42], after[0][:42])
    assert abs(before[0][42:].astype(float) - after[0][42:].astype(float)).mean() > 1
