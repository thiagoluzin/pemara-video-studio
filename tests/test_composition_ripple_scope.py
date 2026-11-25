"""Source ripple must not confuse equal track IDs in unrelated clocks."""
import copy
import uuid
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from copilot.task_groups import get_history

suite=shared_suite


def seed(suite):
    pid,t,cid=fixture(suite);p=suite._load_project(pid)
    c=copy.deepcopy(p['clips'][0]);c.update(clipId=uuid.uuid4().hex,timelineStart=5);c.pop('compositionGroupIds')
    p['clips'].append(c);suite._save_project(p);t.refresh()
    return pid,t,cid,c['clipId']


def test_ripple_delete_member_keeps_root_clips_and_owner_window_exact(suite):
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);assert t.rippleDeleteClip(cid)
        q=suite._load_project(pid)
        assert next(c for c in q['clips'] if c['clipId']==root_id)==next(c for c in p['clips'] if c['clipId']==root_id)
        assert q['compositionGroups']==p['compositionGroups']
        tail=next(c for c in q['clips'] if c.get('compositionGroupIds'))
        assert tail['timelineStart']==0 and tail['sourceStart']==2
        assert q['revision']==p['revision']+1 and get_history(suite).states(pid)['index']==1
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==p['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==q['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('operation',['delete','trim','gap'])
def test_sync_lock_is_local_to_source_and_atomic(suite,operation):
    from editor_core.common import ClipRippleTrim
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0]
        if operation=='gap':
            next(c for c in p['clips'] if c.get('compositionGroupIds') and c['clipId']!=cid)['timelineStart']=3
            g['sourceCanvasDuration']=5;g['parent'].update(sourceStart=0,sourceEnd=5,duration=5)
        for track,start in [('music',3),('sfx',3)]:
            c=copy.deepcopy(p['clips'][0]);c.update(clipId=uuid.uuid4().hex,track=track,trackId=track,timelineStart=start,sourceStart=0,sourceEnd=.5,duration=.5)
            p['clips'].append(c)
        next(x for x in g['sequence']['tracks'] if x['trackId']=='music')['syncLock']=True
        # A root lane with the same ID must never participate in this source.
        root=copy.deepcopy(p['clips'][-2]);root.update(clipId=uuid.uuid4().hex,timelineStart=8);root.pop('compositionGroupIds')
        p['clips'].append(root);next(x for x in p['tracks'] if x['trackId']=='music')['syncLock']=True
        suite._save_project(p);t.refresh();before=suite._load_project(pid)
        if operation=='delete':assert t.rippleDeleteClip(cid);delta=-2
        elif operation=='trim':
            suite.ripple_trim(pid,cid,ClipRippleTrim(expectedRevision=before['revision'],edge='end',atSeconds=1,useSyncLock=True));t.refresh();delta=-1
        else:
            t.setPlayhead(2.5);assert t.rippleDeleteGapUnderPlayhead();delta=-1
        after=suite._load_project(pid);old={c['clipId']:c for c in before['clips']};new={c['clipId']:c for c in after['clips']}
        assert new[root['clipId']]==old[root['clipId']] and new[root_id]==old[root_id]
        for c in before['clips']:
            if c.get('compositionGroupIds') and c['track'] in ('music','sfx'):
                assert new[c['clipId']]['timelineStart']==pytest.approx(c['timelineStart']+(delta if c['track']=='music' else 0))
        assert after['compositionGroups']==before['compositionGroups']
        assert after['revision']==before['revision']+1
    finally:t.deleteLater()


def test_root_ripple_moves_whole_owner_without_changing_its_source(suite):
    from editor_core.group_composition import composition_context
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0]
        assert t.moveCompositionGroup(g['groupId'],2)
        p=suite._load_project(pid);root=next(c for c in p['clips'] if c['clipId']==root_id)
        root.update(timelineStart=0,sourceStart=0,sourceEnd=1,duration=1)
        suite._save_project(p);t.refresh();before=suite._load_project(pid)
        old=composition_context(before['compositionGroups'][0],[c for c in before['clips'] if c.get('compositionGroupIds')])[0]
        assert t.rippleDeleteClip(root_id)
        after=suite._load_project(pid);new=composition_context(after['compositionGroups'][0],after['clips'])[0]
        assert after['compositionGroups'][0]['timelineOrigin']==1
        assert old['clips']==new['clips']
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert suite._load_project(pid)['compositionGroups']==before['compositionGroups']
    finally:t.deleteLater()


