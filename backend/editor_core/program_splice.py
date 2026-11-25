"""Pure Program-range extraction with editable, independent lane sources.

Root mixers, buses, captions, grade and timecode remain ordinary edit targets.
Only transition-bearing video lanes acquire captured sources; no media is baked.
"""

import copy
import math
import uuid

from .common import EditorSuiteError, ClipExtractRange
from .group_composition import sequence_source_clock, prepare_flatten_groups
from .render_graph import to_output_time, clip_output_duration, has_free_overlap
from .video_sampling import ensure_sampling_window


def _shift(value, start, end):
    return value if value <= start else start if value < end else value - (end - start)


def _clone_source(source, known, output):
    """One ID namespace per retained fragment, including all reachable sources."""
    maps = {key: {} for key in ("clipId", "groupId", "avLinkId", "sequenceId", "renderSpanId")}
    visiting = set()

    def identity(key, value):
        return maps[key].setdefault(value, uuid.uuid4().hex)

    def visit(value, depth=0, historical=False):
        if isinstance(value, list):
            return [visit(item, depth, historical) for item in value]
        if not isinstance(value, dict):
            return copy.deepcopy(value)
        result = {}
        for key, item in value.items():
            if key == "sequenceId" and item and historical:
                result[key] = maps["sequenceId"].get(item, item)
            elif key == "sequenceId" and item:
                if item in visiting or depth >= 8:
                    raise EditorSuiteError(
                        "SEQUENCE_CYCLE", "Ciclo ou limite de composição excedido.", 409
                    )
                if item not in known:
                    raise EditorSuiteError(
                        "SEQUENCE_NOT_FOUND", "Fonte aninhada não encontrada.", 409
                    )
                fresh = identity(key, item)
                if not any(s["sequenceId"] == fresh for s in output):
                    visiting.add(item)
                    child = visit(
                        {k: v for k, v in known[item].items() if k != "sequenceId"}, depth + 1
                    )
                    visiting.remove(item)
                    child["sequenceId"] = fresh
                    output.append(child)
                result[key] = fresh
            elif key in maps and isinstance(item, str) and item:
                result[key] = identity(key, item)
            elif key == "compositionGroupIds":
                result[key] = [identity("groupId", gid) for gid in item]
            else:
                result[key] = visit(item, depth, key == "parent")
        return result

    return visit(source)


def _validate_locks(context, known, stack=()):
    """Check all contributors before cloning or changing any model."""
    records = [*(context.get("clips") or []), *(context.get("renderSupportClips") or [])]
    used = {str(c.get("trackId") or c.get("track")) for c in records}
    used.update(
        str((g.get("parent") or {}).get("trackId") or "video")
        for g in context.get("compositionGroups") or []
    )
    if any(t.get("locked") and str(t.get("trackId")) in used for t in context.get("tracks") or []):
        raise EditorSuiteError(
            "PROGRAM_SPLICE_LOCKED", "Destrave as faixas participantes antes de extrair.", 409
        )
    for group in context.get("compositionGroups") or []:
        if (group.get("parent") or {}).get("locked"):
            raise EditorSuiteError(
                "PROGRAM_SPLICE_LOCKED", "Uma composição participante está travada.", 409
            )
        from .group_composition import composition_context

        members = [
            c for c in records if (c.get("compositionGroupIds") or [None])[-1] == group["groupId"]
        ]
        child, _ = composition_context(group, members)
        _validate_locks(child, known, stack)
    for clip in records:
        if clip.get("locked"):
            raise EditorSuiteError("PROGRAM_SPLICE_LOCKED", "Um contribuinte está travado.", 409)
        sid = clip.get("sequenceId")
        if sid:
            if sid in stack or len(stack) >= 8:
                raise EditorSuiteError(
                    "SEQUENCE_CYCLE", "Ciclo ou limite de composição excedido.", 409
                )
            if sid not in known:
                raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Fonte aninhada não encontrada.", 409)
            _validate_locks(known[sid], known, (*stack, sid))


