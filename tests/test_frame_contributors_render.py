"""Identidades/pesos de ambos os lados contra pixels do grafo inline real."""
from contextlib import ExitStack
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import subprocess

import numpy as np
import pytest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
from editor_core.frame_contributors import (SourceFrameStream, SampledFrameStream,
                                           HeldTailFrameStream, DissolveFrameStream)
from editor_core.frame_ordinals import FrameOrdinalIndex
from editor_core.frame_path_sampling import FilterClockIndex
from editor_core.frame_sampling import IndexedFrameSampleMap
from editor_core.group_composition import labels
from editor_core.render_graph import build_video_graph, clip_chain_timing, fmt
from tests.test_group_composition import run


def observe(inputs, graph, label, target, stack):
    args = [resolve_ffmpeg(), "-hide_banner", "-y", "-threads", "1"]
    for source in inputs:
        args.extend(["-i", str(source)])
    result = subprocess.run([*args, "-filter_complex_threads", "1", "-filter_complex",
                             graph + f";[{label}]showinfo[observed]", "-map", "[observed]", "-an",
                             "-fps_mode", "passthrough", "-c:v", "ffv1", "-pix_fmt", "yuv420p",
                             str(target)], capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    clocks = re.findall(rb"config in time_base: (\d+/\d+)", result.stderr)
    assert len(clocks) == 1
    index = stack.enter_context(FrameOrdinalIndex.build(resolve_ffprobe(), target, target.parent / "index"))
    return FilterClockIndex(index, Fraction(clocks[0].decode()))


def pixels(path):
    raw = run([resolve_ffmpeg(), "-v", "error", "-threads", "1", "-i", str(path), "-an",
               "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"])
    return np.frombuffer(raw, np.uint8).reshape(-1, 1536)


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    directory = tmp_path_factory.mktemp("contributor-originals")
    result = []
    for key, level in (("a", 16), ("b", 160)):
        target = directory / f"{key}.nut"
        run([resolve_ffmpeg(), "-v", "error", "-threads", "1", "-y", "-f", "lavfi", "-i",
             f"nullsrc=s=32x32:r=30:d=2,geq=lum='{level}+N':cb=128:cr=128",
             "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(target)])
        result.append(target)
    return result


@pytest.mark.ffmpeg
@pytest.mark.parametrize("fps", [20, float(Fraction(30000, 1001))])
@pytest.mark.parametrize("alignment", ["end", "center", "start"])
@pytest.mark.parametrize("easing", ["linear", "ease_in", "ease_out", "ease_in_out", "ease_out_in", "hold"])
def test_both_contributors_and_parent_freeze_match_native_frames(tmp_path, sources, alignment, easing, fps):
    original_pixels = {key: pixels(path) for key, path in zip(("a", "b"), sources, strict=True)}
    transition = {"type": "cross_dissolve", "duration": .4, "alignment": alignment, "easing": easing}
    a = {"input": 0, "kind": "video", "sourceStart": .113, "duration": 1, "reverse": True}
    b = {"input": 1, "kind": "video", "sourceStart": .09, "duration": 1, "transitionIn": transition}
    joins, _ = clip_chain_timing([a, b])
    offset, left_end = joins[1]
    with ExitStack() as stack:
        nodes = []
        for key, source, spec in zip(("a", "b"), sources, (a, b), strict=True):
            index = stack.enter_context(FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index"))
            filters, label, _ = build_video_graph([{**spec, "input": 0}], 32, 32, fps, prefix=key)
            output = observe([source], ";".join(filters), label, tmp_path / f"{key}.nut", stack)
            node = SampledFrameStream(key + "-sample", output,
                IndexedFrameSampleMap.from_clip(spec, index, output_fps=1 / output.time_base),
                SourceFrameStream(key, index))
            if key == "a" and left_end > 1:
                graph = ";".join(filters) + f";[{label}]tpad=stop_mode=clone:stop_duration={fmt(left_end - 1)}[held]"
                held = observe([source], graph, "held", tmp_path / "held.nut", stack)
                node = HeldTailFrameStream("a-held", held, node)
            nodes.append(node)
        filters, label, _ = build_video_graph([a, b], 32, 32, fps)
        graph = ";".join(filters)
        mixed = observe(sources, graph, label, tmp_path / "mixed.nut", stack)
        tree = DissolveFrameStream("dissolve", mixed, *nodes, transition,
                                  duration=.4, offset=offset, fps=fps)
        records = []

        def verify(node, output):
            native = pixels(output.source)
            assert len(native) == output.count
            contributions = []
            for ordinal, frame in enumerate(native):
                values = node.contributors_at(ordinal)
                assert values and abs(sum(c.weight for c in values) - 1) < 1e-12
                expected = sum(original_pixels[c.leaf_id][c.ordinal].astype(float) * c.weight for c in values)
                difference = float(np.abs(frame.astype(float) - expected).max())
                assert difference <= 1.01, (ordinal, values, difference)
                contributions.append(values)
            records.append({"frames": len(native), "two_source_frames": sum(len(v) == 2 for v in contributions),
                            "ordinals": [[{"leaf": c.leaf_id, "ordinal": c.ordinal,
                                           "pts": str(c.pts), "weight": c.weight, "path": c.path}
                                          for c in v] for v in contributions]})
            return contributions

        values = verify(tree, mixed)
        if easing != "hold":
            assert any(len(v) == 2 for v in values)
        # Congelar a imagem ja composta deve conservar ambos os contribuintes.
        parent = {"input": 0, "kind": "video", "sourceStart": offset + .15,
                  "duration": .5, "freeze": True}
        parent_filters, parent_label, _ = build_video_graph([parent], 32, 32, 24, prefix="parent")
        parent_graph = labels(";".join(parent_filters), lambda token: label if token == "0:v" else token)
        frozen = observe(sources, graph + ";" + parent_graph, parent_label, tmp_path / "frozen.nut", stack)
        frozen_tree = SampledFrameStream("parent-freeze", frozen,
            IndexedFrameSampleMap.from_clip(parent, mixed, output_fps=1 / frozen.time_base), tree)
        held_values = verify(frozen_tree, frozen)
        assert all(v == held_values[0] for v in held_values)
        if easing != "hold":
            assert len(held_values[0]) == 2
        with pytest.raises(ValueError):
            tree.contributors_at(mixed.count)
        with pytest.raises(ValueError, match="outros precisam"):
            DissolveFrameStream("unsupported", mixed, *nodes, {"type": "additive_dissolve", "duration": .4},
                                duration=.4, offset=offset, fps=fps)
        target = os.environ.get("PVS_CONTRIBUTOR_EVIDENCE")
        if target:
            directory = Path(target)
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"contributors-{alignment}-{easing}-fps{fps}.json").write_text(json.dumps({
                "transition": transition, "records": records, "filter_clock": str(mixed.time_base), "fps": fps,
                "scope": "two live original sources, native inline dissolve and parent freeze; pixel quantization <= 1.01"},
                indent=2), encoding="utf-8")
