"""Interval assembly targets one explicit source namespace."""
import copy
import uuid
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.composition_tracks import track_view_id

suite=shared_suite


def seed(suite,mode='forward'):
    pid,t,cid=fixture(suite,mode);p=suite._load_project(pid);gid=p['compositionGroups'][0]['groupId']
    root=copy.deepcopy(p['clips'][0]);root.update(clipId=uuid.uuid4().hex,timelineStart=6);root.pop('compositionGroupIds');p['clips'].append(root)
    suite._save_project(p);t.refresh()
    return pid,t,cid,gid,root['clipId'],track_view_id([gid],'video')


@pytest.mark.parametrize('mode',['forward','reverse'])
@pytest.mark.parametrize('operation',['insert','overwrite'])
def test_source_range_assembly_preserves_root_and_requested_visible_entry(suite,mode,operation):
    pid,t,cid,gid,root_id,track=seed(suite,mode)
    try:
        before=suite._load_project(pid);ids={c['clipId'] for c in before['clips']}
        method=t.insertAssetRange if operation=='insert' else t.overwriteAssetRange
        assert method('vidfake01',track,.5,0,.5)
        q=suite._load_project(pid)
        assert next(c for c in q['clips'] if c['clipId']==root_id)==next(c for c in before['clips'] if c['clipId']==root_id)
        assert q['compositionGroups']==before['compositionGroups'] and q['revision']==before['revision']+1
        new=[c for c in q['clips'] if c['clipId'] not in ids and c['sourceStart']==0 and c['sourceEnd']==.5]
        assert len(new)==1 and new[0]['compositionGroupIds']==[gid]
        model=t.compositionMemberViews(new[0]['clipId']);rows=[v for v in model['views'] if v['clipId']==new[0]['clipId']]
        assert min(v['timelineStart'] for v in rows)==pytest.approx(.5)
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast().get('ok')
        redone=suite._load_project(pid)['clips']
        if redone!=q['clips']:
            import json
            from pathlib import Path
            Path('artifacts/interval_source_20261101/diff-'+operation+'-'+mode+'.json').write_text(json.dumps(dict(before=q['clips'],after=redone),indent=2),encoding='utf-8')
        assert redone==q['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('mode',['forward','reverse'])
def test_source_extract_scopes_markers_and_undo(suite,mode):
    pid,t,cid,gid,root_id,track=seed(suite,mode)
    try:
        p=suite._load_project(pid);p['markers']=[dict(markerId='rootmark',time=6,label='ROOT')]
        p['compositionGroups'][0]['sequence']['markers']=[dict(markerId='sourcemark',time=3,label='Fonte')]
        suite._save_project(p);t.refresh();before=suite._load_project(pid)
        first=t._interval_target(track,.5);last=t._interval_target(track,1)
        assert t.extractSourceRange(track,.5,.5)
        after=suite._load_project(pid)
        assert after['markers']==before['markers']
        assert after['compositionGroups'][0]['sequence']['markers'][0]['time']==pytest.approx(2.5)
        assert after['compositionGroups'][0]['parent']==before['compositionGroups'][0]['parent']
        assert next(c for c in after['clips'] if c['clipId']==root_id)==next(c for c in before['clips'] if c['clipId']==root_id)
        assert abs(first['at_seconds']-last['at_seconds'])==pytest.approx(.5)
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
        assert suite._load_project(pid)['compositionGroups']==after['compositionGroups']
    finally:t.deleteLater()


@pytest.mark.parametrize('operation',['insert','overwrite','extract','pair'])
def test_locked_source_parent_refuses_interval_without_write(suite,operation):
    pid,t,cid,gid,root_id,track=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['locked']=True;suite._save_project(p);t.refresh()
        before=suite._load_project(pid);errors=[];t.errorOccurred.connect(errors.append)
        if operation=='extract':ok=t.extractSourceRange(track,.5,.5)
        elif operation=='pair':ok=t.assembleSourceAVRange('vidfake01',track,track_view_id([gid],'voice'),.5,0,.5,0,False)
        else:ok=(t.insertAssetRange if operation=='insert' else t.overwriteAssetRange)('vidfake01',track,.5,0,.5)
        assert not ok and errors and suite._load_project(pid)==before
    finally:t.deleteLater()


def test_pair_rejects_mixed_source_and_root_destinations(suite):
    pid,t,cid,gid,root_id,track=seed(suite)
    try:
        before=suite._load_project(pid)
        assert not t.assembleSourceAVRange('vidfake01',track,'voice',.5,0,.5,0,False)
        assert suite._load_project(pid)==before
    finally:t.deleteLater()


def test_stale_resolved_source_interval_never_writes(suite):
    from editor_core.edit_commands import InsertClipCommand
    from editor_core.common import ClipPatch
    pid,t,cid,gid,root_id,track=seed(suite)
    try:
        target=t._interval_target(track,.5)
        suite.patch_clip(pid,root_id,ClipPatch(expectedRevision=t.revision,volume=.25))
        before=suite._load_project(pid)
        assert not t._execute(InsertClipCommand(**target,asset_id='vidfake01',source_start=0,source_end=.5))
        assert suite._load_project(pid)==before
    finally:t.deleteLater()


@pytest.mark.parametrize('mode',['forward','reverse'])
@pytest.mark.parametrize('overwrite',[False,True])
def test_source_av_pair_is_atomic_local_and_undoable(suite,mode,overwrite):
    pid,t,cid,gid,root_id,track=seed(suite,mode)
    try:
        p=suite._load_project(pid);p['assets'][0]['hasAudio']=True
        p['assets'][0]['audioStreams']=[dict(index=1,ordinal=0,codec='aac',channels=2)]
        suite._save_project(p);t.refresh();before=suite._load_project(pid);ids={c['clipId'] for c in before['clips']}
        assert t.assembleSourceAVRange('vidfake01',track,track_view_id([gid],'voice'),.5,0,.5,0,overwrite)
        q=suite._load_project(pid)
        new=[c for c in q['clips'] if c['clipId'] not in ids and c.get('avLinkId')]
        assert len(new)==2 and new[0]['avLinkId']==new[1]['avLinkId']
        assert all(c['compositionGroupIds']==[gid] for c in new)
        assert {c['track'] for c in new}=={'video','voice'}
        assert q['revision']==before['revision']+1
        assert next(c for c in q['clips'] if c['clipId']==root_id)==next(c for c in before['clips'] if c['clipId']==root_id)
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==q['clips']
    finally:t.deleteLater()


def test_root_extract_fragments_owner_and_moves_root_follower(suite):
    pid,t,cid,gid,root_id,track=seed(suite)
    try:
        before=suite._load_project(pid)
        assert t.extractRange(.5,.5)
        after=suite._load_project(pid)
        assert len(after['compositionGroups'])==2
        assert next(c for c in after['clips'] if c['clipId']==root_id)['timelineStart']==5.5
        assert after['revision']==before['revision']+1
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()
