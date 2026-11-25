"""Audio and video share the precise constant-rate edit clock."""
import math

import pytest

from editor_core.render_graph import atempo_chain, build_audio_sources, build_video_graph


@pytest.mark.parametrize('rate', [.1, .7430558333333334, 1900/1899.999,
                                  1.783334/1.2, 3.9, 16])
def test_atempo_chain_preserves_requested_rate(rate):
    factors = [float(part.split('=')[1]) for part in atempo_chain(rate).split(',')]
    assert all(.5 <= factor <= 2 for factor in factors)
    assert math.prod(factors) == pytest.approx(rate, rel=1e-15)


def test_near_unity_audio_and_video_both_apply_rate():
    rate = 1900/1899.999
    spec = dict(input=0, kind='video', sourceStart=100, sourceEnd=2000,
                duration=1900, speed=rate)
    audio, _ = build_audio_sources([spec])
    video, _, _ = build_video_graph([spec], 320, 240, 30)
    assert f'atempo={rate:.17g}' in ';'.join(audio)
    assert f'setpts=(PTS-STARTPTS)/{rate:.17g}' in ';'.join(video)
