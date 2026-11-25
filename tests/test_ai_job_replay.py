"""Captured replay, project/provider fences and real output, silent/private."""
import json
import subprocess
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication,QMetaObject,QObject,QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine,QQmlComponent
from PySide6.QtQuick import QQuickWindow

import ai_bridge
from app.bootstrap import resolve_ffmpeg,resolve_ffprobe
from assistant_transport import describe
from config import AiSettings
from editor_core.common import (ProjectCreate,ProjectPatch,AssistantCreate,RenderCreate,
    PreviewCreate,CaptionCreate,VoiceCreate,VoiceConvert,ClipCreate,EditorSuiteError)
from editor_core.job_replay import TYPED
from editor_core.job_service import JobService
from desktop.controllers.jobs_controller import JobsController
from desktop.controllers.copilot_controller import CopilotController


def until(predicate,seconds=15):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        QCoreApplication.processEvents()
        if predicate():return
        time.sleep(.01)
    assert predicate()


@pytest.fixture
def stage(tmp_path,monkeypatch):
    app=QGuiApplication.instance() or QGuiApplication([])
    config=SimpleNamespace(initialized=True,ai=AiSettings(mode='local',provider='local-openai',
        base_url='http://private.invalid',model='private-model',api_key='private-key-test'))
    monkeypatch.setattr(ai_bridge,'load_config',lambda:config)
    suite=ai_bridge.PemaraEditorSuite(tmp_path/'suite',ffmpeg=str(resolve_ffmpeg()),ffprobe=str(resolve_ffprobe()))
    project=suite.create_project(ProjectCreate(name='Original'))
    try:yield suite,project['projectId'],config,app
    finally:suite.shutdown()


def captured_failure(suite,pid,kind,request):
    project=suite._load_project(pid)
    job=suite._create_job(pid,kind,'Private request')
    suite._capture_job_request(job,project,request)
    return suite._update_job(job['jobId'],status='failed',error={'code':'PRIVATE_FAIL','message':'Private failure'})


@pytest.mark.parametrize('kind',list(TYPED)+['content-index','auto-reframe'])
def test_typed_dispatch_preserves_request_and_one_child(stage,monkeypatch,kind):
    suite,pid,_,_=stage;p=suite.get_project(pid);seen=[]
    specs=dict(assistant=AssistantCreate(expectedRevision=p['revision'],instruction='renomeie o projeto'),
        render=RenderCreate(expectedRevision=p['revision'],encoder='cpu',resolution='480p'),
        preview=PreviewCreate(expectedRevision=p['revision']),
        captions=CaptionCreate(expectedRevision=p['revision']),analysis=CaptionCreate(expectedRevision=p['revision'],mode='analyze'),
        voice=VoiceCreate(expectedRevision=p['revision'],text='Texto privado',engine='system'),
        **{'voice-conversion':VoiceConvert(expectedRevision=p['revision'],clipId='private-clip',voiceProfileId='private-profile',singleSpeakerConfirmed=True)})
    specs['assistant-autonomous']=specs['assistant']
    if kind in TYPED:
        method,schema=TYPED[kind];request=specs[kind].model_dump(exclude_none=True)
        def start(project_id,spec):
            assert project_id==pid and isinstance(spec,schema)
            seen.append(spec.model_dump(exclude_none=True))
            return suite._capture_job_request(suite._create_job(pid,kind,'Replay'),suite._load_project(pid),seen[-1])
    else:
        method='start_content_index' if kind=='content-index' else 'start_auto_reframe'
        request=({'assetIds':['private-asset'],'options':{'speech':False,'audioStream':1},'rebuild':True} if kind=='content-index'
                 else {'clipId':'private-clip','roi':[.1,.2,.3,.4],'aspect':'9:16'})
        def start(project_id,*args):
            observed=(dict(assetIds=args[0],options=args[1],rebuild=args[2]) if kind=='content-index' else dict(clipId=args[0],roi=args[1],aspect=args[2]))
            assert project_id==pid;seen.append(observed)
            return suite._capture_job_request(suite._create_job(pid,kind,'Replay'),suite._load_project(pid),observed)
    monkeypatch.setattr(suite,method,start)
    original=captured_failure(suite,pid,kind,request)
    child=suite.retry_job(pid,original['jobId'])
    assert seen==[request] and child['replayOf']==original['jobId']
    assert suite.retry_job(pid,original['jobId'])['jobId']==child['jobId'] and len(seen)==1


