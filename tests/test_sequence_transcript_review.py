"""Program-time transcript review, shared scoped history and root-clock placement."""
import copy
import subprocess
import json
import hashlib
import numpy as np
import pytest
from editor_core.program_audio import signature
from editor_core.sequence_transcript import capture
from editor_core.transcript_edit import publish_analysis,edit_word,apply
from editor_core.common import EditorSuiteError
from editor_core.caption_delivery import output_segments
from copilot.task_groups import get_history
from tests.test_sequence_transcript_audio import audio_scene as audio_scene


def publish(suite,pid,segments,duration):
    project=suite._load_project(pid);job=suite._create_job(pid,'analysis','Program transcript fixture')
    spec=dict(source='project',expectedRevision=project['revision'],_programSignature=signature(suite,project),_preparedDuration=duration)
    analysis=dict(analysisId=job['jobId'],projectId=pid,source='project',segments=segments,language='pt',sourceRevision=project['revision'])
    publish_analysis(suite,job['jobId'],pid,spec,copy.deepcopy(project),analysis,'local-model')
    return job['jobId']


def test_sequence_word_history_and_application_use_program_clock(audio_scene):
    suite,pid,aid,_=audio_scene
    publish(suite,pid,[dict(start=.3,end=.75,text='Olá mundo',words=[dict(start=.32,end=.5,text='Olá'),dict(start=.55,end=.7,text='mundo')])],.8)
    old=copy.deepcopy(capture(suite,pid)['transcript']);edit_word(suite,capture(suite,pid),0,1,'Brasil',.56,.72);new=copy.deepcopy(capture(suite,pid)['transcript']);assert new['segments'][0]['text']=='Olá Brasil'
    history=get_history(suite);history.undo(suite,pid);assert capture(suite,pid)['transcript']==old
    history.redo(suite,pid);assert capture(suite,pid)['transcript']==new
    before=copy.deepcopy(suite.get_project(pid)['clips']);apply(suite,capture(suite,pid),0,'word');p=suite.get_project(pid)
    assert [(c['text'],c['timelineStart']) for c in p['clips'] if c['track']=='caption']==[('Olá',.32),('Brasil',.56)]
    assert capture(suite,pid)['transcript']==new
    history.undo(suite,pid);assert suite.get_project(pid)['clips']==before
    history.redo(suite,pid);assert suite.get_project(pid)['clips']==p['clips']


def test_program_change_refuses_stale_transcript_without_writing(audio_scene):
    suite,pid,_,_=audio_scene;publish(suite,pid,[dict(start=.3,end=.75,text='Olá',words=[dict(start=.32,end=.5,text='Olá')])],.8);ctx=capture(suite,pid)
    p=suite._load_project(pid);p['clips'][0]['volume']=.7;suite._save_project(p);before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as err:edit_word(suite,ctx,0,0,'Brasil',.32,.5)
    assert err.value.code=='TRANSCRIPT_SEQUENCE_CHANGED' and suite._project_path(pid).read_bytes()==before


def test_word_undo_targets_original_sequence_while_another_is_open(audio_scene):
    suite,pid,_,_=audio_scene;publish(suite,pid,[dict(start=.3,end=.75,text='Olá',words=[dict(start=.32,end=.5,text='Olá')])],.8);old=copy.deepcopy(capture(suite,pid)['transcript']);sid=suite._load_project(pid)['activeSequenceId']
    edit_word(suite,capture(suite,pid),0,0,'Brasil',.32,.5)
    p=suite._load_project(pid);p['sequences'].append(dict(sequenceId='other',name='Other',clips=[],tracks=copy.deepcopy(p['tracks']),settings=copy.deepcopy(p['settings']),compositionGroups=[]));p.update(activeSequenceId='other',clips=[],compositionGroups=[]);suite._save_project(p)
    get_history(suite).undo(suite,pid);p=suite._load_project(pid)
    assert p['activeSequenceId']=='other' and p['clips']==[] and p['sequenceTranscripts'][sid]['transcript']=={k:v for k,v in old.items() if k!='assetId'}