def build(suite, root, start, end):
    """Extract in rendered Program seconds; return a new unsaved project."""
    from .timeline import MAX_CLIPS
    from .composition_interval import edit

    start, end = float(start), float(end)
    clock = sequence_source_clock(root)
    total = clock.duration
    if (
        not all(math.isfinite(v) for v in (start, end))
        or start < 0
        or end > total + 1e-8
        or end - start < 0.01 - 1e-12
    ):
        raise EditorSuiteError(
            "TRANSCRIPT_TIME_INVALID", "Intervalo inválido para excluir do Programa.", 422
        )
    known = {s["sequenceId"]: s for s in root.get("sequences") or []}
    _validate_locks(root, known, (root.get("activeSequenceId"),))
    result = copy.deepcopy(root)
    prepared = prepare_flatten_groups(root)
    videos = [c for c in prepared["clips"] if c["track"] == "video"]
    lane_ids = {c.get("trackId") or "video" for c in videos}
    layered = (
        len(lane_ids) > 1
        or any(
            c.get(k)
            for c in videos
            for k in ("mask", "chromaKey", "visualTransform", "warp", "maskTracking")
        )
        or any(
            any(k != "volume" and v for k, v in (c.get("keyframes") or {}).items()) for c in videos
        )
    )
    result["clips"] = []
    result["compositionGroups"] = []
    # Retain editable root non-video clips in the same clock used by render.
    video_links = {
        c["avLinkId"] for c in root["clips"] if c["track"] == "video" and c.get("avLinkId")
    }
    paired_audio = [
        c
        for c in root["clips"]
        if c.get("avLinkRole") == "audio" and c.get("avLinkId") in video_links
    ]
    paired_ids = {c["clipId"] for c in paired_audio}
    free_overlap = any(
        has_free_overlap(
            sorted(
                [c for c in videos if (c.get("trackId") or "video") == tid],
                key=lambda c: (c["timelineStart"], c.get("order", 0), c["clipId"]),
            )
        )
        for tid in lane_ids
    )
    for original in root["clips"]:
        if (
            original["track"] == "video"
            or original.get("compositionGroupIds")
            or original["clipId"] in paired_ids
        ):
            continue
        clip = copy.deepcopy(original)
        raw_start = float(clip.get("timelineStart") or 0)
        position = to_output_time(raw_start, clock.time_map)
        duration = clip_output_duration(clip)
        if clip["track"] == "overlay":
            from .overlay_window import capture

            capture(clip, position, to_output_time(raw_start + duration, clock.time_map))
        if clip["track"] in ("caption", "text", "overlay"):
            duration = to_output_time(raw_start + duration, clock.time_map) - position
        duration = min(duration, total - position)
        if duration <= 1e-9:
            continue
        if clip["track"] in ("caption", "text"):
            clip.update(duration=duration, sourceEnd=float(clip.get("sourceStart") or 0) + duration)
        elif clip["track"] == "overlay":
            clip.update(duration=duration, sourceEnd=float(clip.get("sourceStart") or 0) + duration)
        elif abs(duration - clip_output_duration(clip)) > 1e-9:
            ensure_sampling_window(clip)
            suite._trim_source_window(clip, 0, duration)
        clip["timelineStart"] = position
        result["clips"].append(clip)
    for tid in sorted(lane_ids):
        # Select physical members of this root lane; group descriptors preserve
        # their inner track domains and render-only transition dependencies.
        groups = [
            g
            for g in root.get("compositionGroups") or []
            if str((g.get("parent") or {}).get("trackId") or "video") == tid
        ]
        gids = {g["groupId"] for g in groups}
        members = [
            c
            for c in root["clips"]
            if (c.get("compositionGroupIds") or [None])[-1] in gids
            or (
                not c.get("compositionGroupIds")
                and c["track"] == "video"
                and (c.get("trackId") or "video") == tid
            )
        ]
        track = copy.deepcopy(next(t for t in root["tracks"] if t["trackId"] == tid))
        track.update(
            volume=1,
            pan=0,
            muted=False,
            solo=False,
            hidden=False,
            effects=[],
            audioEffects=[],
            keyframes={},
            blendMode="normal",
            trackMatte=None,
            submixId="master",
        )
        links = {c["avLinkId"] for c in members if c.get("avLinkId")}
        audio_members = [c for c in paired_audio if c["avLinkId"] in links]
        audio_tids = {c.get("trackId") or c["track"] for c in audio_members}
        source_tracks = [track]
        for audio_tid in sorted(audio_tids):
            audio_track = copy.deepcopy(
                next(t for t in root["tracks"] if t["trackId"] == audio_tid)
            )
            audio_track.update(
                volume=1,
                pan=0,
                muted=False,
                solo=False,
                hidden=False,
                effects=[],
                audioEffects=[],
                keyframes={},
                submixId="master",
            )
            source_tracks.append(audio_track)
        descriptor = dict(
            clips=[*members, *audio_members],
            tracks=source_tracks,
            settings=copy.deepcopy(root["settings"]),
            compositionGroups=groups,
            grade={},
            timecode={},
            captionStyle=copy.deepcopy(root.get("captionStyle") or {}),
            submixes=[
                dict(
                    id="master", name="Master", volume=1, pan=0, muted=False, solo=False, effects=[]
                )
            ],
            markers=copy.deepcopy(root.get("markers") or []),
            region=copy.deepcopy(root.get("region") or {}),
            sourceCanvasDuration=total,
            programLaneContext=dict(
                version=1,
                layered=layered,
                multiTrack=len(lane_ids) > 1,
                freeOverlap=free_overlap,
                timeMap=clock.time_map,
                duration=total,
            ),
        )
        if "colorPipeline" in root:
            descriptor["colorPipeline"] = copy.deepcopy(root["colorPipeline"])
        for number, (lo, hi) in enumerate(((0, start), (end, total))):
            if hi - lo < 1e-9:
                continue
            child = _clone_source(descriptor, known, result["sequences"])
            sid = uuid.uuid4().hex
            child.update(
                sequenceId=sid, name=("Antes" if number == 0 else "Depois") + " do corte - " + tid
            )
            result["sequences"].append(child)
            fragment_group = uuid.uuid4().hex
            parent = dict(
                clipId=uuid.uuid4().hex,
                track="video",
                trackId=tid,
                sequenceId=sid,
                sequenceSourceClock="composed-v1",
                timelineStart=0,
                sourceStart=0,
                sourceEnd=total,
                duration=total,
                speed=1,
                reverse=False,
                freeze=False,
                volume=1,
                audioLinked=True,
                effects=[],
                audioEffects=[],
                transitionIn=None,
                sourceLaneEffectsTrackId=tid,
                sourceAudioTrackId=tid,
                groupId=fragment_group,
                label=child["name"],
            )
            ensure_sampling_window(parent)
            suite._trim_source_window(parent, lo, hi)
            parent["timelineStart"] = lo if number == 0 else start
            result["clips"].append(suite._normalize_clip(result, parent))
            for audio_tid in sorted(audio_tids):
                audio_parent = copy.deepcopy(parent)
                audio_parent.update(
                    clipId=uuid.uuid4().hex,
                    track=next(t["kind"] for t in root["tracks"] if t["trackId"] == audio_tid),
                    trackId=audio_tid,
                    mediaComponent="audio",
                    sourceAudioTrackId=audio_tid,
                )
                audio_parent.pop("sourceLaneEffectsTrackId", None)
                result["clips"].append(suite._normalize_clip(result, audio_parent))
    # Video windows are already cut; ordinary root captions/audio use the
    # existing relation-aware cutter, in the new identity clock, once.
    from .overlay_window import remove as remove_overlay

    retained_overlays = [
        remove_overlay(c, start, end) for c in result["clips"] if c["track"] == "overlay"
    ]
    retained_video = [c for c in result["clips"] if c.get("sequenceId")]
    result["clips"] = [
        c for c in result["clips"] if not c.get("sequenceId") and c["track"] != "overlay"
    ]
    result["markers"] = []
    result, _ = edit(
        suite,
        result,
        "extract",
        ClipExtractRange(expectedRevision=root["revision"], atSeconds=start, duration=end - start),
    )
    result["clips"].extend(retained_video)
    result["clips"].extend(c for c in retained_overlays if c is not None)
    result["markers"] = [
        dict(m, time=_shift(to_output_time(float(m["time"]), clock.time_map), start, end))
        for m in root.get("markers") or []
        if not start < to_output_time(float(m["time"]), clock.time_map) < end
    ]
    result["region"] = {
        k: _shift(to_output_time(float(v), clock.time_map), start, end)
        for k, v in (root.get("region") or {}).items()
        if k in ("in", "out") and v is not None
    }
    if "sourceCanvasDuration" in root:
        result["sourceCanvasDuration"] = total - (end - start)
    from .composition_support import support_records

    def count(context):
        return len(context.get("clips") or []) + sum(1 for _ in support_records(context))

    if count(result) > MAX_CLIPS or any(count(s) > MAX_CLIPS for s in result["sequences"]):
        raise EditorSuiteError("TOO_MANY_CLIPS", "Limite de clipes atingido.")
    return result