@pytest.mark.parametrize('change',['revision','sequence','project'])
def test_replay_fences_refuse_before_launch(stage,monkeypatch,change):
    suite,pid,_,_=stage;p=suite.get_project(pid)
    original=captured_failure(suite,pid,'assistant',AssistantCreate(expectedRevision=p['revision'],instruction='renomeie o projeto').model_dump(exclude_none=True))
    called=[];monkeypatch.setattr(suite,'start_assistant',lambda *args:called.append(args))
    if change=='revision':suite.patch_project(pid,ProjectPatch(expectedRevision=p['revision'],name='User changed'))
    elif change=='sequence':
        before=suite._load_project
        monkeypatch.setattr(suite,'_load_project',lambda project_id:dict(before(project_id),activeSequenceId='other-sequence'))
    else:pid='other-project'
    with pytest.raises(EditorSuiteError):suite.retry_job(pid,original['jobId'])
    assert not called


def test_real_assistant_failure_retry_is_review_only(stage,monkeypatch):
    suite,pid,_,_=stage;calls=[];project_before=suite._project_path(pid).read_bytes()
    def assist(project_id,spec,**kwargs):
        calls.append(spec.instruction)
        if len(calls)==1:raise EditorSuiteError('OFFLINE','Private offline',503,{'operation':'private'})
        return dict(proposal={'reply':'Renomear','actions':[{'type':'rename_project','name':'Proposed'}]})
    monkeypatch.setattr(suite,'assist',assist)
    first=suite.start_assistant(pid,AssistantCreate(expectedRevision=1,instruction='renomeie o projeto'))
    until(lambda:suite.get_job(first['jobId'])['status']=='failed')
    assert suite.get_job(first['jobId'])['error']['details']=={'operation':'private'}
    jobs=JobsController(suite);jobs.setProjectId(pid)
    copilot=CopilotController(suite);copilot.setProjectId(pid);copilot.setAutonomy('automatico')
    jobs.assistantJobSelected.connect(copilot.attachReplay)
    assert jobs.retryJob(first['jobId'])
    until(lambda:not copilot.busy)
    assert len(calls)==2 and copilot.proposal['actions'][0]['name']=='Proposed'
    assert suite._project_path(pid).read_bytes()==project_before
    assert not next(j for j in jobs.jobs if j['jobId']==first['jobId'])['canRetry']


