"""Projected fragments keep canonical editing data separate and gestures use root time."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('mode',['forward','reverse','ramp','freeze'])
def test_display_uses_real_fragment_intervals_and_context_without_changing_canonical_tracks(suite,mode):
    pid,timeline,cid=fixture(suite,mode)
    try:
        canonical=copy.deepcopy(timeline.tracks);before=suite._project_path(pid).read_bytes()
        model=timeline.compositionMemberViews(cid);visible=[c for t in timeline.displayTracks for c in t['clips']]
        assert {(c['clipId'],c['compositionViewId'],c['timelineStart'],c['timelineEnd']) for c in visible}=={
            (r['clipId'],r['viewId'],r['timelineStart'],r['timelineEnd']) for r in model['views']}
        assert all(c['compositionViewToken']==model['contextToken'] for c in visible)
        assert timeline.tracks==canonical and suite._project_path(pid).read_bytes()==before
        if mode=='reverse':
            raw=sorted(suite._load_project(pid)['clips'],key=lambda c:c['timelineStart'])
            assert max(c['displayZ'] for c in visible if c['clipId']==raw[1]['clipId'])>max(c['displayZ'] for c in visible if c['clipId']==raw[0]['clipId'])
    finally:timeline.deleteLater()


@pytest.mark.parametrize('mode,anchor,delta,expected',[('forward',2,.2,2.2),('reverse',.75,.2,1.8),('ramp',1.25,.2,2.4)])
def test_root_move_gesture_preserves_source_and_parent_with_one_history(suite,mode,anchor,delta,expected):
    pid,timeline,_=fixture(suite,mode)
    try:
        p=suite._load_project(pid);cid=max(p['clips'],key=lambda c:c['timelineStart'])['clipId'];timeline.selectClip(cid);timeline.setSnapEnabled(False)
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid and r['timelineStart']<=anchor<=r['timelineEnd'])
        before=suite._project_path(pid).read_bytes()
        assert timeline.compositionDragBegin(cid,row['viewId'],model['contextToken'],'move',anchor)
        timeline.dragTo(row['timelineStart']+delta,'move')
        assert suite._project_path(pid).read_bytes()==before
        assert timeline.dragCommit()
        after=suite._load_project(pid);moved=next(c for c in after['clips'] if c['clipId']==cid)
        assert moved['timelineStart']==pytest.approx(expected)
        old=next(c for c in p['clips'] if c['clipId']==cid)
        assert {k:v for k,v in moved.items() if k!='timelineStart'}=={k:v for k,v in old.items() if k!='timelineStart'}
        assert after['compositionGroups']==p['compositionGroups'] and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==p['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['cancel','stale','locked','noop'])
def test_projected_gesture_refusals_and_noop_do_not_write(suite,reason):
    pid,timeline,_=fixture(suite,'forward')
    try:
        p=suite._load_project(pid);cid=p['clips'][0]['clipId'];timeline.selectClip(cid);timeline.setSnapEnabled(False)
        if reason=='locked':
            p['clips'][0]['locked']=True;suite._save_project(p);timeline.refresh()
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
        ok=timeline.compositionDragBegin(cid,row['viewId'],model['contextToken'],'move',.5)
        if reason=='locked':assert not ok
        else:
            assert ok
            if reason=='stale':p=suite._load_project(pid);p['name']='external';suite._save_project(p)
            if reason=='cancel':timeline.dragCancel()
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        if ok:
            timeline.dragTo(row['timelineStart'] if reason=='noop' else row['timelineStart']+.2,'move')
            accepted=timeline.dragCommit()
            assert accepted==(reason=='noop')
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


def test_drag_keeps_the_grabbed_point_under_the_pointer_when_crossing_a_parent_knot(suite):
    from editor_core.composition_views import composition_member_clock_point,composition_member_root_time,resolve_composition_view
    pid,timeline,cid=fixture(suite,'ramp')
    try:
        p=suite._load_project(pid);m=timeline.compositionMemberViews(cid);row=m['views'][0]
        v=resolve_composition_view(p,m['groupId'],row['viewId'],m['contextToken'])
        anchor=composition_member_clock_point(p,v,.25)['memberOutputTime']
        timeline.selectClip(cid);timeline.setSnapEnabled(False)
        assert timeline.compositionDragBegin(cid,row['viewId'],m['contextToken'],'move',.25)
        timeline.dragTo(.6,'move');assert timeline.dragCommit()
        after=suite._load_project(pid)
        assert next(c for c in after['clips'] if c['clipId']==cid)['timelineStart']==pytest.approx(.95)
        assert composition_member_root_time(after,v,anchor)==pytest.approx(.85,abs=1e-6)
    finally:timeline.deleteLater()
