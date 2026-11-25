"""Effective output settings, FIFO media gate and explicit CPU recovery."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'backend')]
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
from editor_core.job_service import JobService
from editor_core.common import EditorSuiteError
from editor_suite import ProjectCreate,ClipCreate,ClipPatch,RenderCreate
from desktop.controllers.export_controller import ExportController
from desktop.controllers.timeline_controller import TimelineController
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QCoreApplication


def until(predicate,seconds=25):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if predicate():return
        QCoreApplication.processEvents();time.sleep(.01)
    assert predicate(),'Timed out'


def test_media_gate_fifo_cancel_and_slot_balance():
    service=JobService();service.media_slots.acquire();service.media_slots.acquire()
    ids=[service.create('p','render','queued')['jobId'] for _ in range(3)];entered=[];release=threading.Event();results=[];threads=[]
    def worker(job):
        ok=service.enter_media(job);results.append((job,ok))
        if ok:
            entered.append(job);release.wait(5);service.update(job,status='completed');service.media_slots.release()
    for job in ids:
        thread=threading.Thread(target=worker,args=(job,));threads.append(thread);thread.start()
        until(lambda job=job:service.get(job).get('queuePosition',0)>0,5)
    service.cancel(ids[1]);until(lambda:service.get(ids[1])['status']=='canceled',5)
    assert service.get(ids[1])['queuePosition']==0
    service.media_slots.release();until(lambda:entered,5);assert entered==[ids[0]]
    assert service.get(ids[2])['queuePosition']==1
    release.set()
    for thread in threads:thread.join(5)
    assert all(not t.is_alive() for t in threads) and entered==[ids[0],ids[2]]
    service.media_slots.release()
    assert service.media_slots.acquire(blocking=False) and service.media_slots.acquire(blocking=False)
    assert not service.media_slots.acquire(blocking=False)
    service.media_slots.release(2);service.shutdown()


def test_shutdown_interrupts_waiter_and_rejects_new_media():
    service=JobService();service.media_slots.acquire();service.media_slots.acquire()
    job=service.create('p','render','queued')['jobId'];results=[]
    thread=threading.Thread(target=lambda:results.append(service.enter_media(job)));thread.start()
    until(lambda:service.get(job).get('queuePosition',0)>0,5);service.shutdown(timeout=.1);thread.join(5)
    assert results==[False] and service.get(job)['status']=='interrupted' and service.get(job)['queuePosition']==0
    late=service.create('p','render','late')['jobId'];assert service.enter_media(late) is False
    service.media_slots.release(2)


@pytest.fixture
def scene(tmp_path):
    app=QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(tmp_path/'suite');pid=suite.create_project(ProjectCreate(name='Delivery',width=320,height=240,fps=30))['projectId'];ids=[]
    for index,(colour,hz) in enumerate([('red',660),('blue',880)]):
        path=tmp_path/f'{colour}.mp4'
        subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i',f'color={colour}:s=320x240:r=30:d=1',
                        '-f','lavfi','-i',f'sine=frequency={hz}:duration=1:sample_rate=48000','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(path)],check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        asset=suite.add_local_file(pid,path)
        p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],sourceEnd=1,timelineStart=index))
        ids.append(next(c['clipId'] for c in p['clips'] if c['timelineStart']==index))
    timeline=TimelineController(suite);timeline.setProjectId(pid);controller=ExportController(suite);controller.bindTimeline(timeline);controller.setProjectId(pid)
    try:yield app,suite,pid,ids,timeline,controller,tmp_path
    finally:controller._poller.stop();controller._encoder_timer.stop();shutdown_suite(suite)


def finish(controller):
    until(lambda:(controller._poll() or controller.state in ('done','failed','idle')))
    return controller.state


def probe(path):return json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-count_frames','-show_streams','-show_format','-of','json',str(path)],check=True,capture_output=True,timeout=20).stdout)


@pytest.mark.parametrize('channels',[0,1,2])
def test_preflight_audio_policy_matches_written_streams(scene,channels):
    _,suite,pid,_,_,ctl,folder=scene
    ctl.setIncludeAudio(channels!=0);ctl.setAudioChannels(channels)
    plan=ctl.exportSummary('480p','mp4','cpu',30,str(folder),'original',0)
    assert plan['ok'] and plan['width']==854 and plan['height']==480 and plan['fps']==30 and plan['duration']==2
    assert ('sem áudio' if not channels else 'mono' if channels==1 else 'estéreo') in plan['summary']
    assert ctl.startExport('480p','mp4','cpu',30,str(folder));assert finish(ctl)=='done'
    streams=probe(ctl.outputPath)['streams'];video=next(s for s in streams if s['codec_type']=='video');audio=[s for s in streams if s['codec_type']=='audio']
    assert int(video['nb_frames'])==60 and video['width']==854 and video['height']==480
    if channels:assert len(audio)==1 and audio[0]['codec_name']=='aac' and int(audio[0]['channels'])==channels and audio[0]['sample_rate']=='48000'
    else:assert not audio
    assert suite.get_project(pid)['exports'][0]['audioPolicy']['included']==bool(channels)


def fail_nvenc_only(suite,monkeypatch):
    original=suite._render_command
    def broken(*args,**kwargs):
        command,total=original(*args,**kwargs)
        if kwargs.get('encoder')=='nvenc':command[command.index('-c:v')+1]='pvs_missing_encoder'
        return command,total
    monkeypatch.setattr(suite,'_render_command',broken)
    monkeypatch.setattr(suite,'_ffmpeg_has_encoder',lambda _encoder:True)
    monkeypatch.setattr(suite,'capabilities',lambda:{'editor':{'nvenc':True}})
    monkeypatch.setattr(suite,'nvenc_status',lambda **kwargs:{'available':True,'state':'available','reason':''})


@pytest.mark.parametrize('stale',[False,True])
def test_real_encoder_failure_offers_cpu_for_same_snapshot(scene,monkeypatch,stale):
    _,suite,pid,ids,timeline,ctl,folder=scene;fail_nvenc_only(suite,monkeypatch)
    timeline.selectClip(ids[1]);ctl.setSelectionOnly(True);ctl.setAudioChannels(2)
    errors=[];ctl.exportFailed.connect(errors.append)
    assert ctl.startExport('480p','mp4','nvenc',30,str(folder));assert finish(ctl)=='failed'
    assert ctl.canRetryWithCpu and 'pvs_missing_encoder' in errors[-1] and not suite.get_project(pid)['exports']
    timeline.selectClip(ids[0])
    ctl.setAudioChannels(1)
    assert 'blue.mp4' in ctl.retrySummary and 'estéreo' in ctl.retrySummary
    assert 'red.mp4' in ctl.exportSummary('480p','mp4','cpu',30,str(folder),'original',0)['summary']
    if stale:
        suite.patch_clip(pid,ids[0],ClipPatch(expectedRevision=suite.get_project(pid)['revision'],label='Changed'))
        assert not ctl.retryWithCpu();return
    assert ctl.retryWithCpu() and finish(ctl)=='done'
    out=suite.get_project(pid)['exports'][0];assert out['selectedClipIds']==[ids[1]] and out['encoder']=='cpu'
    data=probe(ctl.outputPath);assert int(data['streams'][0]['nb_frames'])==30
    raw=subprocess.run([resolve_ffmpeg(),'-v','error','-i',ctl.outputPath,'-vf','scale=1:1','-pix_fmt','rgb24','-f','rawvideo','-'],check=True,capture_output=True,timeout=15).stdout
    assert raw[2]>180 and raw[0]<30


def test_describe_is_read_only_and_rejects_stale_revision(scene):
    _,suite,pid,ids,_,_,_=scene;p=suite.get_project(pid);before=suite._project_path(pid).read_bytes()
    spec=RenderCreate(expectedRevision=p['revision'],selectedClipIds=[ids[1]])
    assert suite.describe_render(pid,spec)['duration']==1
    assert suite._project_path(pid).read_bytes()==before and not suite.job_service.list()
    suite.patch_clip(pid,ids[0],ClipPatch(expectedRevision=p['revision'],label='New'))
    with pytest.raises(EditorSuiteError):suite.describe_render(pid,spec)


def test_qml_summary_audio_and_cpu_retry_controls(scene):
    from PySide6.QtCore import QObject,QUrl,QMetaObject,Q_ARG
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from PySide6.QtQuick import QQuickWindow
    _,_,_,_,_,ctl,_=scene;engine=QQmlEngine();warnings=[];engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows))
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(ROOT/'desktop/qml/ExportDialog.qml')))
    obj=component.createWithInitialProperties({'controller':ctl});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(1000,800);obj.setProperty('parent',window.contentItem());window.show();QMetaObject.invokeMethod(obj,'open');QCoreApplication.processEvents()
    audio=obj.findChild(QObject,'exportIncludeAudio');summary=obj.findChild(QObject,'exportPlanSummary');channels=obj.findChild(QObject,'exportAudioChannels')
    assert QMetaObject.invokeMethod(audio,'click');QCoreApplication.processEvents();assert 'sem áudio' in summary.property('text') and not channels.property('enabled')
    QMetaObject.invokeMethod(audio,'click');channels.setProperty('currentIndex',2);QMetaObject.invokeMethod(channels,'activated',Q_ARG(int,2));QCoreApplication.processEvents()
    assert 'estéreo' in summary.property('text') and '48 kHz' in summary.property('text')
    assert obj.findChild(QObject,'retryExportWithCpu') is not None and not warnings,warnings
    QMetaObject.invokeMethod(obj,'close');window.close();obj.deleteLater();QCoreApplication.processEvents()


def core_export(suite,pid,folder,**kwargs):
    job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],outputDir=str(folder),**kwargs))
    until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'),45)
    state=suite.get_job(job['jobId']);assert state['status']=='completed',state
    return state['result']['export']


def test_real_cpu1080_and_cpu4k_keep_cuts_and_audio_clock(scene):
    import numpy as np
    _,suite,pid,_,_,_,folder=scene
    outputs=[]
    for encoder,width,height in [('cpu',1920,1080),('cpu',3840,2160)]:
        out=core_export(suite,pid,folder,encoder=encoder,width=width,height=height,fps=30,upscale=True,audioChannels=2)
        data=probe(out['absolutePath']);video=next(s for s in data['streams'] if s['codec_type']=='video');audio=next(s for s in data['streams'] if s['codec_type']=='audio')
        assert (video['width'],video['height'],int(video['nb_frames']))==(width,height,60)
        assert video['codec_name']=='h264' and video['start_time']=='0.000000' and float(video['duration'])==2
        assert audio['codec_name']=='aac' and audio['channels']==2 and audio['start_time']=='0.000000' and float(audio['duration'])==2
        raw=subprocess.run([resolve_ffmpeg(),'-v','error','-i',out['absolutePath'],'-vf','format=rgb24,crop=1:1:iw/2:ih/2','-f','rawvideo','-'],capture_output=True,check=True,timeout=20).stdout
        rgb=np.frombuffer(raw,dtype='u1').reshape(-1,3);assert len(rgb)==60
        assert np.all(rgb[:30,0]>180) and np.all(rgb[:30,2]<40) and np.all(rgb[30:,2]>180) and np.all(rgb[30:,0]<40)
        pcm=subprocess.run([resolve_ffmpeg(),'-v','error','-i',out['absolutePath'],'-vn','-ac','1','-ar','8000','-f','f32le','-'],capture_output=True,check=True,timeout=15).stdout
        samples=np.frombuffer(pcm,dtype='<f4')
        for a,b,hz in [(800,6400,660),(8800,14400,880)]:
            measured=np.argmax(np.abs(np.fft.rfft(samples[a:b])))*8000/(b-a)
            assert abs(measured-hz)<2
        outputs.append(pcm)
    assert outputs[0]==outputs[1]


@pytest.mark.parametrize('container',['mkv','mov'])
def test_advertised_other_containers_write_h264_aac(scene,container):
    _,suite,pid,_,_,_,folder=scene
    out=core_export(suite,pid,folder,container=container)
    data=probe(out['absolutePath']);assert data['streams'][0]['codec_name']=='h264' and data['streams'][1]['codec_name']=='aac'
    assert int(data['streams'][0].get('nb_frames') or data['streams'][0]['nb_read_frames'])==60


def test_real_nvenc_probe_reports_actual_readiness_and_rejects_unavailable(scene):
    _,suite,pid,_,_,ctl,_=scene
    status=suite.nvenc_status(wait=True)
    assert status['state'] in ('available','unavailable') and status['available']==(status['state']=='available')
    options=ctl.exportOptions();assert options['nvencAvailable']==status['available']
    if not status['available']:
        assert status['reason']
        with pytest.raises(EditorSuiteError) as error:suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='nvenc'))
        assert error.value.code=='NVENC_UNAVAILABLE' and not suite.job_service.list()


def test_probe_is_async_and_owned_process_is_collected_on_shutdown(scene,monkeypatch):
    import editor_core.encoder_probe as module
    from types import SimpleNamespace
    _,suite,_,_,_,_,_=scene;original=module.subprocess.Popen
    def delayed(*args,**kwargs):return original([sys.executable,'-c','import time; time.sleep(30)'],**kwargs)
    monkeypatch.setattr(module.subprocess,'Popen',delayed)
    monkeypatch.setattr(module,'time',SimpleNamespace(monotonic=lambda:0.))
    started=time.monotonic();status=suite.nvenc_status()
    assert status['state']=='checking' and time.monotonic()-started<1
    until(lambda:bool(suite.job_service.processes),3)
    suite.job_service.shutdown(timeout=2)
    until(lambda:suite._nvenc_probe.done.is_set(),5)
    assert not suite.job_service.processes and not suite._nvenc_probe.state['available']


def test_shutdown_covers_probe_created_before_registration(monkeypatch):
    import editor_core.encoder_probe as module
    service=JobService();created=threading.Event();allow_return=threading.Event();stopped=threading.Event();children=[]
    original=module.subprocess.Popen
    def slow_creation(*args,**kwargs):
        child=original([sys.executable,'-c','import time; time.sleep(30)'],**kwargs)
        children.append(child);created.set();allow_return.wait(5)
        return child
    monkeypatch.setattr(module.subprocess,'Popen',slow_creation)
    checker=module.NvencProbe(service,str(resolve_ffmpeg()));closer=None
    try:
        checker.read();assert created.wait(3)
        closer=threading.Thread(target=lambda:(service.shutdown(timeout=2),stopped.set()));closer.start()
        until(lambda:service._closing,3)
        assert not stopped.wait(.1),'Shutdown returned while its probe child was still outside ownership.'
        allow_return.set();closer.join(5);assert stopped.is_set()
        assert checker.done.wait(5) and children[0].poll() is not None and not service.processes
    finally:
        allow_return.set()
        if closer:closer.join(5)
        checker.done.wait(5)
        for child in children:
            if child.poll() is None:child.kill();child.wait(timeout=3)


def test_destination_fills_while_queued_preserves_existing_and_allows_retry(scene,monkeypatch):
    import editor_core.render as module
    from types import SimpleNamespace
    _,suite,pid,_,_,_,folder=scene;target=folder/'delivery';target.mkdir();keep=target/'keep.mp4';keep.write_bytes(b'existing')
    before=suite.get_project(pid);capacity=module.shutil.disk_usage;full=False
    monkeypatch.setattr(module.shutil,'disk_usage',lambda path:SimpleNamespace(free=1) if full and Path(path)==target else capacity(path))
    suite.job_service.media_slots.acquire();suite.job_service.media_slots.acquire()
    try:
        job=suite.start_render(pid,RenderCreate(expectedRevision=before['revision'],outputDir=str(target)))
        until(lambda:suite.get_job(job['jobId']).get('queuePosition',0)>0,5);full=True
    finally:suite.job_service.media_slots.release(2)
    until(lambda:suite.get_job(job['jobId'])['status']=='failed')
    assert suite.get_job(job['jobId'])['error']['code']=='LOW_DISK_SPACE' and keep.read_bytes()==b'existing'
    assert suite.get_project(pid)['clips']==before['clips'] and not suite.get_project(pid)['exports']
    full=False;out=core_export(suite,pid,target);assert Path(out['absolutePath']).is_file() and keep.read_bytes()==b'existing'


def test_permission_denied_before_queue_is_actionable(scene,monkeypatch):
    import editor_core.render as module
    _,suite,_,_,_,ctl,folder=scene
    def denied(*args,**kwargs):raise PermissionError('Private EACCES injection')
    monkeypatch.setattr(module.tempfile,'TemporaryFile',denied)
    errors=[];ctl.errorOccurred.connect(errors.append)
    assert not ctl.startExport('480p','mp4','cpu',30,str(folder))
    assert 'OUTPUT_NOT_WRITABLE' in errors[-1] and not suite.job_service.list()


def test_canceling_job_keeps_jobs_panel_polling(scene,monkeypatch):
    from desktop.controllers.jobs_controller import JobsController
    _,suite,pid,_,_,_,_=scene
    monkeypatch.setattr(suite,'list_jobs',lambda *args:[{'jobId':'a','kind':'render','status':'canceling','progress':25,'message':'Cancelando','queuePosition':0}])
    ctl=JobsController(suite);ctl.setProjectId(pid)
    assert ctl.activeCount==1 and ctl._poller.isActive()
    ctl._poller.stop()