def test_real_render_replay_writes_valid_media(stage,tmp_path,monkeypatch):
    suite,pid,_,_=stage;source=tmp_path/'original.mp4'
    subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i','color=red:s=320x180:r=30:d=1',
        '-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)],
        check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    asset=suite.add_local_file(pid,source)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
    worker=suite._render_worker;calls=[]
    def render(jid,*args):
        calls.append(jid)
        if len(calls)==1:suite._update_job(jid,status='failed',error={'code':'PRIVATE_RENDER_FAIL','message':'Private failure'})
        else:worker(jid,*args)
    monkeypatch.setattr(suite,'_render_worker',render)
    original=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],resolution='480p',encoder='cpu',outputDir=str(tmp_path/'out')))
    until(lambda:suite.get_job(original['jobId'])['status']=='failed')
    replay=suite.retry_job(pid,original['jobId'])
    until(lambda:suite.get_job(replay['jobId'])['status'] in ('completed','failed'))
    assert suite.get_job(replay['jobId'])['status']=='completed'
    output=next((tmp_path/'out').glob('*.mp4'))
    info=json.loads(subprocess.run([str(resolve_ffprobe()),'-v','error','-show_streams','-of','json',str(output)],capture_output=True,check=True,timeout=10,creationflags=subprocess.CREATE_NO_WINDOW).stdout)
    video=next(v for v in info['streams'] if v['codec_type']=='video')
    assert int(video['nb_frames'])==30 and video['height']==480 and video['codec_name']=='h264'
    decode=subprocess.run([str(resolve_ffmpeg()),'-v','error','-xerror','-i',str(output),'-f','null','-'],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    assert decode.returncode==0 and not decode.stderr


def test_old_active_jobs_and_older_pages_are_not_hidden(stage):
    _,_,_,_=stage;service=JobService()
    old=service.create('private','assistant','Old active')
    service.update(old['jobId'],createdAt='2000-01-01',status='running')
    for _ in range(65):
        job=service.create('private','assistant','Recent done');service.update(job['jobId'],status='completed')
    suite=SimpleNamespace(job_service=service)
    ctl=JobsController(suite);ctl.setProjectId('private')
    assert ctl.activeCount==1 and ctl.jobs[0]['jobId']==old['jobId'] and ctl.olderCount==15
    ctl.loadMore();assert len(ctl.jobs)==66 and ctl.olderCount==0


def test_transport_discloses_text_and_never_credentials(stage):
    _,_,config,_=stage
    report=describe(replace(config.ai,mode='cloud',provider='custom',base_url='https://user:private-url-pass@example.invalid/v1?key=private-query-key'))
    raw=json.dumps(report)
    assert report['scope']=='cloud' and not report['originalMediaSent'] and report['textContextSent']
    assert 'transcrições' in report['message'] and 'example.invalid' in report['destination']
    assert all(v not in raw for v in ('private-key-test','private-url-pass','private-query-key'))


def test_provider_change_refuses_queued_request_before_dispatch(stage,monkeypatch):
    suite,pid,config,_=stage;entered,release=threading.Event(),threading.Event();worker=suite._assistant_worker
    def delayed(*args):entered.set();assert release.wait(3);worker(*args)
    monkeypatch.setattr(suite,'_assistant_worker',delayed)
    called=[];monkeypatch.setattr(ai_bridge,'build_provider',lambda *args:called.append(args))
    token=suite.assistant_data_disclosure()['contextToken']
    job=suite.start_assistant(pid,AssistantCreate(expectedRevision=1,instruction='renomeie o projeto',providerContextToken=token))
    assert entered.wait(1)
    config.ai=replace(config.ai,base_url='http://different.invalid')
    release.set();until(lambda:suite.get_job(job['jobId'])['status']=='failed')
    assert suite.get_job(job['jobId'])['error']['code']=='PROVIDER_CHANGED' and not called
    with pytest.raises(EditorSuiteError,match='mudou'):suite.retry_job(pid,job['jobId'])


def test_jobs_qml_error_and_retry_click(stage,monkeypatch):
    suite,pid,_,_=stage
    def assist(*args,**kwargs):return dict(proposal={'reply':'Pronto','actions':[]})
    monkeypatch.setattr(suite,'assist',assist)
    request=AssistantCreate(expectedRevision=1,instruction='renomeie o projeto').model_dump(exclude_none=True)
    failed=captured_failure(suite,pid,'assistant',request)
    ctl=JobsController(suite);ctl.setProjectId(pid)
    engine=QQmlEngine();warnings=[];engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows))
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/JobsPanel.qml')))
    obj=component.createWithInitialProperties({'controller':ctl});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(1000,700);obj.setProperty('parent',window.contentItem());obj.setProperty('width',1000);obj.setProperty('height',700);window.show()
    def find(item,name):
        if item.objectName()==name:return item
        for child in item.childItems():
            result=find(child,name)
            if result:return result
        return None
    try:
        until(lambda:find(obj,'retryJob_'+failed['jobId']) is not None)
        error=find(obj,'jobError_'+failed['jobId']);assert 'PRIVATE_FAIL' in error.property('text')
        assert QMetaObject.invokeMethod(find(obj,'retryJob_'+failed['jobId']),'click')
        until(lambda:len(suite.job_service.list(pid,None))==2)
        assert not warnings,warnings
    finally:window.close();obj.deleteLater();QCoreApplication.processEvents()


def test_autonomous_failure_replay_is_job_and_one_history(stage,monkeypatch):
    from copilot.task_groups import get_history
    suite,pid,_,_=stage;calls=[]
    def assist(*args,**kwargs):
        calls.append(True)
        if len(calls)==1:raise EditorSuiteError('OFFLINE','Private provider offline',503)
        return dict(proposal={'reply':'Renomear','actions':[{'type':'rename_project','name':'Autonomous result'}]})
    monkeypatch.setattr(suite,'assist',assist)
    copilot=CopilotController(suite);copilot.setProjectId(pid);copilot.setAutonomy('autonomo')
    assert copilot.sendInstruction('renomeie o projeto',suite.assistant_data_disclosure()['contextToken'])
    until(lambda:not copilot.busy)
    original=suite.job_service.list(pid,None)[0]
    assert original['kind']=='assistant-autonomous' and original['status']=='failed'
    assert original['autonomousResult']['rollbackStatus']=='unchanged'
    jobs=JobsController(suite);jobs.setProjectId(pid);jobs.assistantJobSelected.connect(copilot.attachReplay)
    assert jobs.retryJob(original['jobId']);until(lambda:not copilot.busy)
    assert suite.get_project(pid)['name']=='Autonomous result'
    child=next(j for j in suite.job_service.list(pid,None) if j.get('replayOf')==original['jobId'])
    assert child['status']=='completed' and child['autonomousResult']['historyRecorded']
    get_history(suite).undo(suite,pid)
    assert suite.get_project(pid)['name']=='Original'