def extract(suite, project, start, end):
    """Use the ordinary cutter where its ruler mapping is unique."""
    from .sequence_transcript import extraction_interval
    from .composition_interval import edit

    duration = sequence_source_clock(project).duration
    try:
        a, b = extraction_interval(project, start, end, duration)
    except EditorSuiteError as exc:
        if exc.code != "TRANSCRIPT_EXTRACT_OVERLAP":
            raise
        result = build(suite, project, start, end)
    else:
        ordinary = copy.deepcopy(project)
        from .overlay_window import FIELD, remove as remove_overlay

        overlays = [c for c in ordinary["clips"] if FIELD in c]
        ordinary["clips"] = [c for c in ordinary["clips"] if FIELD not in c]
        result, _ = edit(
            suite,
            ordinary,
            "extract",
            ClipExtractRange(expectedRevision=project["revision"], atSeconds=a, duration=b - a),
        )
        result["clips"].extend(
            c for clip in overlays if (c := remove_overlay(clip, a, b)) is not None
        )
    # Ordinary cuts can split a nested source into two clips. Give each edited
    # occurrence its own complete dependency graph without adding wrapper levels.
    known = {s["sequenceId"]: s for s in result.get("sequences") or []}
    old = {c["clipId"]: c for c in project["clips"]}
    clones = {}
    for clip in result["clips"]:
        sid = clip.get("sequenceId")
        if (
            not sid
            or sid not in {s["sequenceId"] for s in project.get("sequences") or []}
            or clip == old.get(clip["clipId"])
        ):
            continue
        key = (sid, clip.get("timelineStart"), clip.get("sourceStart"), clip.get("sourceEnd"))
        if key not in clones:
            descriptor = {k: v for k, v in known[sid].items() if k != "sequenceId"}
            cloned = _clone_source(descriptor, known, result["sequences"])
            fresh = uuid.uuid4().hex
            cloned["sequenceId"] = fresh
            result["sequences"].append(cloned)
            clones[key] = fresh
        clip["sequenceId"] = clones[key]
    if abs(duration - sequence_source_clock(result).duration - (end - start)) > 2e-6:
        raise EditorSuiteError(
            "TRANSCRIPT_EXTRACT_CLOCK",
            "A extração alteraria outro intervalo; montagem preservada.",
            409,
        )
    return result


def extract_ruler(suite, project, start, end):
    """Project every selected chronological segment; merge Program aliases once."""
    from .root_clock import timeline_segments

    clock = sequence_source_clock(project)
    ranges = []
    for span in timeline_segments(clock.time_map, clock.duration):
        lo = max(float(start), span.output_start)
        hi = min(float(end), span.output_end)
        if hi <= lo:
            continue
        a = max(0, lo + span.source_start - span.output_start)
        b = min(clock.duration, hi + span.source_start - span.output_start)
        if b > a + 1e-9:
            ranges.append((a, b))
    merged = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1] + 1e-9:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    result = project
    for a, b in reversed(merged):
        result = extract(suite, result, a, b)
    return result, bool(merged)
