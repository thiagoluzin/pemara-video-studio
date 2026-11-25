"""Internal owner commands use explicit paths and one source-domain commit."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from tests.test_composition_track_domains import wrap_again
from copilot.task_groups import get_history

suite=shared_suite


def seed(suite):
    pid,t,cid=fixture(suite,'reverse');outer,inner=wrap_again(suite,pid,t)
    return pid,t,cid,outer,inner,'@owner:'+outer+'/'+inner


def test_internal_owner_is_selectable_without_writing_and_has_source_clock(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        disk=suite._project_path(pid).read_bytes();assert len(t.compositionOwners)==2
        assert t.selectComposition(ref)
        info=t.selectedComposition
        assert info['compositionPath']==[outer,inner] and info['sourceGroupId']==inner
        assert info['sourceTimelineStart']==0 and info['sourceTimelineEnd']==3
        assert info['clockDomain']=='source' and info['memberCount']==2
        model=t.compositionOwnerViews(ref);assert model['ok'] and model['views']
        assert suite._project_path(pid).read_bytes()==disk and not t.selectedClipIds
    finally:t.deleteLater()


def test_inner_volume_and_rate_do_not_change_outer_descriptor_or_members(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        p=suite._load_project(pid);assert t.selectComposition(ref)
        assert t.setCompositionGroupVolume(ref,.25)
        q=suite._load_project(pid);assert q['compositionGroups'][0]['parent']==p['compositionGroups'][0]['parent']
        assert q['compositionGroups'][0]['sequence']['compositionGroups'][0]['parent']['volume']==.25
        assert q['clips']==p['clips']
        capture=t.beginCompositionOwnerTemporal(ref,'rate_stretch');assert capture['ok'] and capture['clockDomain']=='source'
        assert t.applyTemporalEdit(capture['token'],6,'end')
        a=suite._load_project(pid);assert a['compositionGroups'][0]['sequence']['compositionGroups'][0]['parent']['speed']==.5
        assert a['clips']==p['clips'] and a['revision']==p['revision']+2
        assert t.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==q['compositionGroups']
        assert t.selectedCompositionId==ref
        assert t.redoLast().get('ok') and suite._load_project(pid)['compositionGroups']==a['compositionGroups']
    finally:t.deleteLater()


def test_delete_internal_owner_keeps_outer_canvas_and_one_history(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        p=suite._load_project(pid);assert t.selectComposition(ref);assert t.deleteSelected()
        q=suite._load_project(pid);assert not q['clips']
        assert q['compositionGroups'][0]['parent']==p['compositionGroups'][0]['parent']
        assert not q['compositionGroups'][0]['sequence']['compositionGroups']
        assert q['revision']==p['revision']+1 and get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==p['clips'] and t.selectedCompositionId==ref
        assert t.redoLast().get('ok') and not suite._load_project(pid)['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('lock',['owner','track','ancestor'])
def test_inner_edit_obeys_local_and_ancestor_locks_without_history(suite,lock):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0]
        if lock=='owner':g['sequence']['compositionGroups'][0]['parent']['locked']=True
        elif lock=='track':next(x for x in g['sequence']['tracks'] if x['trackId']=='video')['locked']=True
        else:g['parent']['locked']=True
        suite._save_project(p);t.refresh();assert t.selectComposition(ref)
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not t.setCompositionGroupVolume(ref,.25)
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:t.deleteLater()


def test_moving_and_duplicating_inner_owner_preserves_storage_clock(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        assert t.moveCompositionGroup(outer,5);p=suite._load_project(pid)
        assert t.moveCompositionGroup(ref,1);q=suite._load_project(pid)
        assert q['compositionGroups'][0]['parent']==p['compositionGroups'][0]['parent']
        for old,new in zip(p['clips'],q['clips'],strict=True):assert new['timelineStart']==old['timelineStart']+1
        assert t.selectComposition(ref);assert t.duplicateSelected()
        a=suite._load_project(pid);groups=a['compositionGroups'][0]['sequence']['compositionGroups']
        assert len(groups)==2 and len(a['compositionGroups'])==1
        copied=next(g for g in groups if g['groupId']!=inner)
        assert copied['timelineOrigin']==4 and copied['parent']['sourceStart']==.5
        assert t.selectedCompositionId=='@owner:'+outer+'/'+copied['groupId']
        assert t.selectedComposition['sourceTimelineStart']==4 and not t.selectedComposition['visibleInProgram']
        actual=[c for c in a['clips'] if c['clipId'] not in {c['clipId'] for c in q['clips']}]
        assert len(actual)==2 and min(c['timelineStart'] for c in actual)==9
        assert all(c['compositionGroupIds']==[copied['groupId'],outer] for c in actual)
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==q['clips']
    finally:t.deleteLater()


def test_copy_inner_owner_pastes_a_complete_detached_owner_on_root(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        assert t.selectComposition(ref);assert t.copySelected();p=suite._load_project(pid)
        assert t.pasteAt(6);q=suite._load_project(pid)
        assert len(q['compositionGroups'])==2
        copied=next(g for g in q['compositionGroups'] if g['groupId']!=outer)
        assert copied['timelineOrigin']==6 and copied['parent']['reverse']
        assert copied['parent']['sourceStart']==.5 and copied['parent']['sourceEnd']==3.5
        new=[c for c in q['clips'] if c['clipId'] not in {c['clipId'] for c in p['clips']}]
        assert all(c['compositionGroupIds']==[copied['groupId']] for c in new)
        assert q['compositionGroups'][0]==p['compositionGroups'][0]
        assert t.undoLast().get('ok') and t.selectedCompositionId==ref
        assert suite._load_project(pid)['clips']==p['clips']
    finally:t.deleteLater()


def test_inner_lane_uses_local_tracks_and_refuses_stale_temporal_target(suite):
    import uuid
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        p=suite._load_project(pid);tracks=p['compositionGroups'][0]['sequence']['tracks']
        lane=copy.deepcopy(next(x for x in tracks if x['trackId']=='video'));lane.update(trackId=uuid.uuid4().hex,name='Inner V2',index=len(tracks));tracks.append(lane)
        suite._save_project(p);t.refresh();assert t.selectComposition(ref)
        assert lane['trackId'] in {x['trackId'] for x in t.selectedComposition['destinationTracks']}
        assert t.setCompositionGroupTrack(ref,lane['trackId'])
        q=suite._load_project(pid);assert q['tracks']==p['tracks'] and q['clips']==p['clips']
        assert q['compositionGroups'][0]['sequence']['compositionGroups'][0]['parent']['trackId']==lane['trackId']
        capture=t.beginCompositionOwnerTemporal(ref,'rate_stretch');assert capture['ok']
        t.selectComposition(outer);before=suite._project_path(pid).read_bytes()
        assert not t.applyTemporalEdit(capture['token'],6,'end') and suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_same_inner_id_in_two_outer_copies_does_not_alias(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        assert t.selectComposition(outer) and t.duplicateSelected()
        other=t.selectedCompositionId;other_ref='@owner:'+other+'/'+inner
        assert t.selectComposition(other_ref)
        p=suite._load_project(pid);assert t.setCompositionGroupVolume(other_ref,.2)
        q=suite._load_project(pid)
        assert next(g for g in q['compositionGroups'] if g['groupId']==outer)==next(g for g in p['compositionGroups'] if g['groupId']==outer)
        assert next(g for g in q['compositionGroups'] if g['groupId']==other)['sequence']['compositionGroups'][0]['parent']['volume']==.2
        assert ref!=other_ref and len({x['groupId'] for x in t.compositionOwners})==4
    finally:t.deleteLater()


def test_captured_support_owner_is_not_exposed_or_editable(suite):
    from tests.test_root_transition_copy import seed as transition_seed
    pid,t,cid,gid=transition_seed(suite,True)
    try:
        p=suite._load_project(pid);ids={g['groupId'] for g in p['compositionGroups']}
        t.selectClip(cid);assert t.copySelected() and t.pasteAt(6)
        q=suite._load_project(pid);outer=next(g for g in q['compositionGroups'] if g['groupId'] not in ids)
        private=outer['sequence']['compositionGroups'][0]['groupId']
        ref='@owner:'+outer['groupId']+'/'+private
        assert ref not in {x['groupId'] for x in t.compositionOwners}
        before=suite._project_path(pid).read_bytes()
        assert not t.setCompositionGroupVolume(ref,.2) and suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_descriptor_only_edit_keeps_fractional_member_times_exact(suite):
    pid,t,cid,outer,inner,ref=seed(suite)
    try:
        p=suite._load_project(pid);origin=7.123456789012345
        p['compositionGroups'][0]['timelineOrigin']=origin;p['compositionGroups'][0]['parent']['timelineStart']=origin
        for c in p['clips']:c['timelineStart']+=origin+.234567890123456
        suite._save_project(p);t.refresh();before=suite._load_project(pid)
        assert t.setCompositionGroupVolume(ref,.3)
        after=suite._load_project(pid);assert after['clips']==before['clips']
    finally:t.deleteLater()
