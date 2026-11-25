"""Slide translates the displayed entry through the complete ancestor clock."""
import copy
import uuid
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture as pair_fixture
from copilot.task_groups import get_history

suite=shared_suite


def fixture(suite,mode='forward'):
    pid,timeline,_=pair_fixture(suite,mode)
    p=suite._load_project(pid)
    last=max(p['clips'],key=lambda c:c['timelineStart']);extra=copy.deepcopy(last)
    extra.update(clipId=uuid.uuid4().hex,timelineStart=4,sourceStart=4,sourceEnd=6,duration=2)
    p['clips'].append(extra);g=p['compositionGroups'][0];g['sourceCanvasDuration']=6
    g['parent'].update(sourceStart=.5,sourceEnd=5.5,duration=5)
    if mode=='freeze':g['parent'].update(sourceStart=2.5,sourceEnd=7.5)
    suite._save_project(p);timeline.refresh()
    return pid,timeline,last['clipId']


@pytest.mark.parametrize('mode,delta,start', [('forward',.25,2.25),('reverse',.25,1.75),('ramp',.25,2.5),('ramp',-.75,.75)])
def test_slide_root_entry_and_both_neighbors_keep_parent_window(suite,mode,delta,start):
    pid,timeline,cid=fixture(suite,mode)
    try:
        before=suite._load_project(pid);model=timeline.compositionMemberViews(cid)
        row=min((r for r in model['views'] if r['clipId']==cid),key=lambda r:r['timelineStart'])
        old_start=row['timelineStart'];duration=timeline.duration
        captured=timeline.beginCompositionSlideDialog(cid,row['viewId'],model['contextToken']);assert captured['ok']
        assert timeline.applyTemporalEdit(captured['token'],delta,'end')
        after=suite._load_project(pid);clips=sorted(after['clips'],key=lambda c:c['timelineStart'])
        assert clips[1]['timelineStart']==pytest.approx(start)
        assert clips[1]['sourceStart']==2 and clips[1]['sourceEnd']==4 and clips[1]['duration']==2
        assert clips[0]['sourceEnd']==pytest.approx(start) and clips[2]['timelineStart']==pytest.approx(start+2)
        assert after['compositionGroups']==before['compositionGroups'] and timeline.duration==duration
        new_start=min(r['timelineStart'] for r in timeline.compositionMemberViews(cid)['views'] if r['clipId']==cid)
        assert new_start==pytest.approx(old_start+delta,abs=1e-6)
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['neighbor-lock','missing','cancel','selection','stale','freeze','invalid','too-far'])
def test_slide_context_neighbors_and_source_handles_refuse_without_writes(suite,reason):
    pid,timeline,cid=fixture(suite,'freeze' if reason=='freeze' else 'forward')
    try:
        p=suite._load_project(pid);other=next(c['clipId'] for c in p['clips'] if c['timelineStart']==4)
        if reason=='neighbor-lock':next(c for c in p['clips'] if c['clipId']==other)['locked']=True
        elif reason=='missing':p['clips']=[c for c in p['clips'] if c['clipId']!=other]
        if reason in ('neighbor-lock','missing'):suite._save_project(p);timeline.refresh()
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
        captured=timeline.beginCompositionSlideDialog(cid,row['viewId'],model['contextToken'])
        if reason=='freeze':assert not captured['ok']
        else:
            assert captured['ok']
            if reason=='cancel':timeline.endTemporalEdit(captured['token'])
            elif reason=='selection':timeline.selectClip(other)
            elif reason=='stale':p=suite._load_project(pid);p['name']='external';suite._save_project(p)
        disk=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        if captured['ok']:assert not timeline.applyTemporalEdit(captured['token'],float('nan') if reason=='invalid' else 100 if reason=='too-far' else .25,'end')
        assert suite._project_path(pid).read_bytes()==disk and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()
