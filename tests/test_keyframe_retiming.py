"""Preservacao matematica de curvas ao cortar e inverter clipes."""
import pytest

from editor_core.keyframes import normalize_keyframes, slice_keyframes, value_at


@pytest.mark.parametrize("kind", ["linear", "hold", "bezier", "ease-in", "ease-out",
                                  "ease-in-out", "auto-bezier", "continuous-bezier"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("head,tail", [(.3, 2.7), (0, 3), (-.5, 3.5), (1, 2)])
def test_subcurve_preserves_values_after_normalization(kind, reverse, head, tail):
    original = normalize_keyframes({"opacity": [
        {"t": 0, "v": .2, "type": kind, "out": .1},
        {"t": 1, "v": .7, "type": kind, "in": -.1, "out": -.1},
        {"t": 2, "v": .4, "type": kind, "in": .1, "out": .1},
        {"t": 3, "v": .8, "type": "linear", "in": -.1},
    ]})
    result = normalize_keyframes(slice_keyframes(original, head, tail, rate=2, reverse=reverse))
    for i in range(101):
        t = (tail-head)*i/100
        reference_time = tail-t if reverse else head+t
        assert value_at(result["opacity"], t/2) == pytest.approx(
            value_at(original["opacity"], reference_time), abs=2e-6)


def test_middle_hold_keyframe_has_its_own_value():
    points = [{"t": 0, "v": .1, "type": "hold"},
              {"t": 1, "v": .8, "type": "hold"}, {"t": 2, "v": .2}]
    assert value_at(points, .999) == .1
    assert value_at(points, 1) == .8
    assert value_at(points, 1.001) == .8
