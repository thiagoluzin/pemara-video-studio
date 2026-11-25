"""Visible selection and cutting share root time, including mixed selections."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from copilot.task_groups import get_history

suite=shared_suite


def test_keyboard_cut_uses_the_reverse_visible_interval(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        before=suite._load_project(pid);t.setPlayhead(2)
        assert t.splitSelectedAtPlayhead()
        after=suite._load_project(pid)
        assert len(after['clips'])==3 and after['revision']==before['revision']+1
        assert next(c for c in after['clips'] if c['clipId']==cid)['duration']==pytest.approx(1.5)
        assert after['compositionGroups']==before['compositionGroups']
        assert get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


def test_marquee_and_snap_use_visible_fragments_not_canonical_positions(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        t.clearSelection();t.setPxPerSecond(100)
        lane=next(i for i,row in enumerate(t.displayTracks) if any(c['clipId']==cid for c in row['clips']))
        assert t.selectInRect(200,lane*60+5,220,lane*60+20,0,60,False)
        assert t.selectedClipIds==[cid]
        t.setPlayhead(2.5)
        assert t.snapValue(1.52,'')==pytest.approx(1.5)
    finally:t.deleteLater()


def with_ordinary(suite,pid,t):
    from tests.test_sequences import _inject_asset
    _inject_asset(suite,pid,'ordinary_sound','audio',10)
    p=suite._load_project(pid);c=copy.deepcopy(p['clips'][0])
    c.update(clipId='ordinary_music',assetId='ordinary_sound',track='music',trackId='music',timelineStart=0,sourceStart=0,sourceEnd=4,duration=4,audioLinked=False)
    c.pop('compositionGroupIds',None);p['clips'].append(c);suite._save_project(p);t.refresh()
    return c['clipId']


@pytest.mark.parametrize('action',['selected','all','direct'])
def test_cut_mapped_and_ordinary_clocks_with_one_transaction(suite,action):
    pid,t,cid=fixture(suite,'reverse')
    try:
        ordinary=with_ordinary(suite,pid,t);t.selectClip(cid);t.addToSelection(ordinary);t.setPlayhead(2)
        before=suite._load_project(pid)
        assert (t.splitAllAtPlayhead() if action=='all' else t.splitClip(cid,2) if action=='direct' else t.splitSelectedAtPlayhead())
        after=suite._load_project(pid)
        assert next(c for c in after['clips'] if c['clipId']==cid)['duration']==pytest.approx(1.5)
        assert next(c for c in after['clips'] if c['clipId']==ordinary)['duration']==pytest.approx(4 if action=='direct' else 2)
        assert len(after['clips'])==len(before['clips'])+(1 if action=='direct' else 2)
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('reason',['locked-last','stale','frozen','outside'])
def test_projected_cut_rejection_is_atomic(suite,reason):
    pid,t,cid=fixture(suite,'freeze' if reason=='frozen' else 'reverse')
    try:
        ordinary=with_ordinary(suite,pid,t);t.selectClip(cid);t.addToSelection(ordinary);t.setPlayhead(2)
        p=suite._load_project(pid)
        if reason=='locked-last':p['clips'][-1]['locked']=True;suite._save_project(p);t.refresh()
        if reason=='stale':p['name']='external';suite._save_project(p)
        if reason=='outside':t.selectClip(cid);t.setPlayhead(.5)
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not t.splitSelectedAtPlayhead()
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:t.deleteLater()


def test_track_selection_uses_visible_root_side_and_mixed_clock_drag_can_begin(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        ordinary=with_ordinary(suite,pid,t);t.selectClip(cid);t.setPlayhead(1.6)
        assert not t.trackSelectForward() or t.selectedClipIds==[cid]
        assert t.selectedClipIds==[cid]
        t.addToSelection(ordinary);before=suite._project_path(pid).read_bytes()
        assert t.dragBegin(ordinary)
        assert suite._project_path(pid).read_bytes()==before
        t.dragCancel()
    finally:t.deleteLater()
