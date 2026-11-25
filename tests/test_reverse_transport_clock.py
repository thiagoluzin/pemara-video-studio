"""Reverse shuttle follows elapsed time, independently of timer partitioning."""
import pytest

from tests.test_player import _preparado, _clipe, _tracks


@pytest.mark.parametrize('fps', [24, 25, 30, 60])
@pytest.mark.parametrize('rate', [1, 2, 4])
def test_reverse_rate_does_not_accumulate_frame_rounding_error(fps, rate):
    ctl, _ = _preparado(_clipe('longvideo', 0, 10))
    ctl._audio.setVolume(0)
    ctl.setSequence(_tracks(_clipe('longvideo', 0, 10)), 10, fps)
    ctl._composed_meta = {'fps': fps}
    ctl._seq_time = 8
    try:
        for _ in range({1: 1, 2: 2, 4: 3}[rate]):
            assert ctl.jklReverse()
        step = ctl._tick.interval() / 1000
        for _ in range(40):
            ctl._advance_reverse(step)
        expected = 8 - 40 * step * rate
        assert abs(ctl.sequenceTime - expected) <= 1 / fps + 1e-6
    finally:
        ctl.pauseSequence()


def test_reverse_zero_elapsed_does_not_advance_a_frame():
    ctl, _ = _preparado(_clipe('longvideo', 0, 10))
    ctl._audio.setVolume(0)
    ctl._seq_time = 8
    try:
        assert ctl.jklReverse()
        ctl._advance_reverse(0)
        assert ctl.sequenceTime == 8
    finally:
        ctl.pauseSequence()


def test_seek_during_reverse_reanchors_clock_and_pause_resets_it():
    ctl, _ = _preparado(_clipe('longvideo', 0, 10))
    ctl._audio.setVolume(0)
    ctl.seekSequence(8)
    try:
        assert ctl.jklReverse()
        ctl._advance_reverse(.014)
        ctl.seekSequence(4)
        ctl._advance_reverse(.1)
        assert ctl.sequenceTime == pytest.approx(3.9)
        ctl.pauseSequence()
        ctl.seekSequence(6)
        assert ctl.jklReverse()
        ctl._advance_reverse(.2)
        assert ctl.sequenceTime == pytest.approx(5.8)
        ctl.pauseSequence()
        assert ctl.jklForward() and ctl.transportLabel == '1×'
    finally:
        ctl.pauseSequence()
