"""Fragments partition the original sample lattice and retain separate edits."""
import copy
import pytest

from editor_core.common import EditorSuiteError
from editor_core.video_sampling import ensure_sampling_window, sampling_window
from editor_core.timeline import TimelineMixin
from editor_core.render_graph import build_video_graph
from tests.test_sequences import suite as shared_suite

suite=shared_suite


def clip():
    return dict(track='video',sourceStart=0,sourceEnd=1,duration=1,speed=1,
                timelineStart=0,assetId='source',effects=[{'type':'brightness','value':.1}])


@pytest.mark.parametrize('fps', [24,30,30000/1001])
def test_fractional_fragments_partition_the_original_frame_ordinals(fps):
    original=clip();ensure_sampling_window(original)
    head,tail=copy.deepcopy(original),copy.deepcopy(original)
    TimelineMixin._trim_source_window(None,head,0,.816666)
    TimelineMixin._trim_source_window(None,tail,.816666,1)
    a,b=sampling_window(head),sampling_window(tail)
    first,end,_=a.frame_bounds(fps);start,last,offset=b.frame_bounds(fps)
    assert first==0 and end==start and last is None
    assert start==25 if fps==30 else start==20 if fps==24 else start==25
    assert offset==pytest.approx(start/fps-.816666)
    assert 'effects' not in a.timing and 'clips' not in a.timing


def test_repeated_cut_composes_windows_instead_of_resetting_the_source_clock():
    item=clip();ensure_sampling_window(item)
    TimelineMixin._trim_source_window(None,item,.25,.95)
    TimelineMixin._trim_source_window(None,item,.1,.5)
    window=sampling_window(item)
    assert window.start==pytest.approx(.35) and window.end==pytest.approx(.75)
    assert window.timing['sourceStart']==0 and window.timing['sourceEnd']==1
    assert window.frame_bounds(30)[:2]==(11,23)


def test_independent_effect_edit_keeps_original_sampling_and_uses_its_own_chain():
    item=clip();ensure_sampling_window(item)
    TimelineMixin._trim_source_window(None,item,.816666,1)
    item['effects']=[{'type':'brightness','value':.25}]
    graph,_,_=build_video_graph([dict(item,input=0,kind='video')],320,240,30)
    text=';'.join(graph)
    assert 'trim=start=0.000000:duration=1.000000' in text
    assert 'trim=start_frame=25' in text
    assert 'brightness=0.250000' in text
    assert 'concat=n=2' not in text  # no hidden merge with another member


def test_current_timing_must_match_the_saved_sampling_map():
    item=clip();ensure_sampling_window(item)
    item['sourceStart']=.1;item['duration']=.9
    with pytest.raises(EditorSuiteError) as error:sampling_window(item)
    assert error.value.code=='FRAME_SAMPLING_WINDOW_INVALID'


def test_transform_curves_evaluate_the_actual_sample_offset_after_fractional_cut():
    item=clip();ensure_sampling_window(item)
    TimelineMixin._trim_source_window(None,item,.816666,1)
    item['keyframes']={'x':[{'t':0,'v':0},{'t':1,'v':.1}]}
    graph,_,_=build_video_graph([dict(item,input=0,kind='video')],320,240,30)
    assert '(T+0.016667' in ';'.join(graph)


def test_static_edit_preserves_the_lattice_and_explicit_retiming_replaces_it(suite):
    from tests.test_composition_view_edits import fixture
    from editor_suite import ClipPatch
    pid,timeline,cid=fixture(suite)
    try:
        model=timeline.compositionMemberViews(cid)
        row=next(v for v in model['views'] if v['clipId']==cid)
        assert timeline.splitCompositionView(cid,row['viewId'],.5,model['contextToken'])
        p=suite._load_project(pid);head=next(c for c in p['clips'] if c['clipId']==cid)
        window=copy.deepcopy(head['frameSamplingWindow'])
        p=suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],effects=[{'type':'brightness','value':.2}]))
        assert next(c for c in p['clips'] if c['clipId']==cid)['frameSamplingWindow']==window
        p=suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],speed=2))
        assert 'frameSamplingWindow' not in next(c for c in p['clips'] if c['clipId']==cid)
    finally:timeline.deleteLater()


@pytest.mark.parametrize('kind', ['hold','hold-next','linear','bezier','ease-in','ease-out',
    'ease-in-out','auto-bezier','continuous-bezier'])
def test_sliced_curve_keeps_the_same_values_at_actual_output_samples(kind):
    from editor_core.keyframes import normalize_keyframes,slice_keyframes,value_at
    points=normalize_keyframes({'x':[{'t':0,'v':.02,'type':kind,'out':.03},
        {'t':.9,'v':.2,'type':kind,'in':-.02,'out':-.04},
        {'t':2.6,'v':.1,'in':.01}]})['x']
    cut=.816666
    sliced=normalize_keyframes(slice_keyframes({'x':points},cut,2.6))['x']
    for frame in range(49,156):
        t=frame/60
        if t<cut:continue
        assert value_at(sliced,t-cut)==pytest.approx(value_at(points,t),abs=1e-12)


def test_curve_normalization_does_not_round_away_fractional_cut_values():
    from editor_core.keyframes import normalize_keyframes
    point=normalize_keyframes({'x':[{'t':1/3,'v':.08166659999999998}]})['x'][0]
    assert point['t']==1/3 and point['v']==.08166659999999998
