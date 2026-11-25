import copy
import pytest
from tests.test_timeline import ctl as ctl,_inject_video_asset,_add_clip
from editor_suite import ClipPatch,SequenceNest
from editor_core.transcript_ranges import intervals,point
from editor_core.group_composition import sequence_source_clock


def setup(data,**patch):
    suite,controller,pid=data;aid=_inject_video_asset(suite,pid,duration=20);_add_clip(controller,'video',aid,5)
    clip=suite.get_project(pid)['clips'][0];suite.patch_clip(pid,clip['clipId'],ClipPatch(expectedRevision=suite.get_project(pid)['revision'],**patch));controller.refresh()
    return suite,controller,pid,aid


@pytest.mark.parametrize('patch,expected',[({'reverse':True},[(21,22)]),({'speed':2},[(6.5,7)]),({'reverse':True,'speed':2},[(13,13.5)]),({'speedRamp':[{'t':0,'speed':1},{'t':2,'speed':2}]},[(7.5,8)])])
def test_asset_phrase_uses_piecewise_render_clock(ctl,patch,expected):
    suite,controller,pid,aid=setup(ctl,**patch)
    assert intervals(suite._load_project(pid),aid,3,4)==pytest.approx(expected)
    raw=controller._transcript_spans(aid,3,4)[0];assert raw['start']==pytest.approx(expected[0][0]) and raw['duration']==pytest.approx(expected[0][1]-expected[0][0])
    assert point(suite._load_project(pid),aid,3)==pytest.approx(expected[0][1] if patch.get('reverse') else expected[0][0])


def test_asset_phrase_duplicate_occurrences_one_undo_and_atomic_lock(ctl):
    suite,controller,pid,aid=setup(ctl,reverse=True)
    _add_clip(controller,'video',aid,26)
    before=copy.deepcopy(suite.get_project(pid)['clips'])
    assert controller.deleteTranscriptRange(aid,3,4)
    after=copy.deepcopy(suite.get_project(pid)['clips']);assert len(after)==4
    assert controller.undoLast()['ok'];assert suite.get_project(pid)['clips']==before
    assert controller.redoLast()['ok'];assert suite.get_project(pid)['clips']==after
    assert controller.undoLast()['ok'];p=suite.get_project(pid)
    suite.patch_clip(pid,p['clips'][0]['clipId'],ClipPatch(expectedRevision=p['revision'],locked=True));controller.refresh()
    original=suite._project_path(pid).read_bytes()
    assert not controller.deleteTranscriptRange(aid,3,4);assert suite._project_path(pid).read_bytes()==original


def test_asset_phrase_nested_reverse_parent_maps_original_file(ctl):
    suite,controller,pid,aid=setup(ctl,speed=2)
    p=suite.get_project(pid);suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[p['clips'][0]['clipId']],name='child'))
    p=suite.get_project(pid);suite.patch_clip(pid,p['clips'][0]['clipId'],ClipPatch(expectedRevision=p['revision'],reverse=True,speed=2,timelineStart=1));controller.refresh()
    assert intervals(suite._load_project(pid),aid,3,4)==pytest.approx([(5,5.25)])
    before=copy.deepcopy(suite.get_project(pid)['clips']);assert controller.deleteTranscriptRange(aid,3,4)
    assert sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(5.75)
    assert controller.undoLast()['ok'] and suite.get_project(pid)['clips']==before

