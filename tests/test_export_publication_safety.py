"""Real filesystem publication races and destination capacity, without user files."""
import errno
import os
import sys
import threading
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'backend')]
from app.bootstrap import create_suite,shutdown_suite
from editor_suite import ProjectCreate,RenderCreate
from editor_core.common import EditorSuiteError
from editor_core.render import RenderMixin


def test_worker_preserves_file_created_during_render(tmp_path,monkeypatch):
    from app.bootstrap import resolve_ffmpeg
    from editor_suite import ClipCreate
    source=tmp_path/'source.mp4'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','color=red:s=320x240:r=30:d=0.5',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(source)],check=True,timeout=15,
                   creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    suite=create_suite(tmp_path/'suite');out=tmp_path/'output';out.mkdir()
    try:
        p=suite.create_project(ProjectCreate(name='Collision',width=320,height=240,fps=30));pid=p['projectId']
        asset=suite.add_local_file(pid,source)
        p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],assetId=asset['assetId'],track='video',sourceEnd=.5))
        sentinel=out/'same.mp4'
        monkeypatch.setattr(suite,'_export_filename',lambda *_args:'same.mp4')
        original=suite._render_command
        def concurrent_file(*args,**kwargs):
            result=original(*args,**kwargs)
            sentinel.write_bytes(b'competing export must survive')
            return result
        monkeypatch.setattr(suite,'_render_command',concurrent_file)
        job=suite.start_render(pid,RenderCreate(expectedRevision=p['revision'],outputDir=str(out)))
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            state=suite.get_job(job['jobId'])
            if state['status'] in ('completed','failed','canceled'):break
            time.sleep(.02)
        assert state['status']=='completed',state
        assert sentinel.read_bytes()==b'competing export must survive'
        actual=Path(state['result']['export']['absolutePath'])
        assert actual!=sentinel and actual.stat().st_size>100
    finally:shutdown_suite(suite)


def test_publication_never_replaces_competing_file(tmp_path):
    candidate=tmp_path/'film.mp4';candidate.write_bytes(b'other export')
    partial=tmp_path/'.own.partial.mp4';partial.write_bytes(b'complete new export')
    actual=RenderMixin._publish_export(partial,candidate)
    assert candidate.read_bytes()==b'other export'
    assert actual!=candidate and actual.read_bytes()==b'complete new export'
    assert not partial.exists()


def test_start_checks_actual_destination_before_job(tmp_path,monkeypatch):
    import editor_core.render as module
    suite=create_suite(tmp_path/'suite');out=tmp_path/'external';out.mkdir()
    try:
        project=suite.create_project(ProjectCreate(name='Capacity'))
        checked=[]
        def capacity(path):
            checked.append(Path(path))
            return SimpleNamespace(free=1 if Path(path)==out else 10**12)
        monkeypatch.setattr(module.shutil,'disk_usage',capacity)
        with pytest.raises(EditorSuiteError) as error:
            suite.start_render(project['projectId'],RenderCreate(expectedRevision=project['revision'],outputDir=str(out)))
        assert error.value.code=='LOW_DISK_SPACE'
        assert out in checked and not suite.job_service.list()
    finally:shutdown_suite(suite)


def test_two_publishers_with_same_name_keep_both(tmp_path):
    gate=threading.Barrier(2);results=[];errors=[]
    def publish(index):
        try:
            partial=tmp_path/f'.{index}.partial.mp4';partial.write_bytes(bytes([index])*4096)
            gate.wait(timeout=5)
            results.append(RenderMixin._publish_export(partial,tmp_path/'same.mp4'))
        except BaseException as exc:errors.append(exc)
    workers=[threading.Thread(target=publish,args=(n,)) for n in (1,2)]
    for thread in workers:thread.start()
    for thread in workers:thread.join(timeout=8)
    assert not errors and all(not t.is_alive() for t in workers)
    assert len(set(results))==2 and {p.read_bytes() for p in results}=={bytes([n])*4096 for n in (1,2)}
    assert not list(tmp_path.glob('.*partial*'))


def test_publication_write_failure_keeps_partial_and_existing(tmp_path,monkeypatch):
    original=tmp_path/'same.mp4';original.write_bytes(b'preserve')
    partial=tmp_path/'.partial.mp4';partial.write_bytes(b'render')
    def fail(*_args,**_kwargs):raise OSError(errno.ENOSPC,'No space left')
    monkeypatch.setattr(os,'rename' if os.name=='nt' else 'link',fail)
    with pytest.raises(OSError) as error:RenderMixin._publish_export(partial,original)
    assert error.value.errno==errno.ENOSPC
    assert original.read_bytes()==b'preserve' and partial.read_bytes()==b'render'


@pytest.mark.parametrize('failure',['capacity','permission','disk_full'])
def test_worker_rechecks_queue_destination_and_cleans_failed_work(tmp_path,monkeypatch,failure):
    import editor_core.render as module
    suite=create_suite(tmp_path/'suite');out=tmp_path/'out';out.mkdir()
    sentinel=out/'keep.mp4';sentinel.write_bytes(b'existing')
    try:
        project=suite.create_project(ProjectCreate(name='Failure'));pid=project['projectId']
        job=suite._create_job(pid,'render','queued')
        if failure=='capacity':
            monkeypatch.setattr(module.shutil,'disk_usage',lambda _path:SimpleNamespace(free=0))
        else:
            def failing_command(*args,**kwargs):
                args[1].write_bytes(b'partial must be removed')
                raise OSError(errno.ENOSPC if failure=='disk_full' else errno.EACCES,'injected real write failure')
            monkeypatch.setattr(suite,'_render_command',failing_command)
        suite._render_worker(job['jobId'],pid,RenderCreate(expectedRevision=project['revision'],outputDir=str(out)).model_dump(),project)
        state=suite.get_job(job['jobId'])
        assert state['status']=='failed'
        assert state['error']['code']==('OUTPUT_IO_ERROR' if failure=='permission' else 'LOW_DISK_SPACE')
        assert sentinel.read_bytes()==b'existing' and list(out.iterdir())==[sentinel]
        assert not (suite._project_dir(pid)/'work'/job['jobId']).exists()
        assert not suite.job_service.processes
    finally:shutdown_suite(suite)
