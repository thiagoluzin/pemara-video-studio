"""Fase 3 — combinações restantes de relógio, FPS, rampa e efeito em aninhados.

Os casos puros exercitam a composição de mapas sem FFmpeg; um caso de vista
confere que efeitos não deslocam o relógio do membro na composição mapeada.
"""
import math

import pytest

from editor_core.composition_views import composition_view_model, composition_view_point
from editor_core.render_graph import clip_output_duration
from editor_core.temporal_map import ClipTimeMap, compose_segments
from editor_suite import ClipPatch
from tests import test_sequences as _sequences
from tests.test_composition_view_edits import fixture as nested_fixture

_suite = _sequences.suite


@pytest.fixture
def suite(_suite):
    return _suite

CLOCKS = {
    'forward': {},
    'reverse': {'reverse': True},
    'ramp': {'speedRamp': [{'t': 0, 'speed': 1}, {'t': .5, 'speed': 2}]},
    'ramp_reverse': {'reverse': True,
                     'speedRamp': [{'t': 0, 'speed': 1}, {'t': .5, 'speed': 2}]},
    'freeze': {'freeze': True},
}
FPS = [(20, 20), (20, 25), (30000 / 1001, 25), (24, 30000 / 1001)]
EFFECTS = {
    'none': {},
    'wipe': {'transitionIn': {'type': 'wipeleft', 'duration': .3}},
    'keyframe': {'keyframes': {'brightness': [{'t': 0, 'v': 0}, {'t': 1, 'v': .4}]}},
}


def _parent(clock):
    return {'sourceStart': .5, 'sourceEnd': 3.5, 'duration': 3,
            'timelineStart': 0, **CLOCKS[clock]}


def _child(effect, *, reverse=False, ramp=None, fps=20):
    return {'sourceStart': 0, 'sourceEnd': 4, 'duration': 4, 'timelineStart': 0,
            'fps': fps, 'reverse': reverse, 'speedRamp': ramp, **EFFECTS[effect]}


@pytest.mark.parametrize('clock', list(CLOCKS))
@pytest.mark.parametrize('fps_parent,fps_child', FPS)
@pytest.mark.parametrize('effect', list(EFFECTS))
def test_nested_clock_survives_fps_effect_and_ramp_without_shifting_source(
        clock, fps_parent, fps_child, effect):
    parent_clip = _parent(clock)
    child_clip = _child(effect)
    parent = ClipTimeMap.from_clip(parent_clip)
    child = ClipTimeMap.from_clip(child_clip)
    if not parent_clip.get('freeze'):
        assert parent.output_duration == clip_output_duration(parent_clip)
    composed = compose_segments(parent.segments, child.segments, member_start=0)
    assert composed

    # Efeitos (transição não-fade e keyframe) não podem alterar o relógio.
    assert child == ClipTimeMap.from_clip(_child('none'))

    if parent_clip.get('freeze'):
        assert len(composed) == 1 and composed[0].frozen
        sample = parent.segments[0].source_start
        assert composed[0].source_start == composed[0].source_end == sample
        return

    # Cobertura contínua do tempo de saída, em qualquer FPS de trabalho.
    assert composed[0].output_start == pytest.approx(0, abs=1e-9)
    assert composed[-1].output_end == pytest.approx(parent.output_duration, abs=1e-9)
    for left, right in zip(composed[:-1], composed[1:], strict=True):
        assert left.output_end == pytest.approx(right.output_start, abs=1e-9)
        assert left.output_start < left.output_end

    # Cada quadro de saída, no FPS do pai, aponta para um quadro válido da
    # fonte no FPS da filha. A ordem segue `reverse` da camada superior.
    source_frames = []
    for frame in range(math.ceil(parent.output_duration * fps_parent)):
        output = frame / fps_parent
        if output >= parent.output_duration - 1e-9:
            continue
        containing = next((s for s in composed
                           if s.output_start - 1e-9 <= output < s.output_end - 1e-9), None)
        assert containing is not None
        ratio = ((output - containing.output_start) /
                 (containing.output_end - containing.output_start))
        source = (containing.source_start +
                  ratio * (containing.source_end - containing.source_start))
        assert 0 <= source <= 4
        ordinal = round(source * fps_child)
        assert 0 <= ordinal <= round(4 * fps_child)
        source_frames.append(ordinal)
    if len(source_frames) > 1 and clock in ('reverse', 'ramp_reverse'):
        assert source_frames[0] >= source_frames[-1]
    else:
        assert source_frames[0] <= source_frames[-1]


