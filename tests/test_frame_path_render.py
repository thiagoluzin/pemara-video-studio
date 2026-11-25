"""Compara o caminho ordinal com pixels do grafo aninhado real, sem skips."""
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
from editor_core.frame_ordinals import FrameOrdinalIndex
from editor_core.frame_path_sampling import FilterClockIndex, SampleBoundary, SampledFramePath
from editor_core.frame_sampling import IndexedFrameSampleMap
from editor_core.group_composition import labels
from editor_core.render_graph import build_video_graph
from tests.test_group_composition import run


def observed_render(source, graph, label, target):
    result = subprocess.run([resolve_ffmpeg(), "-hide_banner", "-y", "-threads", "1",
                             "-i", str(source), "-filter_complex_threads", "1",
                             "-filter_complex", graph + f";[{label}]showinfo[observed]",
                             "-map", "[observed]", "-an", "-fps_mode", "passthrough",
                             "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(target)],
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    clocks = re.findall(rb"config in time_base: (\d+/\d+)", result.stderr)
    assert len(clocks) == 1
    return Fraction(clocks[0].decode())


@pytest.mark.ffmpeg
@pytest.mark.parametrize("depth,vfr,freeze_tail", [(2, False, True), (2, True, False),
                                                   (8, False, False), (8, True, False)])
def test_every_nested_output_frame_matches_original_ordinal(tmp_path, depth, vfr, freeze_tail):
    source = tmp_path / "original.nut"
    generator = "nullsrc=s=32x32:r=30:d=3,geq=lum='N+16':cb=128:cr=128"
    if vfr:
        generator += ",setpts=(N+floor(N/3))/(30*TB)"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", generator,
         "-fps_mode", "passthrough", "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(source)])
    source_raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-an",
                      "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"])
    source_pixels = np.frombuffer(source_raw, np.uint8).reshape(-1, 32 * 32 * 3 // 2)
    boundaries, graph_parts, previous_label = [], [], None
    records = []
    with ExitStack() as stack:
        original = stack.enter_context(FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index"))
        input_index = original
        for level in range(depth):
            if level == 0:
                spec, fps = {"sourceStart": .113, "duration": 1.704,
                             "reverse": True, "speed": .5}, 24
            elif freeze_tail:
                spec, fps = {"sourceStart": 3.4, "duration": .5, "freeze": True}, 20
            else:
                duration = min(1.5, float(input_index.pts_at(input_index.count - 1)) - .12)
                assert duration > .1
                spec, fps = {"sourceStart": .09, "duration": duration,
                             "reverse": level % 2 == 1}, (20 if level % 2 else 24)
                if level == 3:
                    spec["speedRamp"] = [{"t": 0, "speed": .5}, {"t": .35, "speed": 2}]
                if level == 4:
                    fps = float(Fraction(30000, 1001))
                if level == 5:
                    spec["speed"] = .5
            filters, label, _ = build_video_graph([{**spec, "input": 0, "kind": "video"}],
                                                  32, 32, fps, prefix=f"level{level}_")
            text = ";".join(filters)
            if previous_label:
                text = labels(text, lambda token, previous_label=previous_label:
                              previous_label if token == "0:v" else token)
            graph_parts.append(text)
            target = tmp_path / f"level{level}.nut"
            clock = observed_render(source, ";".join(graph_parts), label, target)
            observed = stack.enter_context(FrameOrdinalIndex.build(resolve_ffprobe(), target, tmp_path / "index"))
            output_index = FilterClockIndex(observed, clock)
            sampling = IndexedFrameSampleMap.from_clip(spec, input_index, output_fps=1 / clock)
            boundary = SampleBoundary(f"level{level}", sampling, output_index)
            boundaries.insert(0, boundary)
            path = SampledFramePath(boundaries)
            raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(target), "-an",
                       "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"])
            pixels = np.frombuffer(raw, np.uint8).reshape(-1, 32 * 32 * 3 // 2)
            assert len(pixels) == observed.count
            identities = []
            for ordinal, frame in enumerate(pixels):
                trace = path.resolve(ordinal)
                leaf = trace[-1]
                assert int(frame[0]) == leaf.source_ordinal + 16, (level, ordinal, trace)
                np.testing.assert_array_equal(frame, source_pixels[leaf.source_ordinal])
                assert leaf.source_pts == original.pts_at(leaf.source_ordinal)
                assert len(trace) == level + 1
                identities.append(leaf.source_ordinal)
            records.append({"level": level, "spec": spec, "filter_time_base": str(clock),
                            "mux_time_base": str(observed.time_base), "frames": observed.count,
                            "source_ordinals": identities})
            input_index, previous_label = output_index, label
        if freeze_tail:
            parent, child = boundaries
            selected = path.resolve(0)[0].source_ordinal
            point = child.output_index.pts_at(selected)
            assert point >= child.sampling.output_duration
            with pytest.raises(ValueError, match="fora"):
                child.sampling.source_ordinal_at(point)
            assert child.sampling.source_ordinal_for_observed_frame(selected, child.output_index) >= 0
            assert len(set(records[-1]["source_ordinals"])) == 1
        with pytest.raises(ValueError):
            path.resolve(-1)
        with pytest.raises(ValueError):
            path.resolve(input_index.count)
        evidence = os.environ.get("PVS_CASCADE_EVIDENCE")
        if evidence:
            directory = Path(evidence)
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"depth{depth}-vfr{vfr}-tail{freeze_tail}.json").write_text(
                json.dumps({"records": records, "skipped_frames": 0,
                            "scope": "single contributor sampling; native inline graph; synthetic SDR"}, indent=2),
                encoding="utf-8")


def test_disconnected_boundaries_are_rejected(tmp_path):
    from types import SimpleNamespace
    a = SimpleNamespace(source=tmp_path / "a", fingerprint=(1,), count=1, time_base=Fraction(1, 24))
    b = SimpleNamespace(source=tmp_path / "b", fingerprint=(2,), count=1, time_base=Fraction(1, 24))
    with pytest.raises(ValueError, match="mesmo stream"):
        SampledFramePath([SampleBoundary("parent", SimpleNamespace(index=a), b),
                          SampleBoundary("child", SimpleNamespace(index=a), b)])
