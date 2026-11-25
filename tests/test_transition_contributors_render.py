"""Contribuicao temporal: endpoints e pixels de FFmpeg real, nao so o meio."""
from fractions import Fraction
import json
import os
from pathlib import Path

import numpy as np
import pytest

from app.bootstrap import resolve_ffmpeg
from editor_core.render_graph import build_video_graph
from tests.test_group_composition import run


def fade_pixels(easing, alignment="end", *, fields=None):
    transition = {"type": "cross_dissolve", "duration": .4, "alignment": alignment,
                  "easing": easing, **(fields or {})}
    specs = [{"input": 0, "kind": "video", "sourceStart": 0, "duration": 1},
             {"input": 1, "kind": "video", "sourceStart": 0, "duration": 1,
              "transitionIn": transition}]
    filters, label, duration = build_video_graph(specs, 32, 32, 20)
    raw = run([resolve_ffmpeg(), "-v", "error", "-filter_complex_threads", "1",
               "-f", "lavfi", "-i", "nullsrc=s=32x32:r=20:d=1,geq=lum=16:cb=128:cr=128",
               "-f", "lavfi", "-i", "nullsrc=s=32x32:r=20:d=1,geq=lum=200:cb=128:cr=128",
               "-filter_complex", ";".join(filters), "-map", f"[{label}]", "-an",
               "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"])
    return np.frombuffer(raw, np.uint8).reshape(-1, 32 * 32 * 3 // 2), transition, duration


@pytest.mark.ffmpeg
@pytest.mark.parametrize("easing", ["linear", "ease_in", "ease_out", "ease_in_out", "ease_out_in", "hold"])
def test_fade_is_forward_monotonic_and_preserves_both_endpoints(easing):
    frames, transition, duration = fade_pixels(easing)
    levels = [int(frame[0]) for frame in frames]
    assert len(frames) == round(duration * 20) == 32
    assert levels[12] == 16, (easing, "inicio da transicao deve preservar A", levels)
    assert levels[20] == 200, (easing, "fim da transicao deve preservar B", levels)
    assert all(a <= b for a, b in zip(levels, levels[1:], strict=False)), (easing, levels)
    assert all(np.all(frame[:1024] == frame[0]) for frame in frames)
    assert set(levels).issubset(range(16, 201)), (easing, levels)
    if easing == "hold":
        assert levels[:20] == [16] * 20
    else:
        golden_quarter = {"linear": Fraction(1, 4), "ease_in": Fraction(1, 16),
                          "ease_out": Fraction(7, 16), "ease_in_out": Fraction(1, 8),
                          "ease_out_in": Fraction(3, 8)}[easing]
        assert abs(levels[14] - float(16 + 184 * golden_quarter)) <= 1
    target = os.environ.get("PVS_CONTRIBUTOR_EVIDENCE")
    if target:
        directory = Path(target)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"fade-{easing}.json").write_text(json.dumps(
            {"transition": transition, "levels": levels, "duration": duration,
             "frames": len(frames), "expected_endpoints": [16, 200]}, indent=2), encoding="utf-8")
