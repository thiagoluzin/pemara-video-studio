"""Atomic multicam overwrites preserve clip remainders, lanes and locks."""
import pytest
from tests.test_multicam import suite as suite, _multicam_dois_angulos, _rev
from editor_core.common import ClipCreate,ClipPatch,TrackPatch,TrackCreate,MulticamCut,MulticamAngleCut,EditorSuiteError


def seed(suite):
    pid,mc=_multicam_dois_angulos(suite,dur1=10,dur2=10)
    suite.add_clip(pid,ClipCreate(expectedRevision=_rev(suite,pid),track='video',assetId='camfake01',sourceStart=0,sourceEnd=8,volume=.25))
    old=suite.get_project(pid)['clips'][0]
    return pid,mc,old


def cut(suite,pid,mc,**kw):
    spec=MulticamCut(expectedRevision=_rev(suite,pid),multicamId=mc['multicamId'],cuts=[MulticamAngleCut(angleId=mc['angles'][1]['angleId'],start=2,duration=2)],**kw)
    return suite.multicam_cut(pid,spec)['project']


def test_multicam_preserves_retimed_head_tail_and_gain(suite):
    pid,mc,old=seed(suite)
    project=cut(suite,pid,mc)
    kept=sorted([c for c in project['clips'] if c['assetId']=='camfake01'],key=lambda c:c['timelineStart'])
    assert [(c['timelineStart'],c['sourceStart'],c['sourceEnd'],c['volume']) for c in kept]==[(0,0,2,.25),(4,4,8,.25)]
    assert kept[0]['clipId']==old['clipId']


@pytest.mark.parametrize('lock',['clip','track'])
def test_multicam_refuses_locks_without_writing(suite,lock):
    pid,mc,old=seed(suite)
    if lock=='clip':suite.patch_clip(pid,old['clipId'],ClipPatch(expectedRevision=_rev(suite,pid),locked=True))
    else:suite.patch_track(pid,'video',TrackPatch(expectedRevision=_rev(suite,pid),locked=True))
    before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:cut(suite,pid,mc)
    assert exc.value.code in ('CLIP_LOCKED','TRACK_LOCKED')
    assert suite._project_path(pid).read_bytes()==before


def test_multicam_only_overwrites_the_explicit_destination_lane(suite):
    pid,mc,_=seed(suite)
    p=suite.add_track(pid,TrackCreate(expectedRevision=_rev(suite,pid),kind='video',name='V2'))
    tid=next(t['trackId'] for t in p['tracks'] if t['name']=='V2')
    suite.add_clip(pid,ClipCreate(expectedRevision=_rev(suite,pid),track='video',trackId=tid,assetId='camfake01',sourceStart=0,sourceEnd=8))
    before=[c for c in suite.get_project(pid)['clips'] if c['trackId']==tid]
    after=cut(suite,pid,mc,trackId='video')
    assert [c for c in after['clips'] if c['trackId']==tid]==before


def test_multicam_never_clamps_an_unavailable_camera_to_unrelated_footage(suite):
    pid,mc=_multicam_dois_angulos(suite,dur1=10,dur2=6,sync='outpoint')
    before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:cut(suite,pid,mc)
    assert exc.value.code=='MULTICAM_SOURCE_RANGE'
    assert suite._project_path(pid).read_bytes()==before


def enrich(suite,pid):
    with suite.lock:
        p=suite._load_project(pid)
        for asset in p['assets']:
            asset.update(hasAudio=True,audioStreams=[{'ordinal':0},{'ordinal':1}])
        for source in p['multicam']:
            for angle in source['angles']:angle['audioStream']=0
        suite._save_project(p)


def test_master_audio_mapping_cursor_and_shared_undo_redo(suite):
    from editor_core.edit_commands import EditCommandManager,SetMulticamCommand,ApplyMulticamCommand
    from copilot.task_groups import get_history
    pid,mc,_=seed(suite);enrich(suite,pid)
    manager=EditCommandManager(suite,get_history(suite));original=suite.list_multicam(pid)['items'][0]
    manager.execute(pid,SetMulticamCommand(source_id=mc['multicamId'],changes={'audioMode':'master',
        'masterAngleId':mc['angles'][0]['angleId'],'masterAudioStream':1,
        'angles':[{'angleId':mc['angles'][1]['angleId'],'offset':1,'inPoint':.5,'outPoint':8}]}))
    configured=suite.list_multicam(pid)['items'][0]
    before=suite.get_project(pid)['clips']
    manager.execute(pid,ApplyMulticamCommand(source_id=mc['multicamId'],at_seconds=5,cuts=[
        {'angleId':mc['angles'][0]['angleId'],'start':2,'duration':1},
        {'angleId':mc['angles'][1]['angleId'],'start':3,'duration':1}]))
    after=suite.get_project(pid)['clips'];new=[c for c in after if c.get('multicamId')]
    video=sorted([c for c in new if c['track']=='video'],key=lambda c:c['timelineStart'])
    audio=[c for c in new if c['track']=='voice']
    assert [(c['timelineStart'],c['sourceStart'],c['sourceEnd']) for c in video]==[(5,2,3),(6,2.5,3.5)]
    assert all(not c['audioLinked'] for c in video)
    assert len(audio)==1 and (audio[0]['timelineStart'],audio[0]['sourceStart'],audio[0]['sourceEnd'],audio[0]['audioStream'])==(5,2,4,1)
    assert get_history(suite).states(pid)['index']==2
    manager.undo(pid);assert suite.get_project(pid)['clips']==before
    assert suite.list_multicam(pid)['items'][0]==configured
    manager.redo(pid);assert suite.get_project(pid)['clips']==after
    manager.undo(pid);manager.undo(pid)
    assert suite.get_project(pid)['clips']==before
    assert suite.list_multicam(pid)['items'][0]==original


