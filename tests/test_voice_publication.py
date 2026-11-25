"""Voice output transaction and process ownership with real WAV/FFmpeg.

Synthesis provider is private synthetic PCM: these cases do not approve TTS
quality, speaker identity or a live cloud model.
"""
import array
import errno
import hashlib
import io
import math
import subprocess
import sys
import threading
import time
import wave
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QGuiApplication

from app.bootstrap import resolve_ffmpeg,resolve_ffprobe
from desktop.controllers.voice_controller import VoiceController
from editor_suite import EditorSuite,ProjectCreate,ProjectPatch,VoiceCreate,VoiceConvert,EditorSuiteError


def until(predicate,seconds=12):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        QCoreApplication.processEvents()
        if predicate():return
        time.sleep(.01)
    assert predicate()


@pytest.fixture
def stage(tmp_path,monkeypatch):
    app=QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'suite',ffmpeg=str(resolve_ffmpeg()),ffprobe=str(resolve_ffprobe()))
    pid=suite.create_project(ProjectCreate(name='Voice output'))['projectId']
    raw=io.BytesIO()
    with wave.open(raw,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(24000)
        wav.writeframes(array.array('h',(int(4000*math.sin(2*math.pi*440*i/24000)) for i in range(24000))).tobytes())
    class Provider:
        def synthesize(self,**kwargs):
            return SimpleNamespace(audio_bytes=raw.getvalue(),metadata=dict(voiceId='private-voice',modelId='private-contract',requestId='private-request'))
    monkeypatch.setattr(suite,'_elevenlabs_capabilities',lambda:dict(featureEnabled=True,configured=True,defaultVoiceId='private-voice'))
    monkeypatch.setattr(suite,'_elevenlabs_provider',lambda:Provider())
    try:yield suite,pid,app
    finally:suite.shutdown()


def start(stage,add=False):
    suite,pid,_=stage
    return suite.start_voice(pid,VoiceCreate(expectedRevision=suite.get_project(pid)['revision'],
        text='Texto privado de contrato',engine='elevenlabs_cloud',providerVoiceId='private-voice',addToTimeline=add))


def terminal(suite,jid):
    until(lambda:suite.get_job(jid)['status'] in ('completed','failed','canceled','interrupted'))
    return suite.get_job(jid)


def test_cancel_after_probe_does_not_publish(stage,monkeypatch):
    suite,pid,_=stage;probe=suite._probe
    def cancel_after_probe(path,**kwargs):
        result=probe(path,**kwargs)
        if path.name=='voice.wav':suite.cancel_job(path.parent.name)
        return result
    monkeypatch.setattr(suite,'_probe',cancel_after_probe)
    job=start(stage,add=True);state=terminal(suite,job['jobId'])
    assert state['status']=='canceled'
    project=suite.get_project(pid)
    assert not project['assets'] and not project['clips']
    assert not list((suite._project_dir(pid)/'media').glob('*.wav'))


def test_cancel_after_project_commit_keeps_completed_asset(stage,monkeypatch):
    suite,pid,_=stage;save=suite._save_project
    entered,release,attempted=threading.Event(),threading.Event(),threading.Event();canceled=[]
    def pause_after_save(project):
        result=save(project)
        if project.get('assets'):
            entered.set();assert release.wait(3)
        return result
    monkeypatch.setattr(suite,'_save_project',pause_after_save)
    job=start(stage,add=True)
    assert entered.wait(3)
    def cancel():
        attempted.set();canceled.append(suite.cancel_job(job['jobId']))
    thread=threading.Thread(target=cancel);thread.start();assert attempted.wait(1)
    try:time.sleep(.05)
    finally:release.set()
    thread.join(3);state=terminal(suite,job['jobId'])
    assert state['status']=='completed' and canceled[0]['status']=='completed'
    assert state['result']['asset']['assetId']==suite.get_project(pid)['clips'][0]['assetId']


def test_voice_asset_provenance_file_and_valid_clip(stage):
    suite,pid,_=stage;job=start(stage,add=True);state=terminal(suite,job['jobId'])
    assert state['status']=='completed',state
    asset=state['result']['asset'];path,_=suite.asset_path(pid,asset['assetId'])
    assert suite._probe(path)['hasAudio'] and suite._probe(path)['duration']>0
    assert asset['provenance']['modelId']=='private-contract'
    assert asset['provenance']['sourceTextSha256']==hashlib.sha256('Texto privado de contrato'.encode()).hexdigest()
    assert asset['provenance']['outputSha256']==hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(suite.get_project(pid)['clips'])==1
    assert not suite.job_service.processes


def test_project_save_failure_cleans_unreferenced_wav(stage,monkeypatch):
    suite,pid,_=stage;before=suite._project_path(pid).read_bytes();save=suite._save_project
    def fail(project):
        if project.get('assets'):raise OSError(errno.ENOSPC,'private project save failure')
        return save(project)
    monkeypatch.setattr(suite,'_save_project',fail)
    job=start(stage,add=True);state=terminal(suite,job['jobId'])
    assert state['status']=='failed'
    assert suite._project_path(pid).read_bytes()==before
    assert not list((suite._project_dir(pid)/'media').glob('*.wav'))


@pytest.mark.parametrize('add',[True,False])
def test_concurrent_edit_fences_insertion_but_preserves_library_merge(stage,monkeypatch,add):
    suite,pid,_=stage;provider=suite._elevenlabs_provider()
    def synthesize(**kwargs):
        suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='User edit preserved'))
        return provider.synthesize(**kwargs)
    monkeypatch.setattr(suite,'_elevenlabs_provider',lambda:SimpleNamespace(synthesize=synthesize))
    job=start(stage,add=add);state=terminal(suite,job['jobId']);project=suite.get_project(pid)
    assert project['name']=='User edit preserved' and not project['clips']
    if add:
        assert state['status']=='failed' and not project['assets']
        assert state['error']['code']=='VOICE_PUBLICATION_STALE'
    else:assert state['status']=='completed' and len(project['assets'])==1


