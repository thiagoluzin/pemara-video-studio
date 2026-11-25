"""Composition identity stays selectable without inventing physical clips."""
import copy

import pytest

from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.common import ProjectCreate,SequenceCreate,SequenceOpen
from copilot.task_groups import get_history

suite=shared_suite


def empty(suite):
    pid,timeline,_=fixture(suite)
    p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId'];p['clips']=[]
    suite._save_project(p);timeline.refresh()
    return pid,timeline,gid


def test_owner_selection_is_separate_from_clips_and_does_not_write(suite):
    pid,timeline,gid=empty(suite)
    try:
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert len(timeline.compositionOwners)==1 and timeline.compositionOwners[0]['memberCount']==0
        assert timeline.selectComposition(gid)
        assert timeline.selectedCompositionId==gid and not timeline.selectedClipIds and timeline.selectionCount==0
        assert timeline.selectedComposition['outputDuration']==3 and timeline.selectedComposition['sourceCanvasDuration']==4
        assert not timeline.clipInfo(gid) and timeline.compositionOwnerViews(gid)['ok']
        assert not timeline.compositionOwnerViews(gid)['views']
        assert not timeline.selectComposition('missing') and timeline.selectedCompositionId==gid
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
        timeline.clearSelection();assert not timeline.selectedCompositionId
    finally:timeline.deleteLater()


def test_selecting_member_clears_owner_and_context_changes_never_transfer_it(suite):
    pid,timeline,cid=fixture(suite)
    try:
        gid=suite._load_project(pid)['compositionGroups'][0]['groupId']
        assert timeline.selectComposition(gid)
        timeline.selectClip(cid);assert timeline.selectedClipId==cid and not timeline.selectedCompositionId
        assert timeline.selectComposition(gid)
        p=suite.create_sequence(pid,SequenceCreate(expectedRevision=timeline.revision,name='another sequence'))
        other=next(s['sequenceId'] for s in p['sequences'] if s['name']=='another sequence')
        suite.open_sequence(pid,SequenceOpen(expectedRevision=p['revision'],sequenceId=other));timeline.refresh()
        assert not timeline.selectedCompositionId and not timeline.compositionOwners
        other_project=suite.create_project(ProjectCreate(name='other project'))['projectId']
        timeline.setProjectId(other_project);assert not timeline.selectedCompositionId
    finally:timeline.deleteLater()


def test_empty_owner_edits_and_history_restore_owner_without_seeking(suite):
    pid,timeline,gid=empty(suite)
    try:
        assert timeline.selectComposition(gid);timeline.setPlayhead(2.25)
        before=suite._load_project(pid)
        assert timeline.setCompositionGroupMuted(gid,True)
        after=suite._load_project(pid);assert after['revision']==before['revision']+1
        assert not after['clips'] and after['compositionGroups'][0]['parent']['muted']
        state=get_history(suite).states(pid)
        assert state['index']==1
        timeline.clearSelection();assert timeline.undoLast().get('ok')
        assert timeline.selectedCompositionId==gid and timeline.playhead==2.25
        assert suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert timeline.redoLast().get('ok') and timeline.selectedCompositionId==gid and timeline.playhead==2.25
        assert suite._load_project(pid)['compositionGroups']==after['compositionGroups']
        assert timeline.moveCompositionGroup(gid,1)
        assert timeline.selectedComposition['timelineStart']==1 and timeline.duration==4
        assert not suite._load_project(pid)['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('lock',['parent','track'])
def test_empty_owner_guards_locked_parent_and_real_lane(suite,lock):
    pid,timeline,gid=empty(suite)
    try:
        p=suite._load_project(pid)
        if lock=='parent':p['compositionGroups'][0]['parent']['locked']=True
        else:
            tid=p['compositionGroups'][0]['parent']['trackId']
            next(t for t in p['tracks'] if t['trackId']==tid)['locked']=True
        suite._save_project(p);timeline.refresh();assert timeline.selectComposition(gid)
        assert timeline.selectedComposition['locked']
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not timeline.setCompositionGroupMuted(gid,True)
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


def test_preview_and_transport_accept_empty_canvas_without_accepting_empty_project(suite):
    from desktop.controllers.player_controller import PlayerController
    pid,timeline,gid=empty(suite)
    player=PlayerController();player.setMuted(True);player.bindSuite(suite)
    try:
        player.setProjectId(pid);player.setSequence(timeline.tracks,timeline.duration,timeline.fps)
        assert player.preview.managed and player.hasSequence and player.sequenceDuration==3
        assert player.playSequence();player.pauseSequence()
        player.seekSequence(1.25);assert player.sequenceTime==1.25
        other=suite.create_project(ProjectCreate(name='really empty'))['projectId']
        player.setProjectId(other);player.setSequence([],0,30)
        assert not player.preview.managed and not player.hasSequence and not player.playSequence()
    finally:
        player.pauseSequence();player.preview.shutdown()
        assert not player.preview._debounce.isActive()
        player.deleteLater();timeline.deleteLater()
