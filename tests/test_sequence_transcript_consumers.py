"""Program transcript consumers use the rendered clock, not the chronological ruler."""
import copy
import pytest
from PySide6.QtGui import QGuiApplication
from desktop.controllers.timeline_controller import TimelineController
from desktop.controllers.caption_controller import CaptionController
from editor_core.group_composition import sequence_source_clock
from editor_core.render_graph import to_output_time
from editor_core.transcript_edit import extract_program
from editor_core.sequence_transcript import capture
from editor_core.common import EditorSuiteError
from copilot.task_groups import get_history
from tests.test_sequence_transcript_audio import audio_scene as audio_scene
from tests.test_sequence_transcript_review import publish


def scene(data):
    suite,pid,_,_=data;p=suite._load_project(pid);base=p['clips'][0];p['clips']=[]
    for index in range(2):
        c=copy.deepcopy(base);c.update(clipId='consumer-'+str(index),sourceStart=0,sourceEnd=2,duration=2,speed=1,timelineStart=index*2,volume=1,transitionIn={'type':'fade','duration':.5} if index else None);p['clips'].append(suite._normalize_clip(p,c))
    suite._save_project(p);publish(suite,pid,[dict(start=2.4,end=2.6,text='Frase',words=[dict(start=2.4,end=2.6,text='Frase')])],3.5)
    return suite,pid


@pytest.mark.parametrize('moment',[1.4,1.5,1.6,2.4])
def test_phrase_navigation_preserves_program_time(audio_scene,moment):
    app=QGuiApplication.instance() or QGuiApplication([])
    assert app is not None
    suite,pid=scene(audio_scene);timeline=TimelineController(suite);timeline.setProjectId(pid);caption=CaptionController(suite);caption.setProjectId(pid)
    try:
        assert caption.loadTranscript('');caption.phraseFound.connect(timeline.setPlayhead);caption.gotoPhrase(moment)
        assert to_output_time(timeline.playhead,sequence_source_clock(suite._load_project(pid)).time_map)==pytest.approx(moment)
        errors=[];caption.errorOccurred.connect(errors.append);old=timeline.playhead
        p=suite._load_project(pid);p['clips'][0]['volume']=.6;suite._save_project(p);caption.gotoPhrase(.3)
        assert timeline.playhead==old and errors
    finally:timeline.sourceFrames.shutdown()


def test_program_phrase_delete_tail_and_history(audio_scene):
    suite,pid=scene(audio_scene);before=copy.deepcopy(suite.get_project(pid)['clips'])
    extract_program(suite,capture(suite,pid),2.4,2.6);after=copy.deepcopy(suite.get_project(pid)['clips'])
    assert sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(3.3)
    # The right-hand source resumes 0.2s later, at the same Program cut.
    tail=max(after,key=lambda c:c['timelineStart']);assert tail['sourceStart']==pytest.approx(1.1)
    history=get_history(suite);history.undo(suite,pid);assert suite.get_project(pid)['clips']==before
    history.redo(suite,pid);assert suite.get_project(pid)['clips']==after


def test_overlap_delete_keeps_caption_lane_and_one_history_group(audio_scene):
    suite,pid=scene(audio_scene);before=copy.deepcopy(suite.get_edit_state(pid))
    extract_program(suite,capture(suite,pid),1.4,1.6)
    after=copy.deepcopy(suite.get_edit_state(pid))
    assert sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(3.3)
    history=get_history(suite);history.undo(suite,pid)
    assert suite.get_edit_state(pid)['clips']==before['clips']
    history.redo(suite,pid)
    assert suite.get_edit_state(pid)['clips']==after['clips']




def test_program_phrase_cut_matches_independent_decoded_splice(audio_scene):
    import subprocess,json,hashlib
    import numpy as np
    suite,pid=scene(audio_scene);folder=audio_scene[3]/'consumer-media';folder.mkdir()
    source=folder/'authored.mkv'
    subprocess.run([suite.ffmpeg,'-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=2','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-f','lavfi','-i','aevalsrc=0.1*sin(2*PI*(990*t+50*t*t)):s=48000:d=2','-map','0:v','-map','1:a','-map','2:a','-c:v','ffv1','-c:a','pcm_s16le',str(source)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    aid=suite.add_local_file(pid,source)['assetId'];p=suite._load_project(pid)
    for c in p['clips']:c['assetId']=aid
    suite._save_project(p);publish(suite,pid,[dict(start=2.4,end=2.6,text='Frase',words=[dict(start=2.4,end=2.6,text='Frase')])],3.5)
    def render(label):
        target=folder/(label+'.nut');work=folder/label;work.mkdir()
        command,_=suite._render_command(suite._load_project(pid),target,profile='quality',encoder='cpu',work_dir=work,spec=dict(resolution='480p',container='mp4'))
        command[command.index('-c:v')+1]='ffv1';command[command.index('-c:a')+1]='pcm_f32le'
        for option in ('-preset','-crf','-b:a','-movflags'):
            if option in command:
                n=command.index(option);del command[n:n+2]
        n=max(i for i,v in enumerate(command) if v=='-f');command[n+1]='nut';command[1:1]=['-filter_complex_threads','1']
        subprocess.run(command,capture_output=True,check=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
        def decode(options):return subprocess.run([suite.ffmpeg,'-v','error','-i',str(target),*options,'-'],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW).stdout
        rgb=np.frombuffer(decode(['-an','-pix_fmt','rgb24','-f','rawvideo']),dtype=np.uint8).reshape(-1,480,854,3)
        audio=np.frombuffer(decode(['-vn','-ac','1','-ar','48000','-f','f32le']),dtype='<f4')
        return rgb,audio,target
    original=render('before');extract_program(suite,capture(suite,pid),2.4,2.6);edited=render('after')
    expected=np.concatenate([original[0][:72],original[0][78:]])
    assert edited[0].shape==expected.shape
    pixel_error=float(np.abs(edited[0].astype(float)-expected.astype(float)).mean());assert pixel_error<.01,pixel_error
    expected_audio=np.concatenate([original[1][:115200],original[1][124800:]])
    assert len(edited[1])==len(expected_audio)
    rms=float(np.sqrt(np.mean((edited[1]-expected_audio)**2)));assert rms<.0001,rms
    history=get_history(suite);history.undo(suite,pid);undo=render('undo');history.redo(suite,pid);redo=render('redo')
    assert np.array_equal(original[0],undo[0]) and np.array_equal(original[1],undo[1])
    assert np.array_equal(edited[0],redo[0]) and np.array_equal(edited[1],redo[1])
    report=dict(status='passed',programInterval=[2.4,2.6],removedFrames=list(range(72,78)),pixelMeanError=pixel_error,pcmRmsError=rms,frames=len(edited[0]),files={str(x[2]):hashlib.sha256(x[2].read_bytes()).hexdigest() for x in (original,edited,undo,redo)})
    (folder/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
