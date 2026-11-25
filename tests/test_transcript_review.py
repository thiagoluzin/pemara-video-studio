"""Focused safety and shared-history contracts for reviewed transcripts."""
import copy
import wave
import pytest
from app.bootstrap import create_suite,shutdown_suite
from editor_core.transcript_edit import capture,edit_word,apply
from editor_suite import ProjectCreate,TrackPatch
from editor_core.common import EditorSuiteError
from copilot.task_groups import get_history

@pytest.fixture
def scene(tmp_path):
    wav=tmp_path/'speech.wav'
    with wave.open(str(wav),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0\0'*48000)
    suite=create_suite(tmp_path/'suite');pid=suite.create_project(ProjectCreate(name='Review'))['projectId'];aid=suite.add_local_file(pid,wav)['assetId']
    transcript=dict(language='pt',segments=[dict(start=0,end=2,text='Olá mundo',words=[dict(start=.1,end=.5,text='Olá'),dict(start=.8,end=1.5,text='mundo')])])
    suite.save_transcript(pid,aid,suite.get_project(pid)['revision'],transcript)
    yield suite,pid,aid,wav
    shutdown_suite(suite)

def test_word_edit_and_history_preserve_other_asset_fields(scene):
    suite,pid,aid,wav=scene;original=wav.read_bytes();old=copy.deepcopy(suite._asset(suite._load_project(pid),aid)['transcript']);ctx=capture(suite,pid,aid)
    edit_word(suite,ctx,0,1,'Brasil',.9,1.6)
    changed=copy.deepcopy(suite._asset(suite._load_project(pid),aid)['transcript']);seg=changed['segments'][0]
    assert seg['text']=='Olá Brasil' and seg['words'][1]['start']==.9 and seg['words'][1]['end']==1.6
    history=get_history(suite);history.undo(suite,pid);assert suite._asset(suite._load_project(pid),aid)['transcript']==old
    history.redo(suite,pid);assert suite._asset(suite._load_project(pid),aid)['transcript']==changed
    assert wav.read_bytes()==original

@pytest.mark.parametrize('change',['revision','source','transcript'])
def test_stale_draft_never_changes_project(scene,change):
    suite,pid,aid,_=scene;ctx=capture(suite,pid,aid);p=suite._load_project(pid)
    if change=='source':suite._asset(p,aid)['mediaGeneration']='relinked'
    elif change=='transcript':suite._asset(p,aid)['transcript']['segments'][0]['text']='Other correction'
    else:p['name']='Unrelated edit'
    suite._save_project(p);path=suite._project_path(pid);before=path.read_bytes()
    with pytest.raises(EditorSuiteError,match='mudou'):edit_word(suite,ctx,0,1,'Brasil',.9,1.6)
    assert path.read_bytes()==before

def test_reviewed_application_uses_corrected_words_and_one_undo(scene):
    suite,pid,aid,_=scene;edit_word(suite,capture(suite,pid,aid),0,1,'Brasil',.9,1.6)
    original=copy.deepcopy(suite.get_project(pid)['clips']);result=apply(suite,capture(suite,pid,aid),2,'word');p=suite.get_project(pid)
    assert len(result['captionClipIds'])==2
    assert [(c['text'],c['timelineStart']) for c in p['clips'] if c['track']=='caption']==[('Olá',2.1),('Brasil',2.9)]
    assert len({c['trackId'] for c in p['clips'] if c['track']=='caption'})==1
    history=get_history(suite);history.undo(suite,pid);assert suite.get_project(pid)['clips']==original
    history.redo(suite,pid);assert suite.get_project(pid)['clips']==p['clips']
    assert suite.get_transcript(pid,aid)['segments'][0]['words'][1]['text']=='Brasil'

def test_locked_caption_lane_and_bad_word_are_atomic(scene):
    suite,pid,aid,_=scene;apply(suite,capture(suite,pid,aid),0,'segment');p=suite.get_project(pid);tid=next(t['trackId'] for t in p['tracks'] if t['kind']=='caption')
    suite.patch_track(pid,tid,TrackPatch(expectedRevision=p['revision'],locked=True));before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as err:apply(suite,capture(suite,pid,aid),0,'segment')
    assert err.value.code=='TRACK_LOCKED' and suite._project_path(pid).read_bytes()==before
    with pytest.raises(EditorSuiteError):edit_word(suite,capture(suite,pid,aid),0,1,'Bad',.2,1.6)
    assert suite._project_path(pid).read_bytes()==before

@pytest.mark.parametrize('kind',['human','relink'])
def test_late_asr_must_not_overwrite_new_human_transcript_or_relinked_source(scene,monkeypatch,kind):
    from editor_suite import CaptionCreate
    suite,pid,aid,wav=scene;original=copy.deepcopy(suite._load_project(pid));segments=copy.deepcopy(suite.get_transcript(pid,aid)['segments'])
    job=suite._create_job(pid,'analysis','Focused publication guard')
    def prepare(job_id,project,spec,output):
        output.write_bytes(wav.read_bytes());return True
    monkeypatch.setattr(suite,'_prepare_caption_audio',prepare)
    def transcribe(*args,**kwargs):
        current=suite._load_project(pid);asset=suite._asset(current,aid)
        if kind=='human':asset['transcript']['segments'][0]['text']='Correção humana posterior'
        else:asset['mediaGeneration']='new-source'
        suite._save_project(current)
        return dict(language='pt',segments=segments)
    monkeypatch.setattr(suite,'_transcribe_cpu',transcribe)
    spec=CaptionCreate(expectedRevision=original['revision'],source='asset',assetId=aid,mode='analyze').model_dump()
    suite._captions_worker(job['jobId'],pid,spec,original,'.')
    assert suite.get_job(job['jobId'])['status']=='failed'
    assert suite.get_job(job['jobId'])['error']['code']==('TRANSCRIPT_CHANGED' if kind=='human' else 'TRANSCRIPT_SOURCE_CHANGED')
    if kind=='human':assert suite.get_transcript(pid,aid)['segments'][0]['text']=='Correção humana posterior'
    else:assert suite._asset(suite._load_project(pid),aid)['mediaGeneration']=='new-source'


def test_ten_millisecond_word_times_are_not_extended_when_applied(scene):
    suite,pid,aid,_=scene;edit_word(suite,capture(suite,pid,aid),0,0,'Olá!',.1,.11)
    apply(suite,capture(suite,pid,aid),1,'word');clip=next(c for c in suite.get_project(pid)['clips'] if c['track']=='caption')
    assert clip['timelineStart']==1.1 and clip['duration']==pytest.approx(.01)


def test_sub_ten_millisecond_correction_is_explicitly_refused(scene):
    suite,pid,aid,_=scene;before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError,match='10 milissegundos'):edit_word(suite,capture(suite,pid,aid),0,0,'Olá!',.1,.101)
    assert suite._project_path(pid).read_bytes()==before


def test_caption_time_boundaries_keep_half_open_edges_with_float_clock():
    import math,re
    from editor_core.caption_style import build_caption_filters,DEFAULT_CAPTION_STYLE
    fragment=build_caption_filters('Olá!',DEFAULT_CAPTION_STYLE,text_paths=['x.txt'],start=1.1,end=1.11)[0]
    start,end=map(float,re.search(r"gte\(t,([^)]*)\)\*lt\(t,([^)]*)\)",fragment).groups())
    assert start<=1100000*1e-6<end
    assert not math.nextafter(1.11,-math.inf)<end
