"""Mixed source clocks move together without publishing partial selections."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from tests.test_projected_selection import with_ordinary
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('anchor',['ordinary','mapped'])
def test_mixed_selection_moves_on_root_clock_and_previews_all_members(suite,anchor):
    pid,t,cid=fixture(suite,'reverse')
    try:
        p=suite._load_project(pid);cid=max(p['clips'],key=lambda c:c['timelineStart'])['clipId']
        ordinary=with_ordinary(suite,pid,t);t.selectClip(cid);t.addToSelection(ordinary);t.setSnapEnabled(False)
        p=suite._load_project(pid);disk=suite._project_path(pid).read_bytes()
        if anchor=='ordinary':assert t.dragBegin(ordinary);origin=0
        else:
            model=t.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
            assert t.compositionDragBegin(cid,row['viewId'],model['contextToken'],'move',.75);origin=row['timelineStart']
        assert t.projectedDragActive and set(t.projectedDragIds)=={cid,ordinary}
        assert t.dragTo(origin+.2)==pytest.approx(origin+.2)
        preview={c['clipId']:c for c in t.projectedDragClips}
        assert preview[ordinary]['timelineStart']==pytest.approx(.2)
        assert preview[cid]['timelineEnd']==pytest.approx(1.7)
        assert suite._project_path(pid).read_bytes()==disk
        assert t.dragCommit() and not t.projectedDragActive and not t.projectedDragClips
        after=suite._load_project(pid)
        assert next(c for c in after['clips'] if c['clipId']==cid)['timelineStart']==pytest.approx(1.8)
        assert next(c for c in after['clips'] if c['clipId']==ordinary)['timelineStart']==pytest.approx(.2)
        assert after['compositionGroups']==p['compositionGroups'] and after['revision']==p['revision']+1
        assert get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==p['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('reason',['cancel','stale','locked'])
def test_mixed_move_refusals_preserve_disk_and_history(suite,reason):
    pid,t,cid=fixture(suite,'reverse')
    try:
        ordinary=with_ordinary(suite,pid,t);t.selectClip(cid);t.addToSelection(ordinary);t.setSnapEnabled(False)
        if reason=='locked':
            p=suite._load_project(pid);next(c for c in p['clips'] if c['clipId']==cid)['locked']=True;suite._save_project(p);t.refresh()
        started=t.dragBegin(ordinary)
        if reason=='locked':assert not started
        else:
            assert started
            if reason=='stale':p=suite._load_project(pid);p['name']='external';suite._save_project(p)
            if reason=='cancel':t.dragCancel()
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        if started:t.dragTo(.2);assert not t.dragCommit()
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:t.deleteLater()


def test_two_compositions_with_opposite_directions_and_slow_rate_preserve_exact_history(suite):
    import uuid
    from editor_core.composition_views import composition_member_root_time
    pid,t,_=fixture(suite,'reverse')
    try:
        p=suite._load_project(pid);g=copy.deepcopy(p['compositionGroups'][0]);gid=uuid.uuid4().hex
        g.update(groupId=gid,timelineOrigin=5);g['parent'].update(timelineStart=5,reverse=False,speed=.1)
        copies=[]
        for old in p['clips']:
            c=copy.deepcopy(old);c.update(clipId=uuid.uuid4().hex,timelineStart=old['timelineStart']+5,compositionGroupIds=[gid]);copies.append(c)
        p['clips']+=copies;p['compositionGroups'].append(g);suite._save_project(p);t.refresh()
        first=max((c for c in p['clips'] if c not in copies),key=lambda c:c['timelineStart'])['clipId']
        second=max(copies,key=lambda c:c['timelineStart'])['clipId'];ordinary=with_ordinary(suite,pid,t)
        t.selectClip(first);t.addToSelection(second);t.addToSelection(ordinary);t.setSnapEnabled(False)
        before=suite._load_project(pid);assert t.dragBegin(ordinary);plan=t._drag['projectedMove']
        assert t.dragTo(1/30)==pytest.approx(1/30),t._drag['moveError']
        assert t.dragCommit()
        after=suite._load_project(pid)
        for entry in plan['entries']:
            if 'view' in entry:assert composition_member_root_time(after,entry['view'],entry['local'])==pytest.approx(entry['root']+1/30,abs=1e-7)
        assert after['compositionGroups']==before['compositionGroups']
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()
