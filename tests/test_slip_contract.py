"""Negative/positive Slip contract diagnostics; not yet an approved feature."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from editor_core.av_links import validate_project
from editor_core.common import (ClipCreate, ClipPatch, ClipSlip, EditorSuiteError,
                               SourceAVAssembly, TrackPatch)
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_multi_edit_atomicity_core import two_pairs

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


def create_target(bilingual, linked):
    suite, pid, asset, _ = bilingual
    revision = suite.get_project(pid)['revision']
    if linked:
        before = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=revision,
            assetId=asset['assetId'], audioTrackId='voice', audioStream=1,
            sourceStart=.3, sourceEnd=1.5, atSeconds=.2))
    else:
        suite.add_clip(pid, ClipCreate(expectedRevision=revision, track='video',
            assetId=asset['assetId'], sourceStart=.3, sourceEnd=1.5,
            timelineStart=.2, speed=2, volume=.25, audioStream=1, label='Slip legado'))
        before = suite.get_project(pid)
    return suite, pid, before


def observe(suite, pid, clip_id, delta, record_property, expected_revision=None):
    path = suite._project_path(pid)
    before_bytes = path.read_bytes()
    before = suite.get_project(pid)
    error = None
    try:
        suite.slip_clip(pid, clip_id, ClipSlip(
            expectedRevision=before['revision'] if expected_revision is None else expected_revision,
            delta=delta))
    except EditorSuiteError as exc:
        error = exc.code
    after = suite.get_project(pid)
    record_property('slip_observation', json.dumps({
        'error_code':error, 'before_sha256':hashlib.sha256(before_bytes).hexdigest(),
        'after_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'bytes_changed':path.read_bytes()!=before_bytes,
        'before_revision':before['revision'],'after_revision':after['revision'],
        'before_clips':before['clips'],'after_clips':after['clips'],
    },ensure_ascii=False))
    return before, after, before_bytes, error


@pytest.mark.parametrize('delta,window',[(.1,(.4,1.6)),(-.1,(.2,1.4)),(-100,(0,1.2))])
def test_legacy_unlocked_slip_preserves_output_and_properties(bilingual, record_property, delta, window):
    suite, pid, before = create_target(bilingual,False)
    original = before['clips'][0]
    old, after, _, error = observe(suite,pid,original['clipId'],delta,record_property)
    assert error is None, error
    result = after['clips'][0]
    assert (result['sourceStart'],result['sourceEnd']) == pytest.approx(window)
    fields = ('timelineStart','duration','speed','track','trackId','volume','audioStream','label','clipId')
    assert {k:result.get(k) for k in fields} == {k:original.get(k) for k in fields}
    assert after['revision']==old['revision']+1


@pytest.mark.parametrize('lock',['clip','track'])
def test_legacy_locked_slip_refuses_without_writing(bilingual,record_property,lock):
    suite,pid,before = create_target(bilingual,False)
    target = before['clips'][0]
    if lock=='clip':
        suite.patch_clip(pid,target['clipId'],ClipPatch(expectedRevision=before['revision'],locked=True))
    else:
        suite.patch_track(pid,target['trackId'],TrackPatch(expectedRevision=before['revision'],locked=True))
    _,_,data,error = observe(suite,pid,target['clipId'],.1,record_property)
    assert error==('CLIP_LOCKED' if lock=='clip' else 'TRACK_LOCKED'), error
    assert suite._project_path(pid).read_bytes()==data


@pytest.mark.parametrize('member',[0,1])
def test_slip_either_linked_member_moves_both_windows_once(bilingual,record_property,member):
    suite,pid,before = create_target(bilingual,True)
    old,after,_,error = observe(suite,pid,before['clips'][member]['clipId'],.1,record_property)
    assert error is None, error
    validate_project(after)
    assert len(after['clips'])==2 and after['revision']==old['revision']+1
    for a,b in zip(before['clips'],after['clips'],strict=True):
        assert (b['sourceStart'],b['sourceEnd'])==pytest.approx((.4,1.6))
        assert {k:v for k,v in a.items() if k not in ('sourceStart','sourceEnd')} == {
            k:v for k,v in b.items() if k not in ('sourceStart','sourceEnd')}


@pytest.mark.parametrize('lock',['clip','track'])
def test_linked_locked_partner_refuses_before_mutation(bilingual,record_property,lock):
    suite,pid,before = create_target(bilingual,True)
    video,audio = before['clips']
    if lock=='clip':
        suite.patch_clip(pid,audio['clipId'],ClipPatch(expectedRevision=before['revision'],locked=True))
    else:
        suite.patch_track(pid,audio['trackId'],TrackPatch(expectedRevision=before['revision'],locked=True))
    _,_,data,error = observe(suite,pid,video['clipId'],.1,record_property)
    assert error==('CLIP_LOCKED' if lock=='clip' else 'TRACK_LOCKED'), error
    assert suite._project_path(pid).read_bytes()==data


@pytest.mark.parametrize('linked',[False,True])
def test_stale_slip_revision_preserves_project(bilingual,record_property,linked):
    suite,pid,before = create_target(bilingual,linked)
    _,_,data,error = observe(suite,pid,before['clips'][0]['clipId'],.1,record_property,
                           expected_revision=before['revision']-1)
    assert error is not None
    assert suite._project_path(pid).read_bytes()==data


@pytest.mark.parametrize('linked',[False,True])
def test_slip_clamps_at_source_end_as_one_window(bilingual,linked):
    suite,pid,before = create_target(bilingual,linked)
    asset = bilingual[2]
    suite.slip_clip(pid,before['clips'][0]['clipId'],ClipSlip(expectedRevision=before['revision'],delta=100))
    after = suite.get_project(pid)
    validate_project(after)
    for clip in after['clips']:
        assert clip['sourceEnd']==pytest.approx(asset['duration'])
        assert clip['sourceStart']==pytest.approx(asset['duration']-1.2)
        assert clip['timelineStart']==.2


@pytest.mark.parametrize('member',[0,1])
def test_slip_retains_reverse_speed_and_member_local_properties(bilingual,member):
    suite,pid,before = create_target(bilingual,True)
    before = suite.patch_clip(pid,before['clips'][member]['clipId'],
                             ClipPatch(expectedRevision=before['revision'],speed=2,reverse=True))
    suite.slip_clip(pid,before['clips'][member]['clipId'],ClipSlip(expectedRevision=before['revision'],delta=.1))
    after = suite.get_project(pid)
    for old,new in zip(before['clips'],after['clips'],strict=True):
        assert {k:v for k,v in old.items() if k not in ('sourceStart','sourceEnd')} == {
            k:v for k,v in new.items() if k not in ('sourceStart','sourceEnd')}
        assert (new['sourceStart'],new['sourceEnd'])==pytest.approx((.4,1.6))


@pytest.mark.parametrize('linked',[False,True])
def test_slip_real_disk_failure_preserves_bytes_and_existing_redo(bilingual,monkeypatch,linked):
    from copilot.task_groups import get_history
    from editor_core.edit_commands import EditCommandManager,SetClipFieldsCommand
    suite,pid,before = create_target(bilingual,linked)
    cid = before['clips'][-1]['clipId']
    manager = EditCommandManager(suite,get_history(suite))
    manager.execute(pid,SetClipFieldsCommand(clip_id=cid,fields={'volume':.4}))
    manager.undo(pid)
    revision = suite.get_project(pid)['revision']
    path = suite._project_path(pid)
    data = path.read_bytes()
    replace = os.replace

    def refuse(src,dst):
        if Path(dst)==path:
            raise OSError('Synthetic Slip diagnostic: durable project replacement refused')
        return replace(src,dst)

    with monkeypatch.context() as patch:
        patch.setattr(os,'replace',refuse)
        with pytest.raises(OSError):
            suite.slip_clip(pid,cid,ClipSlip(expectedRevision=revision,delta=.1))
    assert path.read_bytes()==data and manager.can_redo(pid) and not manager.can_undo(pid)
    manager.redo(pid)
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['volume']==.4


@pytest.mark.parametrize('damage',['missing_partner','role'])
def test_slip_damaged_relation_is_refused_without_writing(bilingual,damage):
    suite,pid,before = create_target(bilingual,True)
    path = suite._project_path(pid)
    document = json.loads(path.read_bytes())
    audio = before['clips'][1]['clipId']
    for view in [document,*document.get('sequences',[])]:
        if damage=='missing_partner':
            view['clips']=[c for c in view.get('clips',[]) if c['clipId']!=audio]
        else:
            for clip in view.get('clips',[]):
                if clip['clipId']==audio:
                    clip['avLinkRole']='video'
    path.write_text(json.dumps(document),encoding='utf-8')
    data = path.read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.slip_clip(pid,before['clips'][0]['clipId'],
                        ClipSlip(expectedRevision=before['revision'],delta=.1))
    assert error.value.code=='INVALID_AV_LINK' and path.read_bytes()==data


def test_slip_pair_in_nondefault_tracks_preserves_every_other_target(bilingual):
    suite,pid,first,second = two_pairs(bilingual)
    before = suite.get_project(pid)
    suite.slip_clip(pid,second[1]['clipId'],ClipSlip(expectedRevision=before['revision'],delta=.1))
    after = suite.get_project(pid)
    validate_project(after)
    first_ids = {c['clipId'] for c in first}
    assert [c for c in before['clips'] if c['clipId'] in first_ids] == [
        c for c in after['clips'] if c['clipId'] in first_ids]
    for clip in after['clips']:
        if clip['clipId'] not in first_ids:
            assert (clip['sourceStart'],clip['sourceEnd'])==pytest.approx((.4,1.6))
