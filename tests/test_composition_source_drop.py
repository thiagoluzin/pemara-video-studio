"""Drop means visible root entry, not a canonical or unrelated root position."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from tests.test_sequences import _inject_asset
from copilot.task_groups import get_history

suite=shared_suite


def target(suite,pid,t,custom=False,duration=.4):
    _inject_asset(suite,pid,'drop_new','video',duration)
    p=suite._load_project(pid);group=p['compositionGroups'][0]
    if custom:
        lane=copy.deepcopy(next(x for x in group['sequence']['tracks'] if x['trackId']=='video'))
        lane.update(trackId='internal_extra',name='Internal 2',index=len(group['sequence']['tracks']))
        group['sequence']['tracks'].append(lane);suite._save_project(p)
    t.refresh();tid='internal_extra' if custom else 'video'
    return next(row for row in t.displayTracks if row.get('compositionPath')==[group['groupId']] and row.get('sourceTrackId')==tid)


@pytest.mark.parametrize('mode,start,root,duration',[('forward',1,.5,.4),('reverse',2.6,.5,.4),('ramp',1.6,.8,.2)])
def test_drop_visible_entry_uses_parent_clock_and_one_history(suite,mode,start,root,duration):
    pid,t,_=fixture(suite,mode)
    try:
        row=target(suite,pid,t);before=suite._load_project(pid);disk=suite._project_path(pid).read_bytes()
        plan=t.previewAssetDrop(row['trackId'],'drop_new',root)
        assert plan['valid'],plan
        assert plan['timelineStart']==pytest.approx(root) and plan['duration']==pytest.approx(duration)
        assert suite._project_path(pid).read_bytes()==disk
        assert t.commitAssetDrop(plan)
        after=suite._load_project(pid);new=next(c for c in after['clips'] if c['assetId']=='drop_new')
        assert new['timelineStart']==pytest.approx(start) and new['sourceStart']==0 and new['sourceEnd']==.4
        assert after['tracks']==before['tracks'] and after['compositionGroups']==before['compositionGroups']
        assert new['compositionGroupIds']==[row['compositionPath'][0]]
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert t.selectedClipId==new['clipId']
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


def test_custom_internal_track_is_preserved_without_creating_a_root_lane(suite):
    pid,t,_=fixture(suite)
    try:
        row=target(suite,pid,t,custom=True);roots=copy.deepcopy(suite._load_project(pid)['tracks'])
        plan=t.previewAssetDrop(row['trackId'],'drop_new',.5);assert plan['valid'],plan
        assert t.commitAssetDrop(plan)
        p=suite._load_project(pid);clip=next(c for c in p['clips'] if c['assetId']=='drop_new')
        assert clip['trackId']=='internal_extra' and p['tracks']==roots
        assert any(c['clipId']==clip['clipId'] for r in t.displayTracks if r['trackId']==row['trackId'] for c in r['clips'])
        assert t.undoLast().get('ok') and t.redoLast().get('ok')
        assert next(c for c in suite._load_project(pid)['clips'] if c['clipId']==clip['clipId'])['trackId']=='internal_extra'
    finally:t.deleteLater()


@pytest.mark.parametrize('reason',['leaf-lock','parent-lock','stale','tampered','outside','transition'])
def test_source_drop_refusals_preserve_current_project_and_history(suite,reason):
    pid,t,_=fixture(suite,'forward')
    try:
        row=target(suite,pid,t,duration=.4)
        p=suite._load_project(pid)
        if reason=='leaf-lock':next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['locked']=True
        if reason=='parent-lock':p['compositionGroups'][0]['parent']['locked']=True
        if reason=='transition':max(p['clips'],key=lambda c:c['timelineStart'])['transitionIn']=dict(type='fade',duration=.3)
        if reason in ('leaf-lock','parent-lock','transition'):suite._save_project(p);t.refresh()
        plan=t.previewAssetDrop(row['trackId'],'drop_new',10 if reason=='outside' else .5)
        if reason=='stale':
            assert plan['valid'];p=suite._load_project(pid);p['name']='external';suite._save_project(p)
        elif reason=='tampered':assert plan['valid'];plan['trackId']='video'
        else:assert not plan['valid'],plan
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not t.commitAssetDrop(plan)
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:t.deleteLater()


@pytest.mark.parametrize('inside',[False,True])
def test_drop_selects_the_actual_owner_level(suite,inside):
    from tests.test_composition_track_domains import wrap_again
    pid,t,_=fixture(suite,'reverse')
    try:
        outer,inner=wrap_again(suite,pid,t);_inject_asset(suite,pid,'drop_new','video',.4);t.refresh()
        path=[outer,inner] if inside else [outer]
        row=next(r for r in t.displayTracks if r.get('compositionPath')==path and r.get('sourceTrackId')=='video')
        plan=t.previewAssetDrop(row['trackId'],'drop_new',.5);assert plan['valid'],plan
        assert t.commitAssetDrop(plan)
        new=next(c for c in suite._load_project(pid)['clips'] if c['assetId']=='drop_new')
        assert new['compositionGroupIds']==list(reversed(path))
        assert new['timelineStart']==pytest.approx(2.6 if inside else .5)
    finally:t.deleteLater()


def test_custom_av_members_validate_and_survive_cut_history_in_the_source_domain(suite):
    import uuid
    from editor_core.av_links import validate_project
    pid,t,cid=fixture(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0];tracks=g['sequence']['tracks']
        for kind,tid in [('video','custom_video'),('voice','custom_voice')]:
            lane=copy.deepcopy(next(x for x in tracks if x['kind']==kind));lane.update(trackId=tid,index=len(tracks));tracks.append(lane)
        visual=next(c for c in p['clips'] if c['clipId']==cid);link=uuid.uuid4().hex
        visual.update(trackId='custom_video',audioLinked=False,avLinkId=link,avLinkRole='video')
        audio=copy.deepcopy(visual);audio.update(clipId=uuid.uuid4().hex,track='voice',trackId='custom_voice',mediaComponent='audio',avLinkRole='audio')
        p['clips'].append(audio);next(a for a in p['assets'] if a['assetId']==visual['assetId'])['hasAudio']=True
        roots=copy.deepcopy(p['tracks']);suite._save_project(p);t.refresh();p=suite._load_project(pid);validate_project(p)
        assert p['tracks']==roots and next(c for c in p['clips'] if c['clipId']==cid)['trackId']=='custom_video'
        m=t.compositionMemberViews(audio['clipId']);v=next(v for v in m['views'] if v['clipId']==audio['clipId'])
        assert t.splitCompositionView(audio['clipId'],v['viewId'],.5,m['contextToken'])
        after=suite._load_project(pid);validate_project(after)
        assert {c['trackId'] for c in after['clips'] if c.get('avLinkId')}=={'custom_video','custom_voice'}
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==p['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


def test_first_asset_can_be_dropped_in_an_empty_mapped_canvas(suite):
    pid,t,_=fixture(suite)
    try:
        row=target(suite,pid,t);p=suite._load_project(pid);p['clips']=[];suite._save_project(p);t.refresh()
        plan=t.previewAssetDrop(row['trackId'],'drop_new',.5);assert plan['valid'],plan
        assert t.commitAssetDrop(plan)
        p=suite._load_project(pid);assert len(p['clips'])==1 and p['clips'][0]['assetId']=='drop_new'
        assert p['clips'][0]['timelineStart']==pytest.approx(1)
        assert t.duration==pytest.approx(3)
    finally:t.deleteLater()


def test_audio_drop_has_its_own_source_track_and_reverse_entry(suite):
    pid,t,_=fixture(suite,'reverse')
    try:
        _inject_asset(suite,pid,'audio_new','audio',.4);t.refresh()
        row=next(r for r in t.displayTracks if r.get('compositionPath') and r.get('sourceTrackId')=='voice')
        before=suite._load_project(pid)
        plan=t.previewAssetDrop(row['trackId'],'audio_new',.5);assert plan['valid'],plan
        assert t.commitAssetDrop(plan)
        p=suite._load_project(pid);new=next(c for c in p['clips'] if c['assetId']=='audio_new')
        assert new['track']=='voice' and new['trackId']=='voice' and new['timelineStart']==pytest.approx(2.6)
        assert p['tracks']==before['tracks'] and p['compositionGroups']==before['compositionGroups']
    finally:t.deleteLater()
