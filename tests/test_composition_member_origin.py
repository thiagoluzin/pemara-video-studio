"""Storage coordinates cannot forbid valid visible placement or lose handles."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.group_composition import composition_context
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('route',['gesture','command','nested'])
def test_reverse_member_crosses_source_zero_without_discarding_prefix(suite,route):
    pid,t,cid=fixture(suite,'reverse')
    try:
        if route=='nested':
            from tests.test_composition_track_domains import wrap_again
            wrap_again(suite,pid,t)
        before=suite._load_project(pid);m=t.compositionMemberViews(cid);v=next(v for v in m['views'] if v['clipId']==cid)
        if route!='command':
            t.setSnapEnabled(False);assert t.compositionDragBegin(cid,v['viewId'],m['contextToken'],'move',2)
            disk=suite._project_path(pid).read_bytes();t.dragTo(v['timelineStart']+.2)
            assert suite._project_path(pid).read_bytes()==disk
            assert t.dragCommit()
        else:
            from editor_core.edit_commands import EditCommandManager,MoveCompositionViewCommand
            EditCommandManager(suite,get_history(suite)).execute(pid,MoveCompositionViewCommand(group_id=m['groupId'],view_id=v['viewId'],context_token=m['contextToken'],anchor=2,destination=2.2))
            t.refresh()
        after=suite._load_project(pid);g=after['compositionGroups'][0]
        assert g['parent']==before['compositionGroups'][0]['parent'] and g['timelineOrigin']==0
        assert g['memberOrigin']==pytest.approx(.2)
        child,_=composition_context(g,after['clips'])
        assert [c['timelineStart'] for c in child['clips']]==pytest.approx([-.2,2])
        assert min(c['timelineStart'] for c in after['clips'])>=0
        assert [(c['sourceStart'],c['sourceEnd']) for c in after['clips']]==[(c['sourceStart'],c['sourceEnd']) for c in before['clips']]
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok')
        undo=suite._load_project(pid);assert undo['clips']==before['clips'] and undo['compositionGroups']==before['compositionGroups']
        assert t.redoLast().get('ok')
        redo=suite._load_project(pid);assert redo['clips']==after['clips'] and redo['compositionGroups']==after['compositionGroups']
    finally:t.deleteLater()


def test_decoupled_owner_move_and_paste_at_zero_keep_source_clock(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0];g['memberOrigin']=1
        for c in p['clips']:c['timelineStart']+=1
        p['clips'][0]['timelineStart']-=.2;suite._save_project(p);t.refresh()
        before=suite._load_project(pid);child,_=composition_context(before['compositionGroups'][0],before['clips']);gid=g['groupId']
        assert t.moveCompositionGroup(gid,2)
        moved=suite._load_project(pid);new_child,parent=composition_context(moved['compositionGroups'][0],moved['clips'])
        assert parent['timelineStart']==2 and new_child['clips']==child['clips']
        assert t.selectComposition(gid) and t.copySelected() and t.pasteAt(0)
        after=suite._load_project(pid);copied=next(g for g in after['compositionGroups'] if g['groupId']!=gid)
        members=[c for c in after['clips'] if c.get('compositionGroupIds',[])[-1]==copied['groupId']]
        new_child,parent=composition_context(copied,members)
        assert parent['timelineStart']==0
        def shape(clips):
            return [{k:v for k,v in c.items() if k not in ('clipId','createdAt','order')} for c in clips]
        assert shape(new_child['clips'])==shape(child['clips'])
        rank=lambda clips:sorted(range(len(clips)),key=lambda i:clips[i]['order'])
        assert rank(new_child['clips'])==rank(child['clips'])
        assert copied['parent']['reverse'] and all(c['timelineStart']>=0 for c in members)
        assert t.undoLast().get('ok') and t.redoLast().get('ok')
    finally:t.deleteLater()


@pytest.mark.parametrize('nested',[False,True])
def test_reverse_source_drop_keeps_full_asset_across_zero(suite,nested):
    from tests.test_composition_source_drop import target
    pid,t,_=fixture(suite,'reverse')
    try:
        row=target(suite,pid,t,duration=4);before=suite._load_project(pid);disk=suite._project_path(pid).read_bytes()
        if nested:
            from tests.test_composition_track_domains import wrap_again
            from editor_core.composition_tracks import source_context
            outer,inner=wrap_again(suite,pid,t)
            row=next(r for r in t.displayTracks if r.get('compositionPath')==[outer,inner] and r.get('sourceTrackId')=='video')
            before=suite._load_project(pid);disk=suite._project_path(pid).read_bytes()
        plan=t.previewAssetDrop(row['trackId'],'drop_new',.5);assert plan['valid'],plan
        assert suite._project_path(pid).read_bytes()==disk
        assert t.commitAssetDrop(plan)
        after=suite._load_project(pid);g=after['compositionGroups'][0];child,_=composition_context(g,after['clips'])
        if nested:child=source_context(after,[outer,inner])
        new=next(c for c in child['clips'] if c['assetId']=='drop_new')
        assert new['timelineStart']==pytest.approx(-1) and new['sourceStart']==0 and new['sourceEnd']==4
        assert plan['timelineStart']==pytest.approx(.5) and plan['duration']==pytest.approx(2.5)
        assert g['parent']==before['compositionGroups'][0]['parent'] and min(c['timelineStart'] for c in after['clips'])>=0
        assert t.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


def test_namespace_rebase_cannot_be_mistaken_for_ripple(suite):
    from editor_core.group_composition import remember_composition_shifts,finish_composition_shifts,ensure_member_storage
    pid,t,_=fixture(suite)
    try:
        p=suite._load_project(pid);parent=copy.deepcopy(p['compositionGroups'][0]['parent'])
        p['clips'][0]['timelineStart']=-.2
        remember_composition_shifts(p);ensure_member_storage(p);finish_composition_shifts(p)
        assert p['compositionGroups'][0]['parent']==parent
        assert p['compositionGroups'][0]['timelineOrigin']==0
        child,_=composition_context(p['compositionGroups'][0],p['clips'])
        assert [c['timelineStart'] for c in child['clips']]==pytest.approx([-.2,2])
    finally:t.deleteLater()
