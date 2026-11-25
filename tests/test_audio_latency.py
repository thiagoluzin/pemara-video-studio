"""Impulse positions prove that limiter lookahead does not shift A/V sync."""
import shutil
import subprocess

import numpy as np
import pytest

from editor_core.audio_registry import build_audio_effect
from editor_core.render_graph import build_submix_graph, mix_audio
from editor_core.submix import MASTER, normalize_submixes


@pytest.mark.ffmpeg
@pytest.mark.parametrize("mode", ["single", "mix", "master", "effect", "stacked"])
def test_limiters_preserve_impulse_sample_positions(mode):
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("FFmpeg ausente")
    source = np.zeros((48000, 2), dtype="<f4")
    positions = np.array([0, 4800, 24000, 47999])
    source[positions, :] = .25
    if mode == "single":
        graph = mix_audio(["0:a"])
    elif mode == "mix":
        graph = ["[0:a]asplit=2[a][b]", *mix_audio(["a", "b"])]
    elif mode == "master":
        graph, label = build_submix_graph([("0:a", MASTER)], normalize_submixes([]))
        graph = [*graph, f"[{label}]anull[aout]"]
    else:
        effect = build_audio_effect("limiter", {"ataque": 20})
        graph = [f"[0:a]{effect}[aout]"] if mode == "effect" else [f"[0:a]{effect}[limited]", *mix_audio(["limited"])]
    result = subprocess.run([ff, "-v", "error", "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
                             "-filter_complex", ";".join(graph), "-map", "[aout]", "-f", "f32le", "pipe:1"],
                            input=source.tobytes(), capture_output=True, timeout=20)
    assert result.returncode == 0 and not result.stderr, result.stderr
    actual = np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 2)
    assert actual.shape == source.shape
    for channel in (0, 1):
        np.testing.assert_array_equal(np.flatnonzero(np.abs(actual[:, channel]) > .1), positions)