def test_autonomous_cancel_during_planning_preserves_project(stage):
    suite,pid,_,_=stage;entered,release=threading.Event(),threading.Event()
    def planner(*args):
        entered.set();assert release.wait(3)
        return [{'tool':'rename_project','args':{'name':'Must not apply'}}]
    job=suite.start_autonomous(pid,AssistantCreate(expectedRevision=1,instruction='renomeie o projeto'),propose=planner)
    assert entered.wait(1);suite.cancel_job(job['jobId']);release.set()
    until(lambda:suite.get_job(job['jobId'])['status']=='canceled')
    assert suite.get_project(pid)['name']=='Original'
    assert suite.get_job(job['jobId'])['autonomousResult']['undone']


def test_autonomous_late_cancel_does_not_claim_undo(stage,monkeypatch):
    from copilot.task_groups import get_history
    suite,pid,_,_=stage;entered,release=threading.Event(),threading.Event();holder={}
    history=get_history(suite);commit=history.commit
    def after_commit(*args,**kwargs):
        result=commit(*args,**kwargs);suite.cancel_job(holder['jid']);return result
    monkeypatch.setattr(history,'commit',after_commit)
    def planner(*args):
        entered.set();assert release.wait(3)
        return [{'tool':'rename_project','args':{'name':'Already committed'}}]
    job=suite.start_autonomous(pid,AssistantCreate(expectedRevision=1,instruction='renomeie o projeto'),propose=planner)
    holder['jid']=job['jobId'];assert entered.wait(1);release.set()
    until(lambda:suite.get_job(job['jobId'])['status']=='completed')
    state=suite.get_job(job['jobId'])
    assert state['cancelTooLate'] and state['autonomousResult']['ok']
    assert suite.get_project(pid)['name']=='Already committed'


def test_autonomous_cancel_failed_rollback_remains_failed(stage,monkeypatch):
    import copilot.autonomous as autonomous
    from copilot.task_groups import get_history
    suite,pid,_,_=stage;entered,release=threading.Event(),threading.Event();holder={}
    real=autonomous.call
    def cancel_after_step(*args,**kwargs):
        result=real(*args,**kwargs);suite.cancel_job(holder['jid']);return result
    monkeypatch.setattr(autonomous,'call',cancel_after_step)
    def failed_restore(*args):raise EditorSuiteError('PRIVATE_RECOVERY_FAILED','Private restore failure',500)
    monkeypatch.setattr(get_history(suite),'_restore',failed_restore)
    def planner(*args):
        entered.set();assert release.wait(3)
        return [{'tool':'rename_project','args':{'name':'Partial change'}}]
    job=suite.start_autonomous(pid,AssistantCreate(expectedRevision=1,instruction='renomeie o projeto'),propose=planner)
    holder['jid']=job['jobId'];assert entered.wait(1);release.set()
    until(lambda:suite.get_job(job['jobId'])['status']=='failed')
    state=suite.get_job(job['jobId'])
    assert state['autonomousResult']['undone'] is False and state['autonomousResult']['rollbackStatus']=='failed'
    assert 'PRIVATE_RECOVERY_FAILED' in state['error']['details']
    assert suite.get_project(pid)['name']=='Partial change'


def test_autonomous_queued_project_change_refused_before_planning(stage,monkeypatch):
    suite,pid,_,_=stage;entered,release=threading.Event(),threading.Event();called=[]
    worker=suite._autonomous_job_worker
    def delayed(*args):entered.set();assert release.wait(3);worker(*args)
    monkeypatch.setattr(suite,'_autonomous_job_worker',delayed)
    def planner(*args):called.append(True);return [{'tool':'rename_project','args':{'name':'Wrong revision'}}]
    job=suite.start_autonomous(pid,AssistantCreate(expectedRevision=1,instruction='renomeie o projeto'),propose=planner)
    assert entered.wait(1)
    suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='User revision'))
    release.set();until(lambda:suite.get_job(job['jobId'])['status']=='failed')
    assert not called and suite.get_project(pid)['name']=='User revision'
    assert 'REVISION_CONFLICT' in suite.get_job(job['jobId'])['error']['message']
    assert suite.get_job(job['jobId'])['autonomousResult']['rollbackStatus']=='not-started'