def test_atomic_second_cut_refusal_keeps_json_and_history(suite):
    from editor_core.edit_commands import EditCommandManager,ApplyMulticamCommand
    from copilot.task_groups import get_history
    pid,mc,old=seed(suite)
    suite.patch_clip(pid,old['clipId'],ClipPatch(expectedRevision=_rev(suite,pid),locked=True))
    before=suite._project_path(pid).read_bytes();history=get_history(suite)
    command=ApplyMulticamCommand(source_id=mc['multicamId'],cuts=[
        {'angleId':mc['angles'][0]['angleId'],'start':8,'duration':1},
        {'angleId':mc['angles'][1]['angleId'],'start':2,'duration':1}])
    with pytest.raises(EditorSuiteError):EditCommandManager(suite,history).execute(pid,command)
    assert suite._project_path(pid).read_bytes()==before and history.states(pid)['index']==0


def test_master_noncontiguous_cuts_preserve_linked_picture_and_audio_in_the_gap(suite):
    from editor_core.common import SourceAVAssembly,MulticamPatch
    pid,mc=_multicam_dois_angulos(suite,dur1=10,dur2=10);enrich(suite,pid)
    suite.assemble_source_av(pid,SourceAVAssembly(expectedRevision=_rev(suite,pid),assetId='camfake01',
        track='video',trackId='video',audioTrackId='voice',sourceStart=0,sourceEnd=8,atSeconds=0,mode='overwrite'))
    suite.patch_multicam(pid,mc['multicamId'],MulticamPatch(expectedRevision=_rev(suite,pid),audioMode='master',masterAngleId=mc['angles'][0]['angleId'],masterAudioStream=1))
    result=suite.multicam_cut(pid,MulticamCut(expectedRevision=_rev(suite,pid),multicamId=mc['multicamId'],cuts=[
        MulticamAngleCut(angleId=mc['angles'][1]['angleId'],start=1,duration=1),
        MulticamAngleCut(angleId=mc['angles'][1]['angleId'],start=4,duration=1)]))['project']
    gap=[c for c in result['clips'] if c.get('avLinkId') and c['timelineStart']==2]
    assert len(gap)==2 and {c['track'] for c in gap}=={'video','voice'}
    assert all(c['sourceStart']==2 and c['sourceEnd']==4 for c in gap)
    assert len([c for c in result['clips'] if c.get('multicamRole')=='masterAudio'])==2


def test_settings_invalid_late_angle_and_stale_revision_never_write(suite):
    from editor_core.common import MulticamPatch
    pid,mc,_=seed(suite);before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError):
        suite.patch_multicam(pid,mc['multicamId'],MulticamPatch(expectedRevision=_rev(suite,pid),angles=[
            {'angleId':mc['angles'][0]['angleId'],'offset':2},{'angleId':mc['angles'][1]['angleId'],'outPoint':11}]))
    assert suite._project_path(pid).read_bytes()==before
    with pytest.raises(EditorSuiteError):suite.patch_multicam(pid,mc['multicamId'],MulticamPatch(expectedRevision=1,audioMode='none'))
    assert suite._project_path(pid).read_bytes()==before


def test_master_audio_lane_lock_is_atomic(suite):
    from editor_core.common import MulticamPatch
    pid,mc,_=seed(suite);enrich(suite,pid)
    suite.patch_multicam(pid,mc['multicamId'],MulticamPatch(expectedRevision=_rev(suite,pid),audioMode='master',masterAngleId=mc['angles'][0]['angleId'],masterAudioStream=1))
    suite.patch_track(pid,'voice',TrackPatch(expectedRevision=_rev(suite,pid),locked=True))
    before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:cut(suite,pid,mc)
    assert exc.value.code=='TRACK_LOCKED' and suite._project_path(pid).read_bytes()==before


def test_audio_sync_refuses_silence_and_pre_cancel_without_fabricating_offsets(tmp_path):
    import threading
    from tests.test_multicam_sync import _write_wav
    from editor_core.multicam_sync import audio_sync_points
    from app.bootstrap import resolve_ffmpeg
    a=tmp_path/'silêncio.wav';_write_wav(a,[0]*16000)
    with pytest.raises(EditorSuiteError) as exc:audio_sync_points(resolve_ffmpeg(),[a,a],seconds=2)
    assert exc.value.code=='AUDIO_SYNC_AMBIGUOUS'
    event=threading.Event();event.set()
    with pytest.raises(EditorSuiteError) as exc:audio_sync_points(resolve_ffmpeg(),[a,a],seconds=2,cancelled=event)
    assert exc.value.code=='CANCELLED'
