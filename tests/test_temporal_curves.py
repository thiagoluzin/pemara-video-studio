"""Temporal tools share output/source clocks and preserve local animation shapes."""
import pytest
from tests.test_timeline_edicao import ctl as shared_ctl, _video
from editor_suite import ClipCreate, ClipPatch, ClipRoll, ClipSlide, ClipExtend, ClipSlip, ClipRateStretch, SequenceNest, EditorSuiteError
from editor_core.keyframes import value_at
from editor_core.temporal_map import ClipTimeMap

ctl = shared_ctl
CURVES = {key: [{'t': 0, 'v': .2, 'type': 'linear'}, {'t': 2, 'v': .8, 'type': 'linear'}]
          for key in ('volume',)}


def seed(ctl, nested=False, count=2):
    suite, controller, pid = ctl
    aid = _video(suite, pid, 'curves', 10)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=aid, sourceStart=2, sourceEnd=6))
    sequence = None
    if nested:
        p = suite.nest_clips(pid, SequenceNest(expectedRevision=p['revision'], clipIds=[p['clips'][0]['clipId']]))
        sequence = p['clips'][0]['sequenceId']
    first = p['clips'][0]['clipId']
    p = suite.patch_clip(pid, first, ClipPatch(expectedRevision=p['revision'],
        sourceStart=1 if nested else 2, sourceEnd=3 if nested else 4, keyframes=CURVES))
    for i in range(1, count):
        previous = {c['clipId'] for c in p['clips']}
        p = suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video',
            assetId=aid if not nested else None, sequenceId=sequence,
            sourceStart=1 if nested else 2, sourceEnd=3 if nested else 4,
            timelineStart=i*2))
        created=next(c['clipId'] for c in p['clips'] if c['clipId'] not in previous)
        p=suite.patch_clip(pid,created,ClipPatch(expectedRevision=p['revision'],keyframes=CURVES))
    controller.refresh()
    return suite, controller, pid, p['clips']


@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('mode', ['roll','slide'])
def test_temporal_neighbor_slices_animation_and_audio_curve_from_new_head(ctl, nested, mode):
    suite, _, pid, clips = seed(ctl, nested, 2 if mode == 'roll' else 3)
    before = clips[-1]['keyframes']
    revision=suite.get_project(pid)['revision']
    if mode == 'roll':result=suite.roll_clip(pid,clips[0]['clipId'],ClipRoll(expectedRevision=revision,delta=.25))
    else:result=suite.slide_clip(pid,clips[1]['clipId'],ClipSlide(expectedRevision=revision,delta=.25))
    right = next(c for c in result['project']['clips'] if c['clipId'] == clips[-1]['clipId'])
    for key in CURVES:
        assert value_at(right['keyframes'][key], 0) == pytest.approx(value_at(before[key], .25))
        assert value_at(right['keyframes'][key], .5) == pytest.approx(value_at(before[key], .75))


def test_nested_slip_uses_the_child_duration_as_source_limit(ctl):
    suite, _, pid, clips = seed(ctl, True, 1)
    result = suite.slip_clip(pid, clips[0]['clipId'], ClipSlip(expectedRevision=suite.get_project(pid)['revision'], delta=.5))
    clip = result['project']['clips'][0]
    assert (clip['sourceStart'], clip['sourceEnd']) == (1.5, 3.5)
    assert clip['keyframes'] == clips[0]['keyframes']


def test_nested_extend_keeps_animation_clock_and_checks_child_handles(ctl):
    suite, _, pid, clips = seed(ctl, True, 1)
    result = suite.extend_clip(pid, clips[0]['clipId'], ClipExtend(expectedRevision=suite.get_project(pid)['revision'], edge='start', toSeconds=0))
    # Move the clip first so a valid head extension is available on the timeline.
    assert result['project']['clips'][0]['sourceStart'] == 1
    p = suite.patch_clip(pid, clips[0]['clipId'], ClipPatch(expectedRevision=result['project']['revision'], timelineStart=1))
    result = suite.extend_clip(pid, clips[0]['clipId'], ClipExtend(expectedRevision=p['revision'], edge='start', toSeconds=.5))
    clip = result['project']['clips'][0]
    assert clip['sourceStart'] == .5 and clip['timelineStart'] == .5
    assert value_at(clip['keyframes']['volume'], .75) == pytest.approx(.275)


