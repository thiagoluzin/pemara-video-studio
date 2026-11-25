"""Volume graph snap and precision use the selected member's own clock."""
import pytest
from tests.test_source_action_scope import suite as shared_suite,seed as visual_seed
suite=shared_suite


def seed(suite):
    pid,t,ids=visual_seed(suite)
    p=suite._load_project(pid)
    for asset in p['assets']:asset['hasAudio']=True
    suite._save_project(p);t.refresh();t.selectClip(ids[0]);t.setProperty('keyframeProp','volume')
    assert t.property('keyframeProp')=='volume'
    return pid,t,ids


@pytest.mark.parametrize('reverse,root,local',[(False,.5,1),(True,2,1.5)])
def test_source_volume_snaps_to_playhead_in_local_graph_time(suite,reverse,root,local):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['reverse']=reverse;suite._save_project(p)
        t.refresh();t.selectClip(ids[0]);t.setProperty('keyframeProp','volume');t.setFrameAccuracy(False)
        t._keyframe_graph_scale=1000;t.setPlayhead(root)
        assert t.keyframeTime()==pytest.approx(local)
        assert t._keyframe_time_resolved(local+.005)==pytest.approx(local,abs=1e-12)
        assert t.snapIndicatorVisible and t.snapIndicatorTime==pytest.approx(root)
    finally:t.deleteLater()


def test_source_volume_quantizes_to_own_fps_without_microsecond_rounding(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['sequence']['settings']['fps']=60;suite._save_project(p)
        t.refresh();t.selectClip(ids[0]);t.setProperty('keyframeProp','volume');t.setFrameAccuracy(True);t.setSnapEnabled(False)
        assert t._keyframe_time_resolved(.025)==1/60
    finally:t.deleteLater()


def test_free_time_keyframe_keeps_authored_precision(suite):
    pid,t,ids=seed(suite)
    try:
        t.selectClip(ids[0]);t.setProperty('keyframeProp','volume');t.setFrameAccuracy(False);t.setSnapEnabled(False)
        exact=.123456789012345
        assert t._keyframe_time_resolved(exact)==exact
    finally:t.deleteLater()


def test_graph_click_keeps_fractional_frame_time():
    from editor_core.keyframe_editor import graph_point_to_keyframe
    assert graph_point_to_keyframe(47,60,90,120,3,'volume')['t']==47/30


def test_graph_hold_sample_and_duration_keep_exact_key_time():
    from editor_core.keyframe_editor import graph_data
    at=47/30
    data=graph_data({'track':'video','duration':at,'outputDuration':at,'keyframes':{'volume':[{'t':0,'v':1,'type':'hold'},{'t':at,'v':.25}]}},'volume')
    assert data['duracao']==at
    assert any(p['t']==at and p['v']==.25 for p in data['curva'])


def test_local_key_snap_reports_its_visible_root_occurrence(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['clips'][0]['keyframes']={'volume':[{'t':1.2,'v':.5}]};suite._save_project(p)
        t.refresh();t.selectClip(ids[0]);t.setProperty('keyframeProp','volume');t.setFrameAccuracy(False);t._keyframe_graph_scale=1000;t.setPlayhead(.5)
        assert t._keyframe_time_resolved(1.205)==1.2
        assert t.snapIndicatorTime==pytest.approx(.7)
        assert t._keyframe_time_resolved(1.205,moving=1.2)==1.205
    finally:t.deleteLater()


def test_root_target_outside_visible_contributor_does_not_snap(suite):
    from editor_core.keyframe_snap import volume_snap_space
    from editor_core.snap_engine import SnapTarget
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);space=volume_snap_space(p,p['clips'][0],.5,[SnapTarget(100,'marker','outside')])
        assert not space.targets
    finally:t.deleteLater()