def test_ripple_owner_delete_closes_its_parent_namespace(suite):
    from tests.test_composition_track_domains import wrap_again
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);p['clips']=[c for c in p['clips'] if c['clipId']!=root_id];suite._save_project(p);t.refresh()
        outer,inner=wrap_again(suite,pid,t);ref='@owner:'+outer+'/'+inner
        assert t.selectComposition(ref) and t.rippleDeleteSelected()
        q=suite._load_project(pid);assert not q['clips'] and not q['compositionGroups'][0]['sequence']['compositionGroups']
        assert q['compositionGroups'][0]['parent']['duration']==3
        assert t.undoLast().get('ok') and t.selectedCompositionId==ref
    finally:t.deleteLater()


def test_late_locked_follower_refuses_whole_source_edit(suite):
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);tail=next(c for c in p['clips'] if c.get('compositionGroupIds') and c['clipId']!=cid);tail['locked']=True
        suite._save_project(p);t.refresh();before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        assert not t.rippleDeleteClip(cid)
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:t.deleteLater()


def test_positive_ripple_trim_splits_an_overlapping_owner_into_live_fragments(suite):
    from editor_core.common import ClipRippleTrim
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0]
        lane=copy.deepcopy(next(x for x in p['tracks'] if x['trackId']=='video'))
        lane.update(trackId='ripple_v2',index=len(p['tracks']),syncLock=True);p['tracks'].append(lane);g['parent']['trackId']='ripple_v2'
        assert t.moveCompositionGroup(g['groupId'],.5)
        p=suite._load_project(pid);g=p['compositionGroups'][0];g['parent']['trackId']='ripple_v2';p['tracks'].append(lane)
        head=next(c for c in p['clips'] if c['clipId']==root_id);head.update(timelineStart=0,sourceStart=0,sourceEnd=1,duration=1)
        suite._save_project(p);t.refresh();before=suite._load_project(pid)
        suite.ripple_trim(pid,root_id,ClipRippleTrim(expectedRevision=before['revision'],edge='end',atSeconds=2,useSyncLock=True))
        q=suite._load_project(pid);assert len(q['compositionGroups'])==2
        fragments=sorted(q['compositionGroups'],key=lambda g:g['timelineOrigin'])
        assert [g['timelineOrigin'] for g in fragments]==[.5,2]
        assert [(g['parent']['sourceStart'],g['parent']['sourceEnd']) for g in fragments]==[(.5,1),(1,3.5)]
        assert len(q['clips'])==5 and len({c['clipId'] for c in q['clips']})==5
        assert all('frameSamplingWindow' in g['parent'] for g in fragments)
    finally:t.deleteLater()


def test_mixed_sources_close_independently_with_one_history_entry(suite):
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
        assert t.selectComposition(gid) and t.duplicateSelected()
        q=suite._load_project(pid);other=next(g for g in q['compositionGroups'] if g['groupId']!=gid)
        second=min((c for c in q['clips'] if (c.get('compositionGroupIds') or [None])[-1]==other['groupId']),key=lambda c:c['timelineStart'])['clipId']
        t.selectClip(cid);t.addToSelection(second);before=suite._load_project(pid);index=get_history(suite).states(pid)['index']
        assert t.rippleDeleteSelected();after=suite._load_project(pid)
        assert after['compositionGroups']==before['compositionGroups']
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==index+1
        assert next(c for c in after['clips'] if c['clipId']==root_id)==next(c for c in before['clips'] if c['clipId']==root_id)
        assert len([c for c in after['clips'] if c.get('compositionGroupIds')])==2
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
    finally:t.deleteLater()


def test_owner_ripple_trim_follows_same_parent_namespace(suite):
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
        assert t.selectComposition(gid);t.setProperty('rippleTrimEnabled',True)
        before=suite._load_project(pid);capture=t.beginCompositionOwnerTemporal(gid,'extend');assert capture['ok']
        assert t.applyTemporalEdit(capture['token'],2,'end')
        after=suite._load_project(pid)
        assert after['compositionGroups'][0]['parent']['sourceEnd']==2.5
        assert next(c for c in after['clips'] if c['clipId']==root_id)['timelineStart']==4
        assert t.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert suite._load_project(pid)['clips']==before['clips']
    finally:t.deleteLater()


def test_moving_legacy_owner_with_ripple_does_not_freeze_its_duration(suite):
    pid,t,cid,root_id=seed(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0];gid=g['groupId']
        g.pop('windowMode');g.pop('sourceCanvasDuration',None);suite._save_project(p);t.refresh()
        assert t.moveCompositionGroup(gid,2)
        p=suite._load_project(pid);head=next(c for c in p['clips'] if c['clipId']==root_id)
        head.update(timelineStart=0,sourceStart=0,sourceEnd=1,duration=1);suite._save_project(p);t.refresh()
        assert t.rippleDeleteClip(root_id)
        q=suite._load_project(pid);moved=q['compositionGroups'][0]
        assert moved['timelineOrigin']==1 and 'windowMode' not in moved
        assert t.selectedCompositionId==''
    finally:t.deleteLater()
