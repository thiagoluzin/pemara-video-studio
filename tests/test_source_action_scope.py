"""Spatial and transition actions retain source scope and atomic history."""
import copy,uuid
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.transition_edit import transition_status
from copilot.task_groups import get_history
suite=shared_suite


def seed(suite,overlay=False):
    pid,t,_=fixture(suite);p=suite._load_project(pid);ids=[c['clipId'] for c in p['clips']]
    if overlay:
        for i,c in enumerate(p['clips']):
            c.update(track='overlay',trackId='overlay',overlayX=[.1,.9][i])
            p['clips'][i]=suite._normalize_clip(p,{},existing=c)
    suite._save_project(p);t.refresh();t.clearSelection()
    for cid in ids:t.addToSelection(cid)
    return pid,t,ids


def test_alignment_is_one_revision_and_one_history_action(suite):
    pid,t,ids=seed(suite,True)
    try:
        before=suite._load_project(pid);index=get_history(suite).states(pid)['index']
        assert t.alignSelection('horizontal','center')
        after=suite._load_project(pid)
        assert after['revision']==before['revision']+1
        assert get_history(suite).states(pid)['index']==index+1
        assert all(c['overlayX']==.5 for c in after['clips'])
        assert t.undoLast()['ok'] and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast()['ok'] and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('reason',['late-clip','parent','source-track'])
def test_alignment_locked_target_keeps_disk_and_history(suite,reason):
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid)
        if reason=='late-clip':p['clips'][1]['locked']=True
        elif reason=='parent':p['compositionGroups'][0]['parent']['locked']=True
        else:next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='overlay')['locked']=True
        suite._save_project(p);t.refresh();before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not t.alignSelection('horizontal','center')
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:t.deleteLater()


def test_source_transition_uses_own_neighbor_despite_root_gap(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);root=copy.deepcopy(p['clips'][0]);root.update(clipId=uuid.uuid4().hex,timelineStart=1.7,sourceStart=0,sourceEnd=.1,duration=.1);root.pop('compositionGroupIds');p['clips'].append(root);suite._save_project(p);t.refresh()
        before=suite._load_project(pid);status=transition_status(before,ids[1]);assert status['available'] and status['maximumDuration']==pytest.approx(1.95)
        assert t.setClipTransition(ids[1],'fade',.4,'','end','linear')
        after=suite._load_project(pid);assert after['revision']==before['revision']+1
        assert next(c for c in after['clips'] if c['clipId']==root['clipId'])==root
        assert t.undoLast()['ok'] and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast()['ok'] and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('operation',['set','clear'])
def test_transition_locked_ancestor_refuses_and_preserves_history(suite,operation):
    from editor_core.common import ClipPatch,EditorSuiteError
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['locked']=True
        suite._save_project(p);t.refresh();before=suite._project_path(pid).read_bytes()
        patch=ClipPatch(expectedRevision=t.revision,**({'clearTransition':True} if operation=='clear' else {'transitionIn':dict(type='fade',duration=.4)}))
        with pytest.raises(EditorSuiteError):suite.patch_clip(pid,ids[1],patch)
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_first_source_member_never_uses_root_predecessor(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid)
        root=copy.deepcopy(p['clips'][0]);root.update(clipId=uuid.uuid4().hex,timelineStart=0,sourceStart=0,sourceEnd=1,duration=1);root.pop('compositionGroupIds')
        for c in p['clips']:c['timelineStart']+=1
        p['compositionGroups'][0]['memberOrigin']=1;p['clips'].append(root);suite._save_project(p);t.refresh()
        before=suite._project_path(pid).read_bytes();assert not t.clipTransitionStatus(ids[0])['available']
        assert not t.setClipTransition(ids[0],'fade',.4,'','end','linear')
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_distribution_follows_visible_root_order_of_reversed_source(suite):
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['reverse']=True
        p['clips'][0].update(timelineStart=.5,sourceStart=0,sourceEnd=.5,duration=.5,overlayX=.1)
        p['clips'][1].update(timelineStart=1.5,sourceStart=0,sourceEnd=.5,duration=.5,overlayX=.8)
        last=copy.deepcopy(p['clips'][1]);last.update(clipId=uuid.uuid4().hex,timelineStart=2.5,overlayX=.9);p['clips'].append(last)
        suite._save_project(p);t.refresh();t.addToSelection(last['clipId']);before=suite._load_project(pid)
        assert t.alignSelection('horizontal','distribute')
        q=suite._load_project(pid);byid={c['clipId']:c for c in q['clips']}
        assert [byid[cid]['overlayX'] for cid in [ids[0],ids[1],last['clipId']]]==pytest.approx([.9,.5,.1])
        assert q['revision']==before['revision']+1
        assert t.undoLast()['ok'] and suite._load_project(pid)['clips']==before['clips']
    finally:t.deleteLater()



def test_root_transition_limit_uses_whole_short_owner_not_physical_members(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent'].update(sourceStart=.5,sourceEnd=.6,duration=.1)
        root=copy.deepcopy(p['clips'][0]);root.update(clipId=uuid.uuid4().hex,timelineStart=.1,sourceStart=0,sourceEnd=1,duration=1);root.pop('compositionGroupIds');p['clips'].append(root);suite._save_project(p);t.refresh()
        info=t.clipTransitionStatus(root['clipId']);assert info['available'] and info['maximumDuration']==pytest.approx(.05)
        before=suite._project_path(pid).read_bytes();assert not t.setClipTransition(root['clipId'],'fade',.4,'','end','linear')
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()
