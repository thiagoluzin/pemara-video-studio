"""Contrato dos relogios de fonte/saida, incluindo inversa e freeze."""
import math

import pytest

from editor_core.temporal_map import ClipTimeMap, TemporalSegment, compose_segments
from editor_core.render_graph import clip_output_duration


@pytest.mark.parametrize("reverse", [False, True])
def test_variable_ramp_maps_both_directions_and_projected_intervals(reverse):
    clip = {"sourceStart": 10, "sourceEnd": 16, "duration": 6, "reverse": reverse,
            "speedRamp": [{"t": 0, "speed": 2}, {"t": 1, "speed": .5}, {"t": 3, "speed": 4}]}
    mapping = ClipTimeMap.from_clip(clip)
    assert mapping.output_duration == clip_output_duration(clip) == 3.75
    consumed = [(0, 0), (.5, 1), (1, 2), (2, 2.5), (3, 3), (3.5, 5), (3.75, 6)]
    for output, delta in consumed:
        source = 16-delta if reverse else 10+delta
        assert mapping.source_at(output) == source
        assert mapping.output_at(source) == pytest.approx(output)
    intervals = mapping.source_intervals(12, 15)
    expected = [(.5, 1, 15, 14), (1, 3, 14, 13), (3, 3.25, 13, 12)] if reverse else [
        (1, 3, 12, 13), (3, 3.5, 13, 15)]
    assert [(s.output_start, s.output_end, s.source_start, s.source_end) for s in intervals] == expected
    assert mapping.source_intervals(20, 30) == ()


@pytest.mark.parametrize("reverse", [False, True])
def test_handles_integrate_future_knots_and_keep_signed_source_mapping(reverse):
    mapping = ClipTimeMap.from_clip({"sourceStart": 10, "sourceEnd": 12, "duration": 2,
        "reverse": reverse, "speedRamp": [{"t": 0, "speed": 1}, {"t": 10, "speed": 2}]})
    assert mapping.source_at(-2, handles=True) == (14 if reverse else 8)
    assert mapping.source_at(12, handles=True) == (-2 if reverse else 24)
    for t in (-2, 12):
        with pytest.raises(ValueError, match="fora da saida"):
            mapping.source_at(t)


def test_freeze_contributor_is_half_open_interval_without_arbitrary_inverse():
    clip = {"sourceStart": 2.5, "sourceEnd": 6.5, "duration": 4, "speed": 16,
            "speedRamp": [{"t": 0, "speed": 2}, {"t": 1, "speed": 4}], "reverse": True, "freeze": True}
    mapping = ClipTimeMap.from_clip(clip)
    assert mapping.output_duration == clip_output_duration(clip) == 4
    assert all(mapping.source_at(t) == 2.5 for t in (0, 1, 3, 4))
    intervals = mapping.source_intervals(2.5, 3)
    assert len(intervals) == 1 and intervals[0].frozen
    assert (intervals[0].output_start, intervals[0].output_end) == (0, 4)
    assert mapping.source_intervals(0, 2.5) == ()
    with pytest.raises(ValueError, match="intervalo de saida"):
        mapping.output_at(2.5)


@pytest.mark.parametrize("speed", [.1, 1, 16])
@pytest.mark.parametrize("reverse", [False, True])
def test_extreme_uniform_rates_preserve_every_fractional_frame_boundary(speed, reverse):
    mapping = ClipTimeMap.from_clip({"sourceStart": 5, "sourceEnd": 8, "duration": 3,
                                    "speed": speed, "reverse": reverse})
    # Bordas exatas 30000/1001, sem quantizacao adiantada no mapa.
    for frame in range(math.ceil(mapping.output_duration*30000/1001)):
        output = frame*1001/30000
        source = (8-output*speed) if reverse else (5+output*speed)
        assert mapping.source_at(output) == pytest.approx(source, abs=1e-12)
        assert mapping.output_at(source) == pytest.approx(output, abs=1e-12)


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_invalid_moments_do_not_silently_turn_into_frame_zero(bad):
    mapping = ClipTimeMap.from_clip({"sourceStart": 0, "sourceEnd": 2, "duration": 2})
    for function in (mapping.source_at, mapping.output_at, mapping.consumed_at):
        with pytest.raises(ValueError):
            function(bad)


def test_inconsistent_source_window_is_rejected_before_projection():
    with pytest.raises(ValueError, match="divergentes"):
        ClipTimeMap.from_clip({"sourceStart": 1, "sourceEnd": 4, "duration": 2})


def test_two_reverses_compose_to_forward_source_with_ramp_and_member_position():
    parent = ClipTimeMap.from_clip({"sourceStart": 2, "sourceEnd": 6, "duration": 4,
        "reverse": True, "speedRamp": [{"t": 0, "speed": 2}, {"t": 1, "speed": 1}]})
    child = ClipTimeMap.from_clip({"sourceStart": 10, "sourceEnd": 14, "duration": 4, "reverse": True})
    result = compose_segments(parent.segments, child.segments, member_start=2)
    assert result == (TemporalSegment(0, 1, 10, 12), TemporalSegment(1, 3, 12, 14))


def test_parent_freeze_selects_correct_contributor_after_child_reverse():
    parent = ClipTimeMap.from_clip({"sourceStart": 3, "duration": 5, "freeze": True})
    child = ClipTimeMap.from_clip({"sourceStart": 10, "sourceEnd": 14, "duration": 4, "reverse": True})
    result = compose_segments(parent.segments, child.segments, member_start=2)
    assert result == (TemporalSegment(0, 5, 13, 13),)
    assert compose_segments(parent.segments, child.segments, member_start=4) == ()


def test_child_freeze_and_gap_survive_projection_without_invented_source_positions():
    parent = ClipTimeMap.from_clip({"sourceStart": 0, "sourceEnd": 10, "duration": 10, "speed": 2})
    child = ClipTimeMap.from_clip({"sourceStart": 20, "duration": 4, "freeze": True})
    assert compose_segments(parent.segments, child.segments, member_start=3) == (
        TemporalSegment(1.5, 3.5, 20, 20),)


def test_eight_nested_maps_keep_original_media_clock_and_all_intermediate_boundaries():
    result = (TemporalSegment(0, 256, 100, 356),)
    for level in range(8):
        duration = 256/(2**level)
        parent = ClipTimeMap.from_clip({"sourceStart": 0, "sourceEnd": duration,
            "duration": duration, "speed": 2, "reverse": True})
        result = compose_segments(parent.segments, result)
    assert result == (TemporalSegment(0, 1, 100, 356),)