def test_rate_stretch_scales_the_animation_clock_including_future_points(ctl):
    suite, _, pid, clips = seed(ctl, False, 1)
    curves = {'volume': [*CURVES['volume'], {'t': 3, 'v': .5, 'type': 'linear'}]}
    suite.patch_clip(pid, clips[0]['clipId'], ClipPatch(expectedRevision=suite.get_project(pid)['revision'], keyframes=curves))
    result = suite.rate_stretch(pid, clips[0]['clipId'], ClipRateStretch(expectedRevision=suite.get_project(pid)['revision'], targetDuration=4))
    clip = result['project']['clips'][0]
    assert value_at(clip['keyframes']['volume'], 2) == pytest.approx(.5)
    assert clip['keyframes']['volume'][-1]['t'] == 6


@pytest.mark.parametrize('mode', ['roll', 'rate_stretch'])
def test_overlay_animation_and_volume_use_the_same_temporal_clock(ctl, mode):
    suite, _, pid = ctl
    aid = _video(suite, pid, 'overlaycurve', 10)
    ids = []
    for at in [0, 2]:
        before = {c['clipId'] for c in suite.get_project(pid)['clips']}
        p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track='overlay', assetId=aid, sourceStart=2, sourceEnd=4, timelineStart=at))
        cid = next(c['clipId'] for c in p['clips'] if c['clipId'] not in before)
        curves = {'opacity': CURVES['volume'], 'volume': CURVES['volume']}
        suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'], keyframes=curves))
        ids.append(cid)
    revision = suite.get_project(pid)['revision']
    if mode == 'roll': p = suite.roll_clip(pid, ids[0], ClipRoll(expectedRevision=revision, delta=.25))['project']
    else: p = suite.rate_stretch(pid, ids[1], ClipRateStretch(expectedRevision=revision, targetDuration=4))['project']
    clip = next(c for c in p['clips'] if c['clipId'] == ids[1])
    for prop in ['opacity', 'volume']:
        assert value_at(clip['keyframes'][prop], 0 if mode=='roll' else 2) == pytest.approx(.275 if mode=='roll' else .5)


@pytest.mark.parametrize('reverse', [False, True])
def test_nested_variable_roll_uses_integrated_source_handles(ctl, reverse):
    suite, controller, pid, clips = seed(ctl, True)
    first = clips[0]['clipId']; second = clips[1]['clipId']
    p = suite.patch_clip(pid, first, ClipPatch(expectedRevision=suite.get_project(pid)['revision'],
        reverse=reverse, speedRamp=[{'t':0,'speed':1},{'t':1,'speed':2}]))
    mapping = ClipTimeMap.from_clip(next(c for c in p['clips'] if c['clipId'] == first))
    p = suite.patch_clip(pid, second, ClipPatch(expectedRevision=p['revision'], timelineStart=mapping.output_duration))
    controller.refresh();controller.selectClip(first)
    assert controller.temporalRefusalReason('roll') == ''
    p = suite.roll_clip(pid, first, ClipRoll(expectedRevision=p['revision'], delta=.25))['project']
    result = next(c for c in p['clips'] if c['clipId'] == first)
    changed = ClipTimeMap.from_clip(result)
    assert changed.output_duration == pytest.approx(mapping.output_duration+.25)
    for t in [0, .5, 1.25]: assert changed.source_at(t) == pytest.approx(mapping.source_at(t))


def test_rate_stretch_scales_variable_rates_and_knot_times_together(ctl):
    suite, controller, pid, clips = seed(ctl, True, 1)
    cid = clips[0]['clipId']
    p = suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],
        speedRamp=[{'t':0,'speed':1},{'t':1,'speed':2}],reverse=True))
    original=ClipTimeMap.from_clip(p['clips'][0]);controller.refresh();controller.selectClip(cid)
    assert controller.temporalRefusalReason('rate_stretch') == ''
    p = suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=p['revision'],targetDuration=3))['project']
    changed=ClipTimeMap.from_clip(p['clips'][0])
    assert changed.output_duration == pytest.approx(3)
    for t in [.25,.75,1.25]: assert changed.source_at(t*2)==pytest.approx(original.source_at(t))
    assert value_at(p['clips'][0]['keyframes']['volume'],2.5)==pytest.approx(.575)


def test_temporal_handle_and_speed_refusals_do_not_write(ctl):
    suite, _, pid, clips = seed(ctl, True, 1)
    before=suite._project_path(pid).read_bytes();revision=suite.get_project(pid)['revision'];cid=clips[0]['clipId']
    with pytest.raises(EditorSuiteError):suite.extend_clip(pid,cid,ClipExtend(expectedRevision=revision,edge='end',toSeconds=4))
    with pytest.raises(EditorSuiteError):suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=revision,targetDuration=.05))
    assert suite._project_path(pid).read_bytes()==before
