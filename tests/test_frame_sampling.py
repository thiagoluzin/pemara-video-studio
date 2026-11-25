"""Contrato de amostras observadas, dominio e EOF explicito."""
from fractions import Fraction

import pytest

from editor_core.frame_sampling import FrameSampleMap
from editor_core.temporal_map import ClipTimeMap


def test_reverse_sample_does_not_change_edit_boundary_or_source_inverse():
    clip = {"sourceStart": 5, "sourceEnd": 7, "duration": 2, "reverse": True}
    sample = FrameSampleMap.from_clip(clip, [Fraction(i, 20) for i in range(160)],
                                     source_time_base=Fraction(1, 1000), output_fps=20)
    edge = ClipTimeMap.from_clip(clip)
    assert edge.source_at(0) == 7
    assert sample.source_at(0) == 6.95
    assert edge.source_at(1.95) == 5.05
    assert sample.source_at(Fraction(39, 20)) == 5
    assert edge.output_at(5) == 2
    with pytest.raises(ValueError, match="fora da saida"):
        sample.source_at(2)


def test_freeze_can_hold_last_observed_frame_without_inventing_next_frame():
    clip = {"sourceStart": 1, "sourceEnd": 3, "duration": 2, "freeze": True}
    sample = FrameSampleMap.from_clip(clip, [1], source_time_base=.001, output_fps=20)
    assert sample.source_at(1.99) == 1


@pytest.mark.parametrize("speed,output_duration,last_source", [(.5, 4, 1.95), (2, 1, 1.9)])
def test_constant_speed_domain_uses_output_duration(speed, output_duration, last_source):
    sample = FrameSampleMap.from_clip({"duration": 2, "speed": speed},
        [Fraction(i, 20) for i in range(40)], source_time_base=.001, output_fps=20)
    assert sample.output_duration == output_duration
    assert sample.source_at(output_duration - .001) == last_source
    with pytest.raises(ValueError, match="fora da saida"):
        sample.source_at(output_duration)


@pytest.mark.parametrize("changes,pts,kwargs", [
    ({}, [0, 0], {}), ({}, [.1, 0], {}), ({"duration": 0}, [0], {}),
    ({"sourceStart": 5}, [0, 1], {}), ({"timeInterpolation": "optical_flow"}, [0, .1], {}),
    ({}, [0, .1], {"source_time_base": 0}), ({}, [0, .1], {"output_fps": 0})])
def test_invalid_or_interpolated_source_is_not_claimed_as_one_frame(changes, pts, kwargs):
    with pytest.raises(ValueError):
        FrameSampleMap.from_clip({"duration": 1, **changes}, pts,
            **{"source_time_base": .001, "output_fps": 20, **kwargs})
