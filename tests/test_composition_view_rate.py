"""Source duration edits capture the visible member, not a root-clock fragment."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.render_graph import clip_output_duration
from copilot.task_groups import get_history

suite=shared_suite


def test_source_rate_noop_preserves_bytes_and_does_not_publish_envelope(suite):
    pid,timeline,cid=fixture(suite)
    try:
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
        captured=timeline.beginCompositionRateDialog(cid,row['viewId'],model['contextToken']);assert captured['ok']
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert timeline.applyTemporalEdit(captured['token'],2,'end')
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


@pytest.mark.parametrize('mode',['forward','reverse','ramp','freeze'])
def test_source_duration_uses_whole_member_and_preserves_parent_window(suite,mode):
    pid,timeline,cid=fixture(suite,mode)
    try:
        before=suite._load_project(pid);model=timeline.compositionMemberViews(cid)
        row=next(r for r in model['views'] if r['clipId']==cid)
        captured=timeline.beginCompositionRateDialog(cid,row['viewId'],model['contextToken']);assert captured['ok']
        assert timeline.applyTemporalEdit(captured['token'],3,'end')
        after=suite._load_project(pid);old=next(c for c in before['clips'] if c['clipId']==cid);new=next(c for c in after['clips'] if c['clipId']==cid)
        assert clip_output_duration(old)==2 and clip_output_duration(new)==pytest.approx(3)
        assert (new['timelineStart'],new['sourceStart'],new['sourceEnd'])==(old['timelineStart'],old['sourceStart'],old['sourceEnd'])
        assert new['speed']==pytest.approx(2/3) and after['compositionGroups']==before['compositionGroups']
        assert [c for c in after['clips'] if c['clipId']!=cid]==[c for c in before['clips'] if c['clipId']!=cid]
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['parent-lock','selection','cancel','stale','invalid','too-fast','wrong-member','child-freeze'])
def test_source_rate_refusals_do_not_write_or_create_history(suite,reason):
    pid,timeline,cid=fixture(suite,'child-freeze' if reason=='child-freeze' else 'forward')
    try:
        if reason=='parent-lock':
            p=suite._load_project(pid);p['compositionGroups'][0]['parent']['locked']=True;suite._save_project(p);timeline.refresh()
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
        other=next(c['clipId'] for c in suite._load_project(pid)['clips'] if c['clipId']!=cid)
        captured=timeline.beginCompositionRateDialog(other if reason=='wrong-member' else cid,row['viewId'],model['contextToken'])
        if reason in ('parent-lock','wrong-member','child-freeze'):assert not captured['ok']
        else:
            assert captured['ok']
            if reason=='selection':timeline.selectClip(other)
            elif reason=='cancel':timeline.endTemporalEdit(captured['token'])
            elif reason=='stale':
                p=suite._load_project(pid);p['compositionGroups'][0]['parent']['volume']=.75;suite._save_project(p)
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        if captured['ok']:assert not timeline.applyTemporalEdit(captured['token'],float('nan') if reason=='invalid' else .001 if reason=='too-fast' else 3,'end')
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()
