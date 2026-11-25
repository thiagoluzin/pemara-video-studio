"""A clipboard destination means the first selected visible ROOT boundary."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.group_composition import composition_context
from editor_core.composition_views import composition_view_model
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('mode',['forward','reverse','ramp'])
def test_partial_selection_pastes_at_root_destination_with_exact_history(suite,mode):
    pid,t,cid=fixture(suite,mode)
    try:
        before=suite._load_project(pid);gid=before['compositionGroups'][0]['groupId']
        views=[v for v in composition_view_model(before,gid)['views'] if v['clipId']==cid]
        lo=min(v['timelineStart'] for v in views);hi=max(v['timelineEnd'] for v in views)
        t.selectClip(cid);disk=suite._project_path(pid).read_bytes();assert t.copySelected()
        assert suite._project_path(pid).read_bytes()==disk
        assert t.pasteAt(5)
        after=suite._load_project(pid);g=next(g for g in after['compositionGroups'] if g['groupId']!=gid)
        actual=composition_view_model(after,g['groupId']);copied=[v for v in actual['views']]
        assert min(v['timelineStart'] for v in copied)==pytest.approx(5)
        assert max(v['timelineEnd'] for v in copied)==pytest.approx(5+hi-lo)
        assert actual['timelineStart']==pytest.approx(5) and actual['timelineEnd']==pytest.approx(5+hi-lo)
        assert '_clipboardWindow' not in g
        assert next(x for x in after['compositionGroups'] if x['groupId']==gid)==before['compositionGroups'][0]
        members=[c for c in after['clips'] if c.get('compositionGroupIds',[])[-1]==g['groupId']]
        assert len(members)==1 and members[0]['sourceStart']==0 and members[0]['sourceEnd']==2
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok')
        undo=suite._load_project(pid);assert undo['clips']==before['clips'] and undo['compositionGroups']==before['compositionGroups']
        assert t.redoLast().get('ok')
        redo=suite._load_project(pid);assert redo['clips']==after['clips'] and redo['compositionGroups']==after['compositionGroups']
    finally:t.deleteLater()


@pytest.mark.parametrize('nested',[False,True])
def test_mixed_clipboard_preserves_root_spacing_and_source_snapshot(suite,nested):
    from tests.test_projected_selection import with_ordinary
    pid,t,cid=fixture(suite,'reverse')
    try:
        if nested:
            from tests.test_composition_track_domains import wrap_again
            wrap_again(suite,pid,t)
        ordinary=with_ordinary(suite,pid,t);t.selectClip(cid);t.addToSelection(ordinary)
        assert t.copySelected();captured=copy.deepcopy(t._clipboard_compositions)
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['volume']=.3;suite._save_project(p);t.refresh()
        assert t.pasteAt(5)
        after=suite._load_project(pid);new=next(g for g in after['compositionGroups'] if g['groupId']!=captured[0]['groupId'])
        model=composition_view_model(after,new['groupId'])
        assert (model['timelineStart'],model['timelineEnd'])==pytest.approx((6.5,8))
        assert new['parent']['volume']==captured[0]['parent']['volume']
        copied=[c for c in after['clips'] if c['clipId'] in t.selectedClipIds and not c.get('compositionGroupIds')]
        assert len(copied)==1 and copied[0]['timelineStart']==5
        assert t._clipboard_compositions==captured
    finally:t.deleteLater()


def test_stale_copy_preserves_previous_clipboard_and_writes_nothing(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        t.selectClip(cid);assert t.copySelected();before=copy.deepcopy((t._clipboard,t._clipboard_compositions))
        p=suite._load_project(pid);p['name']='External';suite._save_project(p)
        disk=suite._project_path(pid).read_bytes()
        assert not t.copySelected() and not t.duplicateSelected()
        assert (t._clipboard,t._clipboard_compositions)==before and suite._project_path(pid).read_bytes()==disk
    finally:t.deleteLater()


@pytest.mark.parametrize('include_neighbor',[False,True])
def test_copy_cannot_silently_reassign_or_drop_transition_contributors(suite,include_neighbor):
    pid,t,cid=fixture(suite)
    try:
        p=suite._load_project(pid);tail=max(p['clips'],key=lambda c:c['timelineStart'])
        tail['transitionIn']=dict(type='fade',duration=.3)
        p['clips'][p['clips'].index(tail)]=suite._normalize_clip(p,{},existing=tail)
        suite._save_project(p);t.refresh();t.selectClip(tail['clipId'])
        if include_neighbor:t.addToSelection(cid)
        assert t.copySelected();disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert t.pasteAt(5)
        after=suite._load_project(pid);new=next(g for g in after['compositionGroups'] if g['groupId']!=p['compositionGroups'][0]['groupId'])
        members=[c for c in after['clips'] if c.get('compositionGroupIds',[])[-1]==new['groupId']]
        assert len(members)==(2 if include_neighbor else 1)
        assert len(new['renderSupportClips'])==(0 if include_neighbor else 1)
        assert all(not c.get('_compositionSupport') for c in members)
        assert t.undoLast().get('ok') and suite._project_path(pid).read_bytes()!=disk
        undo=suite._load_project(pid);assert undo['clips']==p['clips'] and undo['compositionGroups']==p['compositionGroups']
        assert get_history(suite).states(pid)['index']==history['index']
    finally:t.deleteLater()


def test_clipboard_owns_parent_and_works_after_original_owner_removed(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        t.selectClip(cid);assert t.copySelected();saved=copy.deepcopy(t._clipboard_compositions)
        p=suite._load_project(pid);p['clips']=[];p['compositionGroups']=[];suite._save_project(p);t.refresh()
        assert t.pasteAt(0)
        p=suite._load_project(pid);g=p['compositionGroups'][0]
        assert composition_view_model(p,g['groupId'])['timelineEnd']==pytest.approx(1.5)
        assert t._clipboard_compositions==saved
        child,parent=composition_context(g,p['clips']);assert parent['reverse'] and child['clips'][0]['sourceEnd']==2
    finally:t.deleteLater()