def test_observed_provider_payload_is_text_context_not_original_media(stage,monkeypatch,tmp_path):
    import providers
    suite,pid,_,_=stage;source=tmp_path/'private-name.mp4';posts=[]
    subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i','color=red:s=160x90:r=30:d=1',
        '-c:v','libx264','-pix_fmt','yuv420p',str(source)],check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    asset=suite.add_local_file(pid,source)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
    project=suite.get_project(pid);analysis=suite._project_dir(pid)/'analysis/private.json'
    analysis.parent.mkdir(exist_ok=True)
    analysis.write_text(json.dumps(dict(source='project',sourceRevision=project['revision'],createdAt='private',
        segments=[dict(text='Private transcript text',start=0,end=1)])),encoding='utf-8')
    def http(url,payload=None,**kwargs):
        if payload is None:return {'data':[{'id':'private-model'}]}
        posts.append(payload)
        return {'choices':[{'message':{'content':json.dumps(dict(reply='Renomear',actions=[dict(type='rename_project',name='Proposed')]))}}]}
    monkeypatch.setattr(providers,'_http_json',http)
    monkeypatch.setattr(ai_bridge,'triage_edit_request',None)
    result=suite.assist(pid,AssistantCreate(expectedRevision=project['revision'],instruction='renomeie o projeto para Proposed'))
    assert result['proposal']['actions'][0]['type']=='rename_project' and len(posts)==1
    payload=posts[0];serialized=json.dumps(payload,ensure_ascii=False)
    assert all(isinstance(message['content'],str) for message in payload['messages'])
    assert 'private-name.mp4' in serialized and 'Private transcript text' in serialized
    assert str(source) not in serialized and 'image_url' not in serialized and 'data:video' not in serialized
    assert suite.get_project(pid)['name']=='Original'


def test_copilot_qml_disclosure_and_sealed_send(stage,monkeypatch):
    suite,pid,_,_=stage
    monkeypatch.setattr(suite,'capabilities',lambda:{'assistant':dict(configured=True,disabled=False,
        providerLabel='Private provider',model='private-model',connectionState='unknown')})
    monkeypatch.setattr(suite,'assist',lambda *args,**kwargs:dict(proposal={'reply':'No changes','actions':[]}))
    ctl=CopilotController(suite);ctl.setProjectId(pid)
    engine=QQmlEngine();warnings=[];engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows))
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/CopilotPanel.qml')))
    obj=component.createWithInitialProperties({'controller':ctl});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(1000,800);obj.setProperty('parent',window.contentItem());obj.setProperty('width',1000);obj.setProperty('height',800);window.show()
    try:
        QCoreApplication.processEvents()
        notice=obj.findChild(QObject,'copilotDataDisclosure')
        assert 'transcrições' in notice.property('text') and 'private.invalid' in notice.property('text')
        obj.findChild(QObject,'copilotPrompt').setProperty('text','renomeie o projeto')
        assert QMetaObject.invokeMethod(obj.findChild(QObject,'copilotSend'),'click')
        until(lambda:not ctl.busy)
        job=suite.job_service.list(pid,None)[0]
        assert job['retryRequest']['providerContextToken']==suite.assistant_data_disclosure()['contextToken']
        assert not job['dataDisclosure']['originalMediaSent'] and not warnings,warnings
    finally:window.close();obj.deleteLater();QCoreApplication.processEvents()


def test_autonomous_queue_handoff_discards_switched_project(stage,monkeypatch):
    suite,pid,_,_=stage;other=suite.create_project(ProjectCreate(name='Other'))['projectId']
    entered,release=threading.Event(),threading.Event();holder={}
    ctl=CopilotController(suite);ctl.setProjectId(pid);ctl.setAutonomy('autonomo')
    def planner(*args):
        entered.set();assert release.wait(3)
        return [{'tool':'rename_project','args':{'name':'Must not apply'}}]
    ctl.autonomous_propose=planner;start=suite.start_autonomous
    def switch_after_queue(*args,**kwargs):
        job=start(*args,**kwargs);holder['jid']=job['jobId']
        assert entered.wait(1);ctl.setProjectId(other)
        return job
    monkeypatch.setattr(suite,'start_autonomous',switch_after_queue)
    try:
        assert not ctl.sendInstruction('renomeie o projeto')
    finally:release.set()
    until(lambda:suite.get_job(holder['jid'])['status'] in ('completed','failed','canceled'))
    assert suite.get_job(holder['jid'])['status']=='canceled'
    assert suite.get_project(pid)['name']=='Original' and suite.get_project(other)['name']=='Other'
    assert ctl.projectId==other and not ctl.busy