def test_asset_phrase_rendered_splice_nested_reverse_two_occurrences(audio_scene):
    import subprocess,json,hashlib
    import numpy as np
    from editor_suite import ClipCreate

    suite,pid,_,base=audio_scene;folder=base/'phrase-media';folder.mkdir();source=folder/'authored.mkv'
    subprocess.run([suite.ffmpeg,'-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=4','-f','lavfi','-i','aevalsrc=0.1*sin(2*PI*(660*t+40*t*t)):s=48000:d=4','-c:v','ffv1','-c:a','pcm_s16le',str(source)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    aid=suite.add_local_file(pid,source)['assetId'];p=suite._load_project(pid);p['clips']=[];suite._save_project(p)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=.2,sourceEnd=3.8,timelineStart=.2,speed=1.5))
    p=suite.get_project(pid);suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[p['clips'][0]['clipId']],name='Timed child'))
    p=suite._load_project(pid);parent=p['clips'][0];parent.update(timelineStart=.3,reverse=True,speed=1.25)
    clone=copy.deepcopy(parent);clone.update(clipId='second-parent',timelineStart=3);p['clips'].append(clone);suite._save_project(p)
    expected=intervals(suite._load_project(pid),aid,1.175,1.55);assert np.allclose(expected,[(1.5,1.7),(4.2,4.4)],atol=1e-9)
    from desktop.controllers.timeline_controller import TimelineController
    controller=TimelineController(suite);controller.setProjectId(pid)
    def render(label):
        target=folder/(label+'.nut');work=folder/label;work.mkdir()
        command,duration=suite._render_command(suite._load_project(pid),target,profile='quality',encoder='cpu',work_dir=work,spec=dict(resolution='480p',container='mp4'))
        command[command.index('-c:v')+1]='ffv1';command[command.index('-c:a')+1]='pcm_f32le'
        for option in ('-preset','-crf','-b:a','-movflags'):
            if option in command:
                n=command.index(option);del command[n:n+2]
        n=max(i for i,v in enumerate(command) if v=='-f');command[n+1]='nut';command[1:1]=['-filter_complex_threads','1']
        subprocess.run(command,capture_output=True,check=True,timeout=50,creationflags=subprocess.CREATE_NO_WINDOW)
        def decode(options):return subprocess.run([suite.ffmpeg,'-v','error','-i',str(target),*options,'-'],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW).stdout
        rgb=np.frombuffer(decode(['-an','-pix_fmt','rgb24','-f','rawvideo']),dtype=np.uint8).reshape(-1,480,854,3)
        audio=np.frombuffer(decode(['-vn','-ac','1','-ar','48000','-f','f32le']),dtype='<f4')
        return rgb,audio,target,duration
    try:
        before=render('before');assert controller.deleteTranscriptRange(aid,1.175,1.55);after=render('after')
        rgb=before[0];audio=before[1]
        for start,end in reversed([(1.5,1.7),(4.2,4.4)]):
            a=round(start*30);b=round(end*30);rgb=np.concatenate([rgb[:a],rgb[b:]])
            a=round(start*48000);b=round(end*48000);audio=np.concatenate([audio[:a],audio[b:]])
        assert after[0].shape==rgb.shape
        err=float(np.abs(after[0].astype(float)-rgb.astype(float)).mean());assert err<.01,err
        assert len(after[1])==len(audio)
        rms=float(np.sqrt(np.mean((after[1]-audio)**2)));assert rms<.0001,rms
        assert controller.undoLast()['ok'];undo=render('undo');assert np.array_equal(before[0],undo[0]) and np.array_equal(before[1],undo[1])
        assert controller.redoLast()['ok'];redo=render('redo');assert np.array_equal(after[0],redo[0]) and np.array_equal(after[1],redo[1])
        (folder/'result.json').write_text(json.dumps(dict(status='passed',ranges=expected,pixelError=err,pcmRmsError=rms,frames=len(after[0]),audioSamples=len(after[1]),files={str(x[2]):hashlib.sha256(x[2].read_bytes()).hexdigest() for x in (before,after,undo,redo)}),indent=2),encoding='utf-8')
    finally:controller.sourceFrames.shutdown()

from tests.test_sequence_transcript_audio import audio_scene as audio_scene

@pytest.mark.parametrize('muting',['freeze','ramp'])
def test_sampled_silence_keeps_fragment_duration(muting,tmp_path):
    from editor_core.video_sampling import ensure_sampling_window
    from editor_core.render_graph import build_audio_sources
    from editor_core.temporal_map import ClipTimeMap
    c=dict(track='video',sourceStart=0,sourceEnd=4,duration=4,speed=1,reverse=False,freeze=muting=='freeze')
    if muting=='ramp':c['speedRamp']=[dict(t=0,speed=1),dict(t=1,speed=2)]
    ensure_sampling_window(c);original=c['frameSamplingWindow'];original.update(start=.2,end=.6)
    # Use the same authoritative temporal projection as edit trims.
    from editor_core.video_sampling import _project_timing
    from editor_core.video_sampling import SamplingWindow
    timing=_project_timing(SamplingWindow(original['timing'],.2,.6,ClipTimeMap.from_clip(original['timing']).output_duration),.2,.6,rate=1)
    c.update(timing)
    import subprocess,numpy as np
    from app.bootstrap import resolve_ffmpeg
    filters,labels=build_audio_sources([c])
    result=subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','anullsrc=r=16000:cl=mono:d=4','-filter_complex',';'.join(filters),'-map','['+labels[0]+']','-f','f32le','-'],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    samples=np.frombuffer(result.stdout,dtype='<f4')
    assert len(samples)==6400 and not np.any(samples)

@pytest.mark.parametrize('reverse',[False,True])
def test_standalone_audio_fragment_keeps_original_tempo_history(audio_scene,reverse):
    import subprocess,numpy as np
    from editor_core.video_sampling import ensure_sampling_window
    from editor_core.render_graph import build_audio_sources
    suite,_,_,_=audio_scene
    original=dict(track='voice',sourceStart=0,sourceEnd=4,duration=4,speed=1.5,reverse=reverse,volume=.25)
    fragment=copy.deepcopy(original);ensure_sampling_window(fragment);assert fragment.get('frameSamplingWindow')
    suite._trim_source_window(fragment,.8,1.2)
    def samples(spec):
        filters,labels=build_audio_sources([spec])
        result=subprocess.run([suite.ffmpeg,'-v','error','-f','lavfi','-i','aevalsrc=0.1*sin(2*PI*(660*t+40*t*t)):s=48000:d=4','-filter_complex',';'.join(filters),'-map','['+labels[0]+']','-f','f32le','-'],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
        return np.frombuffer(result.stdout,dtype='<f4')
    whole=samples(original);part=samples(fragment)
    assert len(part)==19200 and np.array_equal(part,whole[38400:57600])
