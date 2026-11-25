"""Temporal owner edits keep live members and the composed source coordinate system."""
import copy

import pytest

from tests.test_composition_owner import suite as shared_suite,empty
from tests.test_composition_view_edits import fixture
from editor_core.group_composition import composition_context
from editor_core.render_graph import clip_output_duration
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('mode,operation,value,edge,duration,start,ss,se',[
    ('forward','rate_stretch',6,'end',6,0,.5,3.5),
    ('reverse','rate_stretch',6,'end',6,0,.5,3.5),
    ('ramp','rate_stretch',3.5,'end',3.5,0,.5,3.5),
    ('forward','extend',2,'end',2,0,.5,2.5),
    ('reverse','extend',2,'end',2,0,1.5,3.5),
    ('forward','extend',.5,'start',2.5,.5,1,3.5),
    ('reverse','extend',.5,'start',2.5,.5,.5,3),
    ('freeze','hold_duration',5,'end',5,0,.5,5.5),
])
def test_owner_temporal_preserves_relative_members_and_exact_history(suite,mode,operation,value,edge,duration,start,ss,se):
    pid,timeline,_=fixture(suite,mode)
    try:
        before=suite._load_project(pid);gid=before['compositionGroups'][0]['groupId']
        capture=timeline.beginCompositionOwnerTemporal(gid,operation);assert capture['ok']
        assert timeline.applyTemporalEdit(capture['token'],value,edge)
        after=suite._load_project(pid);group=after['compositionGroups'][0];parent=group['parent']
        assert clip_output_duration(parent)==pytest.approx(duration)
        assert (parent['sourceStart'],parent['sourceEnd'])==pytest.approx((ss,se))
        assert group['timelineOrigin']==start and group['sourceCanvasDuration']==4
        assert len(after['clips'])==len(before['clips']) and after['assets']==before['assets']
        for old,new in zip(before['clips'],after['clips'],strict=True):
            assert new['timelineStart']==old['timelineStart']+start
            assert {k:v for k,v in new.items() if k!='timelineStart'}=={k:v for k,v in old.items() if k!='timelineStart'}
        old_child,_=composition_context(before['compositionGroups'][0],before['clips'])
        new_child,_=composition_context(group,after['clips'])
        assert old_child['clips']==new_child['clips']
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and timeline.selectedCompositionId==gid
        assert suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['compositionGroups']==after['compositionGroups']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['cancel','revision','selection','locked','invalid','too-fast','hold-short'])
def test_owner_temporal_refusals_do_not_write_or_create_history(suite,reason):
    pid,timeline,cid=fixture(suite,'freeze' if reason=='hold-short' else 'forward')
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
        if reason=='locked':
            p['compositionGroups'][0]['parent']['locked']=True;suite._save_project(p);timeline.refresh()
        capture=timeline.beginCompositionOwnerTemporal(gid,'hold_duration' if reason=='hold-short' else 'rate_stretch');assert capture['ok']
        value=.001 if reason in ('hold-short','too-fast') else float('nan') if reason=='invalid' else 6
        if reason=='cancel':timeline.endTemporalEdit(capture['token'])
        elif reason=='revision':
            p=suite._load_project(pid);p['name']='external edit';suite._save_project(p)
        elif reason=='selection':timeline.selectClip(cid)
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not timeline.applyTemporalEdit(capture['token'],value,'end')
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


def test_rate_noop_does_not_publish_sampling_envelope(suite):
    pid,timeline,_=fixture(suite)
    try:
        gid=suite._load_project(pid)['compositionGroups'][0]['groupId']
        capture=timeline.beginCompositionOwnerTemporal(gid,'rate_stretch');assert capture['ok']
        before=suite._project_path(pid).read_bytes()
        assert timeline.applyTemporalEdit(capture['token'],3,'end')
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)['index']==0
    finally:timeline.deleteLater()


def test_empty_owner_rate_changes_duration_without_creating_members(suite):
    pid,timeline,gid=empty(suite)
    try:
        capture=timeline.beginCompositionOwnerTemporal(gid,'rate_stretch');assert capture['ok']
        assert timeline.applyTemporalEdit(capture['token'],6,'end')
        assert not suite._load_project(pid)['clips'] and timeline.duration==6
        assert timeline.selectedCompositionId==gid
    finally:timeline.deleteLater()