def test_caption_interval_crossing_fade_alias_maps_back_to_same_program_times(audio_scene):
    suite,pid,aid,_=audio_scene;p=suite._load_project(pid);base=p['clips'][0];p['clips']=[]
    for index in range(2):
        item=copy.deepcopy(base);item.update(clipId=str(index),sourceStart=0,sourceEnd=2,duration=2,speed=1,timelineStart=index*2,volume=1,transitionIn={'type':'fade','duration':.5} if index else None);p['clips'].append(item)
    suite._save_project(p);publish(suite,pid,[dict(start=1.4,end=1.6,text='Borda',words=[dict(start=1.4,end=1.6,text='Borda')])],3.5)
    apply(suite,capture(suite,pid),0,'word');p=suite._load_project(pid);cue=next(c for c in p['clips'] if c['track']=='caption');assert cue['timelineStart']==pytest.approx(1.4) and cue['duration']==pytest.approx(.7)
    rows=output_segments(p);assert rows[0]['start']==pytest.approx(1.4) and rows[0]['end']==pytest.approx(1.6)
    folder=suite._project_dir(pid)/'caption-clock-proof';folder.mkdir();output=folder/'fade-caption.mp4'
    command,_=suite._render_command(p,output,profile='quality',encoder='cpu',work_dir=folder,spec=dict(resolution='480p',container='mp4'))
    subprocess.run(command,capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    frames=subprocess.run([suite.ffmpeg,'-v','error','-i',str(output),'-an','-pix_fmt','gray','-f','rawvideo','-'],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    image=np.frombuffer(frames,dtype=np.uint8).reshape(-1,480,854);counts=(image>180).sum(axis=(1,2));active=np.where(counts>20)[0].tolist()
    assert active==list(range(42,48)),active
    (folder/'result.json').write_text(json.dumps(dict(status='program_alias_caption_media_passed',frames=len(image),activeFrames=active,programInterval=[1.4,1.6],chronologicalInterval=[cue['timelineStart'],cue['timelineStart']+cue['duration']],output=str(output),outputSha256=hashlib.sha256(output.read_bytes()).hexdigest())),encoding='utf-8')


@pytest.mark.parametrize('kind',['unrelated','mix','human','cancel'])
def test_program_analysis_publication_protects_new_edits_and_cancellation(audio_scene,monkeypatch,kind):
    import wave
    from editor_suite import ClipCreate
    suite,pid,aid,folder=audio_scene;segments=[dict(start=.3,end=.75,text='Olá',words=[dict(start=.32,end=.5,text='Olá')])]
    publish(suite,pid,segments,.8);snapshot=copy.deepcopy(suite._load_project(pid));job=suite._create_job(pid,'analysis','Publication guard');before=suite._project_path(pid).read_bytes()
    def prepare(job_id,project,spec,output):
        with wave.open(str(output),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0\0'*12800)
        return True
    monkeypatch.setattr(suite,'_prepare_caption_audio',prepare)
    def transcribe(*args,**kwargs):
        if kind=='unrelated':suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',text='Edição visual',timelineStart=0,duration=1))
        elif kind=='mix':
            p=suite._load_project(pid);p['clips'][0]['volume']=.9;suite._save_project(p)
        elif kind=='human':edit_word(suite,capture(suite,pid),0,0,'Brasil',.32,.5)
        else:suite.cancel_job(job['jobId'])
        return dict(language='pt',segments=copy.deepcopy(segments))
    monkeypatch.setattr(suite,'_transcribe_cpu',transcribe)
    spec=dict(source='project',mode='analyze',expectedRevision=snapshot['revision'],_programSignature=signature(suite,snapshot));suite._captions_worker(job['jobId'],pid,spec,snapshot,'local-model');result=suite.get_job(job['jobId'])
    if kind=='unrelated':assert result['status']=='completed' and any(c.get('text')=='Edição visual' for c in suite.get_project(pid)['clips'])
    elif kind=='cancel':assert result['status']=='canceled' and suite._project_path(pid).read_bytes()==before
    else:
        assert result['status']=='failed' and result['error']['code']==('TRANSCRIPT_CHANGED' if kind=='human' else 'TRANSCRIPT_SEQUENCE_CHANGED')
        if kind=='human':assert capture(suite,pid)['transcript']['segments'][0]['words'][0]['text']=='Brasil'


def test_default_normalization_and_visual_settings_do_not_invalidate_program_transcript(audio_scene):
    suite,pid,_,_=audio_scene;publish(suite,pid,[dict(start=.3,end=.75,text='Olá',words=[dict(start=.32,end=.5,text='Olá')])],.8);old=capture(suite,pid)['sourceKey']
    p=suite._load_project(pid);p['tracks']=[suite._normalize_track(t) for t in p['tracks']];p['settings']['stillImageDuration']=4.;p['settings']['width']=640
    for child in p['sequences']:child['tracks']=[suite._normalize_track(t) for t in child['tracks']]
    suite._save_project(p);assert capture(suite,pid)['sourceKey']==old

def test_one_click_program_captions_use_program_clock_after_fade(audio_scene,monkeypatch):
    import wave
    suite,pid,aid,_=audio_scene;p=suite._load_project(pid);base=p['clips'][0];p['clips']=[]
    for index in range(2):
        c=copy.deepcopy(base);c.update(clipId=str(index),sourceStart=0,sourceEnd=2,duration=2,speed=1,timelineStart=index*2,volume=1,transitionIn={'type':'fade','duration':.5} if index else None);p['clips'].append(c)
    suite._save_project(p);snapshot=copy.deepcopy(suite._load_project(pid));job=suite._create_job(pid,'captions','One click')
    def prepare(job_id,project,spec,output):
        with wave.open(str(output),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0\0'*56000)
        return True
    monkeypatch.setattr(suite,'_prepare_caption_audio',prepare)
    monkeypatch.setattr(suite,'_transcribe_cpu',lambda *a,**k:dict(language='pt',segments=[dict(start=2.4,end=2.6,text='Borda')]))
    spec=dict(source='project',mode='apply',expectedRevision=snapshot['revision'],_programSignature=signature(suite,snapshot),granularity='segment',replaceExisting=False)
    suite._captions_worker(job['jobId'],pid,spec,snapshot,'local-model');assert suite.get_job(job['jobId'])['status']=='completed'
    rows=output_segments(suite._load_project(pid));assert rows[0]['start']==pytest.approx(2.4) and rows[0]['end']==pytest.approx(2.6)

@pytest.mark.parametrize('kind',['unrelated','locked','cancel','human'])
def test_one_click_caption_commit_guards_and_concurrent_editing(audio_scene,monkeypatch,kind):
    import wave
    from editor_suite import ClipCreate,TrackPatch
    suite,pid,aid,_=audio_scene
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='caption',text='Existente',timelineStart=.1,duration=.2))
    p=suite._load_project(pid);caption=next(c for c in p['clips'] if c['track']=='caption');caption['generatedBy']='offline_cpu_asr';suite._save_project(p);snapshot=copy.deepcopy(suite._load_project(pid));job=suite._create_job(pid,'captions','Direct commit guard');before=suite._project_path(pid).read_bytes()
    def prepare(job_id,project,spec,output):
        with wave.open(str(output),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0\0'*12800)
        return True
    monkeypatch.setattr(suite,'_prepare_caption_audio',prepare)
    def transcribe(*args,**kwargs):
        if kind=='unrelated':suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',text='Durante job',timelineStart=0,duration=.5))
        elif kind=='locked':
            p=suite.get_project(pid);tid=next(t['trackId'] for t in p['tracks'] if t['kind']=='caption');suite.patch_track(pid,tid,TrackPatch(expectedRevision=p['revision'],locked=True))
        elif kind=='human':
            p=suite._load_project(pid);next(c for c in p['clips'] if c['clipId']==caption['clipId'])['text']='Correção humana';suite._save_project(p)
        else:suite.cancel_job(job['jobId'])
        return dict(language='pt',segments=[dict(start=.32,end=.6,text='Nova')])
    monkeypatch.setattr(suite,'_transcribe_cpu',transcribe)
    spec=dict(source='project',mode='apply',expectedRevision=snapshot['revision'],_programSignature=signature(suite,snapshot),granularity='segment',replaceExisting=True)
    suite._captions_worker(job['jobId'],pid,spec,snapshot,'local-model');result=suite.get_job(job['jobId']);current=suite.get_project(pid)
    if kind=='unrelated':assert result['status']=='completed' and any(c.get('text')=='Durante job' for c in current['clips']) and any(c.get('text')=='Nova' for c in current['clips'])
    elif kind=='cancel':assert result['status']=='canceled' and suite._project_path(pid).read_bytes()==before
    else:
        assert result['status']=='failed' and result['error']['code']==('TRACK_LOCKED' if kind=='locked' else 'TRANSCRIPT_CAPTIONS_CHANGED')
        assert any(c.get('text')==('Existente' if kind=='locked' else 'Correção humana') for c in current['clips'])