@pytest.mark.parametrize('child_reverse', [False, True])
@pytest.mark.parametrize('child_ramp', [None, [{'t': 0, 'speed': .5}, {'t': .5, 'speed': 1.5}]])
def test_parent_ramp_and_child_ramp_compose_without_losing_knots(child_reverse, child_ramp):
    parent_clip = _parent('ramp_reverse')
    child_clip = _child('keyframe', reverse=child_reverse, ramp=child_ramp)
    composed = compose_segments(ClipTimeMap.from_clip(parent_clip).segments,
                                ClipTimeMap.from_clip(child_clip).segments, member_start=0)
    # A quebra da rampa do pai em .5 s de saída sobrevive à rampa da filha.
    edges = sorted({round(s.output_start, 9) for s in composed} |
                   {round(s.output_end, 9) for s in composed})
    assert .5 in edges
    assert all(s.output_start < s.output_end for s in composed)


def test_vfr_ordinals_map_to_monotonic_source_timestamps():
    """VFR 30 com setpts=(N+floor(N/3))/30: quadros não compartilham timestamp."""
    stamps = [(n + math.floor(n / 3)) / 30 for n in range(90)]
    assert all(a < b for a, b in zip(stamps[:-1], stamps[1:], strict=True))
    parent = ClipTimeMap.from_clip(_parent('ramp'))
    child = ClipTimeMap.from_clip(_child('wipe'))
    composed = compose_segments(parent.segments, child.segments, member_start=0)
    assert composed
    for segment in composed:
        lo, hi = sorted((segment.source_start, segment.source_end))
        assert stamps[0] - 1e-9 <= lo <= hi <= stamps[-1] + 1e-9


@pytest.mark.parametrize('effect', ['wipe', 'keyframe'])
def test_nested_view_keeps_member_clock_with_nonfade_transition_and_child_keyframe(suite, effect):
    pid, timeline, cid = nested_fixture(suite, 'ramp')
    try:
        before = suite._load_project(pid)
        group_id = before['compositionGroups'][0]['groupId']
        windows_before = [(v['timelineStart'], v['timelineEnd'])
                          for v in composition_view_model(before, group_id)['views']]
        # Transição de entrada exige antecessor na faixa; o segundo membro
        # aninhado é que tem vizinho dentro da composição.
        target = (max((c for c in before['clips'] if c.get('compositionGroupIds')),
                      key=lambda c: c.get('timelineStart', 0))['clipId']
                  if effect == 'wipe' else cid)
        suite.patch_clip(pid, target, ClipPatch(
            expectedRevision=suite.get_project(pid)['revision'], **EFFECTS[effect]))
        current = suite._load_project(pid)
        member = next(c for c in current['clips'] if c['clipId'] == target)
        model = composition_view_model(current, group_id)
        if effect == 'keyframe':
            assert [(v['timelineStart'], v['timelineEnd']) for v in model['views']] == windows_before
        else:
            # Uma transição não-fade também consome sobreposição: a janela
            # visível começa antes, mas o fim do programa não se move.
            assert model['timelineEnd'] == composition_view_model(before, group_id)['timelineEnd']
        clock = ClipTimeMap.from_clip(member)
        rows = [v for v in model['views'] if v['clipId'] == target]
        assert rows
        for view in rows:
            at = (view['timelineStart'] + view['timelineEnd']) / 2
            point = composition_view_point(current, group_id, view['viewId'], at,
                                           model['contextToken'])
            assert point['sourceTime'] == pytest.approx(
                clock.source_at(point['memberOutputTime']), abs=1e-7)
    finally:
        timeline.deleteLater()
