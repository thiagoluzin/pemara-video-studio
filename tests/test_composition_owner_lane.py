"""Root lane is independent from the live source's internal lanes."""
import copy
import pytest
from editor_core.common import TrackCreate,ClipPatch,EditorSuiteError
from tests.test_composition_owner import suite as shared_suite,empty
from tests.test_composition_view_edits import fixture
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('blank',[False,True])
def test_owner_changes_root_lane_without_remapping_source_members(suite,blank):
    if blank:pid,timeline,gid=empty(suite)
    else:
        pid,timeline,_=fixture(suite,'reverse');gid=suite._load_project(pid)['compositionGroups'][0]['groupId']
    try:
        before=suite._load_project(pid)
        project=suite.add_track(pid,TrackCreate(expectedRevision=before['revision'],kind='video',name='Upper'))
        tid=next(t['trackId'] for t in project['tracks'] if t['name']=='Upper')
        timeline.refresh();assert timeline.selectComposition(gid)
        before=suite._load_project(pid);history=get_history(suite).states(pid)['index']
        assert timeline.setCompositionGroupTrack(gid,tid)
        after=suite._load_project(pid)
        assert after['clips']==before['clips'] and after['assets']==before['assets']
        group=copy.deepcopy(after['compositionGroups'][0]);assert group['parent'].pop('trackId')==tid
        expected=copy.deepcopy(before['compositionGroups'][0]);expected['parent'].pop('trackId',None)
        assert group==expected
        assert timeline.selectedComposition['trackId']==tid
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==history+1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['compositionGroups']==after['compositionGroups']
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert timeline.setCompositionGroupTrack(gid,tid)
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


def test_core_cannot_move_owner_out_of_a_locked_lane_separate_from_member_lanes(suite):
    pid,timeline,_=fixture(suite)
    try:
        p=suite._load_project(pid);p=suite.add_track(pid,TrackCreate(expectedRevision=p['revision'],kind='video',name='Upper'))
        gid=p['compositionGroups'][0]['groupId'];tid=next(t['trackId'] for t in p['tracks'] if t['name']=='Upper')
        suite.patch_composition_group(pid,gid,ClipPatch(expectedRevision=p['revision'],trackId=tid))
        p=suite._load_project(pid);assert all(c['trackId']!=tid for c in p['clips'])
        next(t for t in p['tracks'] if t['trackId']==tid)['locked']=True;suite._save_project(p)
        before=suite._project_path(pid).read_bytes()
        with pytest.raises(EditorSuiteError,match='travada'):
            suite.patch_composition_group(pid,gid,ClipPatch(expectedRevision=suite._load_project(pid)['revision'],trackId='video'))
        assert suite._project_path(pid).read_bytes()==before
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['old-lane','new-lane','member','missing','audio','revision'])
def test_owner_lane_refusals_leave_disk_and_shared_history_untouched(suite,reason):
    pid,timeline,cid=fixture(suite)
    try:
        p=suite._load_project(pid);p=suite.add_track(pid,TrackCreate(expectedRevision=p['revision'],kind='video',name='Upper'))
        gid=p['compositionGroups'][0]['groupId'];tid=next(t['trackId'] for t in p['tracks'] if t['name']=='Upper')
        if reason=='old-lane':p['tracks'][0]['locked']=True
        elif reason=='new-lane':next(t for t in p['tracks'] if t['trackId']==tid)['locked']=True
        elif reason=='member':next(c for c in p['clips'] if c['clipId']==cid)['locked']=True
        elif reason=='missing':tid='missing-lane'
        elif reason=='audio':tid='voice'
        suite._save_project(p);timeline.refresh();assert timeline.selectComposition(gid)
        if reason=='revision':p=suite._load_project(pid);p['name']='external';suite._save_project(p)
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not timeline.setCompositionGroupTrack(gid,tid)
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()
