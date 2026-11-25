"""Real audio preparation must use selected stream and Program timing/mix."""
import copy
import json
import subprocess
import wave
import numpy as np
import pytest
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg
from editor_suite import ProjectCreate,ClipCreate

@pytest.fixture
def audio_scene(tmp_path):
    source=tmp_path/'dual.mkv';ff=resolve_ffmpeg()
    subprocess.run([ff,'-v','error','-f','lavfi','-i','color=black:s=160x90:r=30:d=2','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-f','lavfi','-i','sine=frequency=990:sample_rate=48000:duration=2','-map','0:v','-map','1:a','-map','2:a','-c:v','libx264','-c:a','pcm_s16le',str(source)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    suite=create_suite(tmp_path/'suite');pid=suite.create_project(ProjectCreate(name='Program ASR',width=320,height=240,fps=30))['projectId'];aid=suite.add_local_file(pid,source)['assetId'];p=suite._load_project(pid);suite._asset(p,aid)['audioStream']=1;suite._save_project(p)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=.5,sourceEnd=1.5,timelineStart=.3,speed=2,volume=.25,audioStream=1))
    p=suite._load_project(pid);next(t for t in p['tracks'] if t['trackId']=='video')['volume']=.5;next(b for b in p['submixes'] if b['id']=='master')['volume']=.5;suite._save_project(p)
    yield suite,pid,aid,tmp_path
    shutdown_suite(suite)

def pcm(path):
    with wave.open(str(path),'rb') as f:
        assert f.getframerate()==16000 and f.getnchannels()==1
        return np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float64)/32768

def peak(values):
    f=np.fft.rfftfreq(len(values),1/16000);return float(f[np.argmax(abs(np.fft.rfft(values)))])

@pytest.mark.parametrize('source',['asset','project'])
def test_caption_audio_matches_selected_source_and_program(audio_scene,source):
    suite,pid,aid,folder=audio_scene;p=suite._load_project(pid);job=suite._create_job(pid,'analysis','Audio preparation');output=folder/(source+'.wav')
    assert suite._prepare_caption_audio(job['jobId'],copy.deepcopy(p),dict(source=source,assetId=aid),output)
    data=pcm(output)
    if source=='asset':
        assert len(data)==32000 and peak(data[4000:12000])==pytest.approx(990,abs=3)
    else:
        assert len(data)==12800, f'Program must be0.3s gap +0.5s retimed source, got{len(data)/16000}s'
        assert np.max(np.abs(data[:4700]))<1e-4
        part=data[6000:11000];assert peak(part)==pytest.approx(990,abs=4)
        assert np.sqrt(np.mean(part**2))==pytest.approx(.125/np.sqrt(2)*.0625,abs=.0003)
    (folder/(source+'-measurement.json')).write_text(json.dumps(dict(samples=len(data),fft=peak(data[6000:11000]),rms=float(np.sqrt(np.mean(data**2))))))

def test_audio_only_program_uses_private_canvas_without_adding_assets(audio_scene):
    suite,pid,aid,folder=audio_scene;p=suite._load_project(pid);p['clips'][0].update(track='voice',trackId='voice',mediaComponent='audio');next(t for t in p['tracks'] if t['trackId']=='voice')['volume']=.5;suite._save_project(p);p=suite._load_project(pid);before=suite._project_path(pid).read_bytes();job=suite._create_job(pid,'analysis','Audio only');output=folder/'audio-only.wav'
    assert suite._prepare_caption_audio(job['jobId'],copy.deepcopy(p),dict(source='project'),output)
    data=pcm(output);assert len(data)==12800 and peak(data[6000:11000])==pytest.approx(990,abs=4)
    assert suite._project_path(pid).read_bytes()==before and not list((suite._project_dir(pid)/'media').glob('asr-*.ppm'))


def test_nested_program_audio_keeps_two_retimes_and_local_track_gain(audio_scene):
    suite,pid,aid,folder=audio_scene;p=suite._load_project(pid);child=dict(sequenceId='child',name='Child',clips=copy.deepcopy(p['clips']),tracks=copy.deepcopy(p['tracks']),settings=copy.deepcopy(p['settings']),compositionGroups=[])
    p['sequences'].append(child);p['clips']=[dict(clipId='parent',track='video',trackId='video',sequenceId='child',timelineStart=.2,sourceStart=0,sourceEnd=.8,duration=.8,speed=1.25,volume=.8,audioLinked=True)];next(t for t in p['tracks'] if t['trackId']=='video')['volume']=1;suite._save_project(p);job=suite._create_job(pid,'analysis','Nested Program');output=folder/'nested.wav'
    assert suite._prepare_caption_audio(job['jobId'],suite._load_project(pid),dict(source='project'),output)
    data=pcm(output);assert len(data)==13440
    reference=folder/'program-reference';reference.mkdir()
    command,duration=suite._render_command(suite._load_project(pid),reference/'program.nut',profile='quality',encoder='cpu',work_dir=reference,spec=dict(resolution='480p',container='mp4'))
    command[command.index('-c:v')+1]='ffv1';command[command.index('-c:a')+1]='pcm_f32le'
    for option in ('-preset','-crf','-b:a','-movflags'):
        if option in command:
            index=command.index(option);del command[index:index+2]
    index=max(i for i,value in enumerate(command) if value=='-f');command[index+1]='nut';command[1:1]=['-filter_complex_threads','1']
    subprocess.run(command,check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    expected=reference/'program-normalized.wav'
    subprocess.run([suite.ffmpeg,'-v','error','-i',str(reference/'program.nut'),'-vn','-af',f'aresample=16000:async=1:first_pts=0,apad,atrim=end_sample={round(duration*16000)}','-ac','1','-c:a','pcm_s16le',str(expected)],check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    full=pcm(expected);assert len(full)==len(data) and np.max(np.abs(full-data))<=1/32768
    part=data[7600:12500];assert peak(part)==pytest.approx(990,abs=5)
    assert np.sqrt(np.mean(part**2))==pytest.approx(.125/np.sqrt(2)*.05,abs=.0004)
