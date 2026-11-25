"""Cancellable real proxy jobs, UI failure/retry and shutdown in a private window."""
from threading import Event
from copy import deepcopy
import hashlib
import pytest
from PySide6.QtCore import QMetaObject,QThread
from tests.test_commands_desktop import stage as stage,_visual_item
from tests.test_media_remove_qml import wait
from tests.test_media_bin import _make_hd
from engines.media.process import MediaProcessCancelled

pytestmark=pytest.mark.ffmpeg


def prepare(stage,tmp_path):
    suite=stage['suite'];projects=stage['projectController'];media=stage['mediaController']
    path=tmp_path/'Câmera HD.mp4';_make_hd(path,size='1920x1080')
    pid=projects.createProject('Cancelamento e recuperação')
    asset=suite.add_local_file(pid,path);aid=asset['assetId']
    suite.ensure_asset_previews(pid,aid)
    assert projects.openProject(pid)
    wait(lambda:not media.tasks.active)
    return suite,pid,aid,media,path


def test_cancel_proxy_preserves_old_generation_and_reaps_encoder(stage,tmp_path):
    suite,pid,aid,_,_=prepare(stage,tmp_path)
    suite.create_proxy(pid,aid,'540p');old,_=suite.proxy_path(pid,aid)
    digest=hashlib.sha256(old.read_bytes()).hexdigest();document=suite._project_path(pid).read_bytes()
    entries=set(old.parent.iterdir());cancel=Event();processes=[]
    def started(process):processes.append(process);cancel.set()
    with pytest.raises(MediaProcessCancelled):suite.create_proxy(pid,aid,'720p',cancel_event=cancel,process_started=started)
    assert processes and processes[0].poll() is not None
    assert set(old.parent.iterdir())==entries and suite._project_path(pid).read_bytes()==document
    assert suite.proxy_path(pid,aid)[0]==old and hashlib.sha256(old.read_bytes()).hexdigest()==digest


def test_failed_job_has_real_retry_and_main_thread_delivery(stage,tmp_path):
    suite,pid,aid,media,_=prepare(stage,tmp_path);tasks=media.tasks
    ffmpeg=suite.ffmpeg;before=suite._project_path(pid).read_bytes();threads=[]
    tasks.changed.connect(lambda:threads.append(QThread.currentThread()==tasks.thread()))
    suite.ffmpeg=str(tmp_path/'missing-ffmpeg.exe')
    try:
        assert media.createProxyWithPreset(aid,'540p')
        wait(lambda:not tasks.active)
        assert tasks.status=='failed' and tasks.canRetry
        assert suite._project_path(pid).read_bytes()==before
    finally:suite.ffmpeg=ffmpeg
    button=_visual_item(stage,'mediaTaskRetry');assert button.isVisible()
    assert QMetaObject.invokeMethod(button,'clicked')
    wait(lambda:not tasks.active)
    assert tasks.status=='completed' and tasks.progress==100 and all(threads)
    assert suite.proxy_path(pid,aid)[0].is_file()
    assert stage['timelineController'].revision==suite.get_project(pid)['revision']
    assert not stage['warnings'],stage['warnings']


def test_shutdown_cancels_active_pipeline_and_joins_its_worker(stage,tmp_path,monkeypatch):
    suite,pid,aid,media,_=prepare(stage,tmp_path);entered=Event();processes=[]
    from engines.media import process as runner
    run=runner.run_media_process
    def slow(cmd,**kwargs):
        if '-c:v' in cmd:
            def started(proc):processes.append(proc);entered.set()
            kwargs['process_started']=started
            cmd=[cmd[0],'-re',*cmd[1:]]
        return run(cmd,**kwargs)
    monkeypatch.setattr(runner,'run_media_process',slow)
    before=deepcopy(suite.get_project(pid)['clips'])
    assert media.createProxyWithPreset(aid,'540p')
    wait(entered.is_set)
    media.shutdown()
    assert not media.tasks._thread.is_alive() and not media.tasks.active
    assert processes and all(p.poll() is not None for p in processes)
    assert suite.get_project(pid)['clips']==before


def test_batch_failure_keeps_processing_other_assets_and_retries_only_failed(stage,tmp_path,monkeypatch):
    from editor_suite import EditorSuiteError
    suite=stage['suite'];projects=stage['projectController'];media=stage['mediaController']
    source=tmp_path/'Batch HD.mp4';_make_hd(source)
    pid=projects.createProject('Failure isolation')
    first=suite.add_local_file(pid,source)['assetId'];second=suite.add_local_file(pid,source)['assetId']
    original=suite.ensure_asset_previews;calls=[];fail=[True]
    def fault(project_id,aid,**kwargs):
        calls.append(aid)
        if aid==first and fail[0]:raise EditorSuiteError('PREVIEW_FAILED','Private first-asset failure',503)
        return original(project_id,aid,**kwargs)
    monkeypatch.setattr(suite,'ensure_asset_previews',fault)
    assert projects.openProject(pid)
    wait(lambda:not media.tasks.active)
    assert media.tasks.status=='failed' and media.tasks.canRetry
    thumb=suite.asset_preview_file(pid,second,'thumb')
    assert thumb is not None and calls==[first,second]
    digest=hashlib.sha256(thumb.read_bytes()).hexdigest();fail[0]=False
    assert media.tasks.retry();wait(lambda:not media.tasks.active)
    assert media.tasks.status=='completed' and calls==[first,second,first]
    assert hashlib.sha256(thumb.read_bytes()).hexdigest()==digest