def test_cancel_collects_normalization_process(stage,monkeypatch):
    suite,pid,_=stage;spawn=suite.start_process;entered=threading.Event();children=[]
    def slow(jid,factory,command,**kwargs):
        if command[0]==suite.ffmpeg:
            child=spawn(jid,subprocess.Popen,[sys.executable,'-c','import time;time.sleep(30)'],**kwargs)
            children.append(child);entered.set();return child
        return spawn(jid,factory,command,**kwargs)
    monkeypatch.setattr(suite,'start_process',slow)
    job=start(stage);assert entered.wait(3);suite.cancel_job(job['jobId'])
    state=terminal(suite,job['jobId'])
    until(lambda:not suite.job_service.processes)
    assert state['status']=='canceled' and children[0].poll() is not None
    assert not suite.get_project(pid)['assets']


def test_interrupted_voice_controller_stops_polling(stage):
    suite,pid,_=stage;job=suite._create_job(pid,'voice','Private interrupted')
    suite._update_job(job['jobId'],status='interrupted',message='Private interruption')
    ctl=VoiceController(suite);ctl._project_id=pid;ctl._job_project=pid;ctl._job=job
    ctl._poller.start();ctl._poll_job()
    assert not ctl.busy and not ctl._poller.isActive()
    ctl.recording.shutdown()


@pytest.mark.parametrize('available',[True,False])
def test_runtime_probe_is_async_typed_and_owned(stage,monkeypatch,available):
    from editor_core import voice_device
    from editor_core.voice_device import VoiceDeviceProbe
    suite,_,_=stage;factory=voice_device.TreeProcess
    def fake_cuda(command,**kwargs):
        script='import time,json;time.sleep(.15);print(json.dumps('+repr(dict(cudaAvailable=available,deviceCount=1 if available else 0))+'))'
        return factory([sys.executable,'-c',script],**kwargs)
    monkeypatch.setattr(voice_device,'TreeProcess',fake_cuda)
    probe=VoiceDeviceProbe(suite.job_service,sys.executable)
    before=time.monotonic();first=probe.read()
    assert time.monotonic()-before<.3 and first['state']=='checking' and not first['available']
    status=probe.read(wait=True)
    assert status['available'] is available and status['state']==('available' if available else 'unavailable')
    assert not suite.job_service.processes


