"""Whole-owner history and copy preserve the complete source, even empty/hidden."""
import copy

import pytest

from tests.test_composition_owner import suite as shared_suite,empty
from tests.test_composition_view_edits import fixture
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('blank',[False,True])
def test_owner_delete_is_one_action_and_restores_owner_on_undo(suite,blank):
    if blank:pid,timeline,gid=empty(suite)
    else:
        pid,timeline,_=fixture(suite,'reverse');gid=suite._load_project(pid)['compositionGroups'][0]['groupId']
    try:
        assert timeline.selectComposition(gid);before=suite._load_project(pid)
        assert timeline.deleteSelected();after=suite._load_project(pid)
        assert not after['clips'] and not after['compositionGroups'] and not timeline.selectedCompositionId
        assert after['assets']==before['assets'] and after['revision']==before['revision']+1
        assert get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and timeline.selectedCompositionId==gid
        assert suite._load_project(pid)['clips']==before['clips'] and suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert timeline.redoLast().get('ok') and not suite._load_project(pid)['compositionGroups']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('blank',[False,True])
def test_owner_copy_paste_preserves_origin_hidden_members_and_snapshot(suite,blank):
    if blank:pid,timeline,gid=empty(suite)
    else:
        pid,timeline,_=fixture(suite,'reverse');gid=suite._load_project(pid)['compositionGroups'][0]['groupId']
    try:
        assert timeline.selectComposition(gid)
        before=suite._load_project(pid);source=copy.deepcopy(before['compositionGroups'][0])
        path=suite._project_path(pid);saved=path.read_bytes()
        assert timeline.copySelected() and path.read_bytes()==saved
        # A later edit must not rewrite the captured parent snapshot.
        assert timeline.setCompositionGroupMuted(gid,True)
        pre=suite._load_project(pid);index=get_history(suite).states(pid)['index']
        assert timeline.pasteAt(0)
        after=suite._load_project(pid);copied=next(g for g in after['compositionGroups'] if g['groupId']!=gid)
        assert copied['parent'].get('muted',False)==source['parent'].get('muted',False)
        assert copied['sourceCanvasDuration']==4 and copied['timelineOrigin']==0
        assert copied['parent']['sourceStart']==source['parent']['sourceStart'] and copied['parent']['reverse']==source['parent']['reverse']
        old={c['clipId'] for c in pre['clips']};new=[c for c in after['clips'] if c['clipId'] not in old]
        assert len(new)==len(before['clips']) and [c['sourceStart'] for c in new]==[c['sourceStart'] for c in before['clips']]
        assert all(c['compositionGroupIds'][-1]==copied['groupId'] for c in new)
        assert timeline.selectedCompositionId==copied['groupId'] and timeline.selectionCount==0
        assert after['revision']==pre['revision']+1 and get_history(suite).states(pid)['index']==index+1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==pre['compositionGroups']
        assert timeline.selectedCompositionId==gid
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['compositionGroups']==after['compositionGroups']
    finally:timeline.deleteLater()


def test_duplicate_uses_parent_end_not_last_hidden_member_end(suite):
    pid,timeline,_=fixture(suite,'reverse')
    try:
        gid=suite._load_project(pid)['compositionGroups'][0]['groupId'];assert timeline.selectComposition(gid)
        assert timeline.duplicateSelected()
        copied=timeline.selectedComposition
        assert copied['groupId']!=gid and copied['timelineStart']==3 and copied['timelineEnd']==6
        assert timeline.duration==6
    finally:timeline.deleteLater()


@pytest.mark.parametrize('lock',['parent','member','track'])
def test_owner_delete_refuses_locks_without_writing(suite,lock):
    pid,timeline,cid=fixture(suite)
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
        if lock=='parent':p['compositionGroups'][0]['parent']['locked']=True
        elif lock=='member':p['clips'][0]['locked']=True
        else:p['tracks'][0]['locked']=True
        suite._save_project(p);timeline.refresh();assert timeline.selectComposition(gid)
        before=suite._project_path(pid).read_bytes();state=copy.deepcopy(get_history(suite).states(pid))
        assert not timeline.deleteSelected()
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==state
    finally:timeline.deleteLater()


def test_stale_duplicate_cannot_use_an_old_parent_end(suite):
    from editor_suite import ClipPatch
    pid,timeline,_=fixture(suite)
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId'];assert timeline.selectComposition(gid)
        suite.patch_composition_group(pid,gid,ClipPatch(expectedRevision=p['revision'],timelineStart=2))
        before=suite._project_path(pid).read_bytes();state=copy.deepcopy(get_history(suite).states(pid))
        assert not timeline.duplicateSelected()
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==state
        timeline.refresh();assert timeline.duplicateSelected() and timeline.selectedComposition['timelineStart']==5
    finally:timeline.deleteLater()
