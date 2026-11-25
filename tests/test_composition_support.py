"""Captured render context stays private, owned, and accounted as media use."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from tests.test_sequences import _inject_asset
from editor_core.composition_views import composition_view_model
from editor_core.asset_usage import asset_references,restore_media_dependencies,retire_asset
from editor_core.common import EditorSuiteError

suite=shared_suite


@pytest.mark.parametrize('prefix_duration,tail_selected',[(1.2,True),(.5,True),(.5,False)])
def test_free_overlap_transition_captures_complete_prefix_context(suite,prefix_duration,tail_selected):
    import uuid
    pid,t,_=fixture(suite)
    try:
        p=suite._load_project(pid);tail=max(p['clips'],key=lambda c:c['timelineStart'])
        tail.update(timelineStart=1.7,transitionClock='composed',transitionIn=dict(type='fade',duration=.3))
        p['clips'][p['clips'].index(tail)]=suite._normalize_clip(p,{},existing=tail)
        other=copy.deepcopy(p['clips'][0]);other.update(clipId=uuid.uuid4().hex,timelineStart=.5,sourceStart=0,sourceEnd=prefix_duration,duration=prefix_duration)
        head=p['clips'][0]
        p['clips'].append(other);suite._save_project(p);t.refresh();t.selectClip((tail if tail_selected else head)['clipId'])
        disk=suite._project_path(pid).read_bytes()
        assert t.copySelected()
        assert len(t._clipboard_compositions[0]['_clipboardWindow']['support'])==2
        assert suite._project_path(pid).read_bytes()==disk and t.pasteAt(5)
        after=suite._load_project(pid);new=next(g for g in after['compositionGroups'] if g['groupId']!=p['compositionGroups'][0]['groupId'])
        assert len(new['renderSupportClips'])==2
        model=composition_view_model(after,new['groupId'])
        assert len({r['clipId'] for r in model['views']})==1 and model['timelineStart']==5
    finally:t.deleteLater()


@pytest.mark.parametrize('reverse,nested,tail_selected',[(False,False,True),(True,False,True),(False,True,True),(False,False,False)])
def test_context_preserves_incoming_outgoing_and_nested_views(suite,reverse,nested,tail_selected):
    pid,t,_=fixture(suite,'reverse' if reverse else 'forward')
    try:
        p=suite._load_project(pid);tail=max(p['clips'],key=lambda c:c['timelineStart'])
        tail['transitionIn']=dict(type='fade',duration=.3)
        p['clips'][p['clips'].index(tail)]=suite._normalize_clip(p,{},existing=tail);suite._save_project(p);t.refresh()
        if nested:
            from tests.test_composition_track_domains import wrap_again
            wrap_again(suite,pid,t)
        p=suite._load_project(pid);selected=(max if tail_selected else min)(p['clips'],key=lambda c:c['timelineStart'])
        t.selectClip(selected['clipId']);assert t.copySelected() and t.pasteAt(5)
        after=suite._load_project(pid);new=next(g for g in after['compositionGroups'] if g['groupId']!=p['compositionGroups'][0]['groupId'])
        model=composition_view_model(after,new['groupId'])
        assert min(v['timelineStart'] for v in model['views'])==pytest.approx(5)
        assert len({v['clipId'] for v in model['views']})==1 and len(new['renderSupportClips'])==1
        support_id=new['renderSupportClips'][0]['clipId']
        assert support_id not in {c['clipId'] for c in after['clips']}
        assert support_id not in {c['clipId'] for r in t.displayTracks for c in r['clips']}
        assert t.undoLast().get('ok') and t.redoLast().get('ok')
    finally:t.deleteLater()


def test_support_only_media_is_protected_and_restored_by_history(suite):
    pid,t,_=fixture(suite)
    try:
        _inject_asset(suite,pid,'dependency_video','video',10)
        p=suite._load_project(pid);first=min(p['clips'],key=lambda c:c['timelineStart']);first['assetId']='dependency_video'
        tail=max(p['clips'],key=lambda c:c['timelineStart']);tail['transitionIn']=dict(type='fade',duration=.3)
        p['clips'][p['clips'].index(tail)]=suite._normalize_clip(p,{},existing=tail);suite._save_project(p);t.refresh();t.selectClip(tail['clipId'])
        assert t.copySelected() and t.pasteAt(5)
        p=suite._load_project(pid);old=p['compositionGroups'][0]['groupId']
        p['clips']=[c for c in p['clips'] if c['compositionGroupIds'][-1]!=old]
        p['compositionGroups']=[g for g in p['compositionGroups'] if g['groupId']!=old]
        # Remove unused old sequence snapshots to isolate the new dependency.
        p['sequences']=[s for s in p['sequences'] if s['sequenceId']==p['activeSequenceId']]
        suite._save_project(p);p=suite._load_project(pid)
        refs=asset_references(p,'dependency_video');assert len(refs)==1 and refs[0]['compositionSupport']
        from editor_suite import MediaRemoveUnused
        unused=suite.remove_unused_media(pid,MediaRemoveUnused(expectedRevision=p['revision'],dryRun=True))
        assert 'dependency_video' not in unused['removed']
        bins=suite.list_smart_bins(pid)
        assert 'dependency_video' not in next(b for b in bins['items'] if b['id']=='unused')['assetIds']
        disk=suite._project_path(pid).read_bytes()
        with pytest.raises(EditorSuiteError,match='arquivo está na timeline'):
            suite.remove_asset(pid,'dependency_video',expected_revision=p['revision'])
        assert suite._project_path(pid).read_bytes()==disk
        incoming=dict(clips=copy.deepcopy(p['clips']),sequenceState=dict(sequences=copy.deepcopy(p['sequences'])))
        retire_asset(p,'dependency_video');assert not any(a['assetId']=='dependency_video' for a in p['assets'])
        restore_media_dependencies(p,incoming)
        assert any(a['assetId']=='dependency_video' for a in p['assets'])
    finally:t.deleteLater()