def test_runtime_probe_shutdown_collects_child(stage,monkeypatch):
    from editor_core import voice_device
    from editor_core.voice_device import VoiceDeviceProbe
    suite,_,_=stage;factory=voice_device.TreeProcess;children=[]
    def slow(command,**kwargs):
        child=factory([sys.executable,'-c','import time;time.sleep(30)'],**kwargs);children.append(child);return child
    monkeypatch.setattr(voice_device,'TreeProcess',slow)
    probe=VoiceDeviceProbe(suite.job_service,sys.executable);probe.read()
    until(lambda:bool(suite.job_service.processes))
    suite.shutdown();assert probe.done.wait(6)
    assert children[0].poll() is not None and not suite.job_service.processes
    assert probe.read()['available'] is False


def test_runtime_files_without_cuda_do_not_enable_clone_or_conversion(stage,monkeypatch):
    from editor_core import omnivoice_runtime,voice_conversion_runtime,voice_conversion
    from editor_core.omnivoice_adapter import gpu_admission
    suite,pid,_=stage;runtime={'pythonPath':sys.executable}
    monkeypatch.setattr(omnivoice_runtime,'runtime_status',lambda:dict(ready=True,message='Files only'))
    monkeypatch.setattr(omnivoice_runtime,'load_runtime',lambda:runtime)
    monkeypatch.setattr(voice_conversion_runtime,'runtime_status',lambda:dict(ready=True,message='Files only'))
    monkeypatch.setattr(voice_conversion_runtime,'load_runtime',lambda:runtime)
    monkeypatch.setattr(voice_conversion,'load_runtime',lambda:runtime)
    monkeypatch.setattr(suite,'_voice_device_status',lambda *args,**kw:dict(available=False,state='unavailable',reason='Private CUDA unavailable'))
    monkeypatch.setattr(suite,'_system_voices',lambda **kwargs:[])
    state=suite.voice_workspace_state()
    assert not state['cloneReady'] and not state['conversionReady'] and not state['deviceChecking']
    assert 'CUDA' in state['cloneMessage'] and 'CUDA' in state['conversionMessage']
    with pytest.raises(EditorSuiteError) as error:gpu_admission(suite,{'runtime':runtime})
    assert error.value.code=='VOICE_DEVICE_UNAVAILABLE'
    with pytest.raises(EditorSuiteError) as error:
        suite.start_voice_conversion(pid,VoiceConvert(expectedRevision=1,clipId='private-clip',voiceProfileId='private-profile',singleSpeakerConfirmed=True))
    assert error.value.code=='VOICE_DEVICE_UNAVAILABLE' and not suite.list_jobs(pid)


def test_controller_updates_device_result_without_manual_refresh(stage,monkeypatch):
    suite,_,_=stage;calls=[]
    def state():
        calls.append(True)
        return dict(profiles=[],systemVoices=[],cloneReady=False,conversionReady=False,
                    cloneMessage='Private unavailable',deviceChecking=len(calls)==1)
    monkeypatch.setattr(suite,'voice_workspace_state',state)
    monkeypatch.setattr(suite,'refresh_voice_devices',state)
    ctl=VoiceController(suite);ctl._capability_poller.setInterval(10);ctl.refresh()
    until(lambda:len(calls)>=2 and not ctl.busy and not ctl._capability_poller.isActive())
    assert not ctl.cloneReady and ctl.cloneMessage=='Private unavailable'
    ctl.shutdown();assert not ctl._capability_poller.isActive()


@pytest.mark.parametrize('invalid',['zero','nan','no_audio','empty_file'])
def test_invalid_output_cannot_create_empty_clip(stage,tmp_path,invalid):
    from editor_core.voice_output import publish_voice
    suite,pid,_=stage;source=tmp_path/'invalid.wav';source.write_bytes(b'')
    probe={'duration':1,'hasAudio':True}
    if invalid=='zero':probe['duration']=0
    elif invalid=='nan':probe['duration']=float('nan')
    elif invalid=='no_audio':probe['hasAudio']=False
    job=suite._create_job(pid,'voice','Private invalid output');before=suite._project_path(pid).read_bytes()
    spec=dict(engine='elevenlabs_cloud',addToTimeline=True,expectedRevision=1,sourceSequenceId=suite.get_project(pid)['activeSequenceId'])
    with pytest.raises(EditorSuiteError) as error:publish_voice(suite,job['jobId'],pid,spec,source,probe)
    assert error.value.code=='VOICE_OUTPUT_INVALID' and suite._project_path(pid).read_bytes()==before
    assert not list((suite._project_dir(pid)/'media').glob('*.wav'))
