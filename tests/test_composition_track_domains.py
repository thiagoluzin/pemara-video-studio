"""A track belongs to its composition source, not an unrelated root lane."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture

suite=shared_suite


def test_source_track_gets_its_own_visible_identity_and_gain(suite):
    pid,t,cid=fixture(suite,'reverse')
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
        row=next(x for x in t.displayTracks if x.get('compositionPath')==[gid] and x.get('sourceTrackId')=='video')
        roots=copy.deepcopy(p['tracks']);assert row['trackId']!='video'
        assert t.setTrackVolume(row['trackId'],.25)
        after=suite._load_project(pid)
        assert after['tracks']==roots
        assert next(x for x in after['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['volume']==.25
        assert t.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==p['compositionGroups']
    finally:t.deleteLater()


def test_locked_inner_track_blocks_member_cut_without_writing(suite):
    pid,t,cid=fixture(suite)
    try:
        p=suite._load_project(pid)
        next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['locked']=True
        suite._save_project(p);t.refresh();m=t.compositionMemberViews(cid);r=next(v for v in m['views'] if v['clipId']==cid)
        before=suite._project_path(pid).read_bytes()
        assert not t.splitCompositionView(cid,r['viewId'],.5,m['contextToken'])
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def wrap_again(suite,pid,t):
    import uuid
    from editor_core.group_composition import mapped_flatten_group
    p=suite._load_project(pid);inner=p['compositionGroups'][0]['groupId']
    child=dict(sequenceId=uuid.uuid4().hex,name='Outer source',clips=copy.deepcopy(p['clips']),
        compositionGroups=copy.deepcopy(p['compositionGroups']),tracks=copy.deepcopy(p['tracks']),settings=copy.deepcopy(p['settings']))
    parent=copy.deepcopy(p['compositionGroups'][0]['parent'])
    parent.update(timelineStart=0,sourceStart=0,sourceEnd=3,duration=3,speed=1,reverse=False,effects=[])
    group,members=mapped_flatten_group(child,parent);p['clips']=members;p['compositionGroups']=[group]
    suite._save_project(p);t.refresh();return group['groupId'],inner


@pytest.mark.parametrize('control,value',[('volume',.25),('pan',-.5),('muted',True),('solo',True),('syncLock',True)])
def test_nested_track_controls_only_change_the_named_source(suite,control,value):
    pid,t,_=fixture(suite,'reverse')
    try:
        outer,inner=wrap_again(suite,pid,t);p=suite._load_project(pid)
        rows=[x for x in t.displayTracks if x.get('sourceTrackId')=='video']
        assert len(rows)==2 and len({x['trackId'] for x in rows})==2
        row=next(x for x in rows if x['compositionPath']==[outer,inner]);tid=row['trackId']
        assert all(c['trackId']==tid for c in row['clips'])
        calls={'volume':lambda:t.setTrackVolume(tid,value),'pan':lambda:t.setTrackPan(tid,value),
            'muted':lambda:t.toggleTrackMuted(tid),'solo':lambda:t.toggleTrackSolo(tid),'syncLock':lambda:t.toggleTrackSyncLock(tid)}
        assert calls[control]()
        after=suite._load_project(pid);assert after['tracks']==p['tracks'] and after['clips']==p['clips']
        assert after['compositionGroups'][0]['sequence']['tracks']==p['compositionGroups'][0]['sequence']['tracks']
        leaf=after['compositionGroups'][0]['sequence']['compositionGroups'][0]['sequence']
        assert next(x for x in leaf['tracks'] if x['trackId']=='video')[control]==value
        assert t.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==p['compositionGroups']
        assert t.redoLast().get('ok') and suite._load_project(pid)['compositionGroups']==after['compositionGroups']
    finally:t.deleteLater()


@pytest.mark.parametrize('reason',['stale','ancestor-locked'])
def test_nested_track_patch_rejects_a_changed_or_locked_context_without_writing(suite,reason):
    pid,t,_=fixture(suite,'reverse')
    try:
        outer,inner=wrap_again(suite,pid,t)
        row=next(x for x in t.displayTracks if x.get('compositionPath')==[outer,inner] and x.get('sourceTrackId')=='video')
        p=suite._load_project(pid)
        if reason=='stale':p['name']='external';suite._save_project(p)
        else:
            next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['locked']=True
            suite._save_project(p);t.refresh()
        before=suite._project_path(pid).read_bytes()
        assert not t.setTrackVolume(row['trackId'],.5)
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_legacy_source_without_track_metadata_uses_the_same_defaults_as_the_renderer(suite):
    pid,t,cid=fixture(suite)
    try:
        p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
        p['compositionGroups'][0]['sequence'].pop('tracks');suite._save_project(p);t.refresh()
        row=next(x for x in t.displayTracks if x.get('compositionPath')==[gid] and x.get('sourceTrackId')=='video')
        assert any(c['clipId']==cid for c in row['clips'])
        roots=copy.deepcopy(suite._load_project(pid)['tracks'])
        assert t.setTrackVolume(row['trackId'],.5)
        p=suite._load_project(pid);assert p['tracks']==roots
        assert next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['volume']==.5
    finally:t.deleteLater()
