"""Editable root overlays retain their original visual clock across Program cuts."""

import copy
import math
from .common import EditorSuiteError

FIELD = "overlayRenderWindow"


def read(clip):
    item = clip.get(FIELD)
    if item is None:
        return None
    if (
        not isinstance(item, dict)
        or set(item) != {"version", "original", "displayStart", "displayEnd", "segments"}
        or type(item.get("version")) is not int
        or item["version"] != 1
        or not isinstance(item.get("original"), dict)
        or FIELD in item["original"]
    ):
        raise EditorSuiteError("OVERLAY_WINDOW_INVALID", "Janela da sobreposição inválida.", 422)
    lo, hi = item["displayStart"], item["displayEnd"]
    segments = item["segments"]
    if (
        any(type(v) not in (int, float) or not math.isfinite(v) for v in (lo, hi))
        or hi <= lo
        or not isinstance(segments, list)
        or not segments
        or len(segments) > 2000
        or any(
            not isinstance(s, list)
            or len(s) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in s)
            or not 0 <= s[0] < s[1] <= hi - lo + 1e-7
            for s in segments
        )
    ):
        raise EditorSuiteError("OVERLAY_WINDOW_INVALID", "Relógio da sobreposição inválido.", 422)
    return item


def capture(clip, start, end):
    if read(clip):
        return
    clip[FIELD] = dict(
        version=1,
        original=copy.deepcopy(clip),
        displayStart=start,
        displayEnd=end,
        segments=[[0, end - start]],
    )


def _slice(segments, lo, hi):
    kept = []
    position = 0
    for a, b in segments:
        start = max(lo, position)
        end = min(hi, position + b - a)
        if end > start + 1e-9:
            kept.append([a + start - position, a + end - position])
        position += b - a
    return kept


def trim(clip, head, tail):
    item = read(clip)
    if item:
        item["segments"] = _slice(item["segments"], head, tail)
        read(clip)
        clip["keyframes"] = project_keyframes(item)


def remove(clip, start, end):
    item = read(clip)
    position = float(clip["timelineStart"])
    duration = sum(b - a for a, b in item["segments"])
    lo = max(0, start - position)
    hi = min(duration, end - position)
    if hi > lo:
        item["segments"] = [
            *_slice(item["segments"], 0, lo),
            *_slice(item["segments"], hi, duration),
        ]
    if not item["segments"]:
        return None
    if position >= end:
        position -= end - start
    elif position >= start:
        position = start
    duration = sum(b - a for a, b in item["segments"])
    clip.update(
        timelineStart=position, sourceStart=0, sourceEnd=duration, duration=duration, speed=1
    )
    clip["keyframes"] = project_keyframes(item)
    return clip


def spec(clip, start, end):
    item = read(clip)
    if not item:
        return None
    original = copy.deepcopy(item["original"])
    for key in (
        "overlayX",
        "overlayY",
        "overlayScale",
        "overlayOpacity",
        "overlayRotation",
        "overlayAnimation",
        "warp",
    ):
        if key in clip:
            original[key] = copy.deepcopy(clip[key])
    return dict(
        original=original,
        start=item["displayStart"],
        end=item["displayEnd"],
        segments=copy.deepcopy(item["segments"]),
        targetStart=start,
        targetEnd=end,
    )


def clock(window, local):
    expression = local
    for lo, hi in reversed(
        [(sum(b - a for a, b in window["segments"][:i]), i) for i in range(len(window["segments"]))]
    ):
        a, b = window["segments"][hi]
        value = f"(({local})-{lo:.17g}+{a:.17g})"
        expression = f"if(lt(({local}),{lo + b - a:.17g}),{value},{expression})"
    return expression


def sample(filters, label, window, prefix, *, absolute=False):
    segments = window["segments"]
    ports = [prefix + str(i) for i in range(len(segments))]
    if len(ports) > 1:
        filters.append(f"[{label}]split={len(ports)}" + "".join(f"[{p}]" for p in ports))
    else:
        ports = [label]
    outputs = []
    for i, ((a, b), port) in enumerate(zip(segments, ports, strict=True)):
        out = prefix + "trim" + str(i)
        offset = window["start"] if absolute else 0
        filters.append(
            f"[{port}]trim=start={offset + a:.17g}:end={offset + b:.17g},setpts=PTS-STARTPTS[{out}]"
        )
        outputs.append(out)
    if len(outputs) == 1:
        return outputs[0]
    out = prefix + "concat"
    filters.append("".join(f"[{p}]" for p in outputs) + f"concat=n={len(outputs)}:v=1:a=0[{out}]")
    return out


def source_time(window, seconds):
    position = 0
    for i, (a, b) in enumerate(window["segments"]):
        if seconds < position + b - a - 1e-9 or i == len(window["segments"]) - 1:
            return a + max(0, min(b - a, seconds - position))
        position += b - a
    return 0


def project_keyframes(window):
    from .keyframes import slice_keyframes, normalize_keyframes

    curves = window["original"].get("keyframes") or {}
    result = {}
    position = 0
    for i, (a, b) in enumerate(window["segments"]):
        sliced = slice_keyframes(curves, a, b)
        for prop, points in sliced.items():
            dest = result.setdefault(prop, [])
            for point in points:
                point = copy.deepcopy(point)
                point["t"] += position
                if i < len(window["segments"]) - 1 and abs(point["t"] - (position + b - a)) < 1e-8:
                    point["t"] = max(position, point["t"] - 1e-6)
                dest.append(point)
        position += b - a
    return normalize_keyframes(result)


def edit_keyframes(existing, incoming):
    """Lift UI-local point changes into the retained original visual clock."""
    from .keyframes import normalize_keyframes

    item = copy.deepcopy(read(existing))
    old = normalize_keyframes(existing.get("keyframes"))
    new = normalize_keyframes(incoming)
    original = normalize_keyframes(item["original"].get("keyframes"))
    for prop in set(old) | set(new):
        old_points = old.get(prop, [])
        new_points = new.get(prop, [])
        removed = [p for p in old_points if p not in new_points]
        added = [p for p in new_points if p not in old_points]
        points = copy.deepcopy(original.get(prop, []))
        if not new_points:
            original.pop(prop, None)
            continue
        for point in removed:
            time = source_time(item, point["t"])
            points = [p for p in points if abs(p["t"] - time) > 1e-5]
        for point in added:
            lifted = copy.deepcopy(point)
            lifted["t"] = source_time(item, point["t"])
            points = [p for p in points if abs(p["t"] - lifted["t"]) > 1e-5]
            points.append(lifted)
        original[prop] = points
    item["original"]["keyframes"] = normalize_keyframes(original)
    return item
