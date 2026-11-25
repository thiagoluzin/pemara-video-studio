"""Resource validation belongs to workers and cannot publish unverified frames."""
from types import SimpleNamespace
import os
import hashlib
import subprocess
import time

import pytest
from PySide6.QtGui import QGuiApplication

from app.bootstrap import create_suite, shutdown_suite, resolve_ffmpeg
from desktop.controllers.preview_controller import PreviewController
from editor_suite import ProjectCreate, ClipCreate, PreviewCreate, RegionPatch


def test_saved_interpolated_preview_requires_worker_validation():
    app=QGuiApplication.instance() or QGuiApplication([])
    assert app
    p=dict(projectId='verify',revision=1,assets=[],clips=[dict(track='video',timeInterpolation='optical_flow')])
    def forbidden(*args,**kwargs):
        raise AssertionError('UI must not accept the old MP4 without resource verification')
    suite=SimpleNamespace(get_project=lambda _pid:p,preview_state=forbidden)
    controller=PreviewController(suite)
    try:
        controller.setProjectId('verify')
        assert controller.state=='waiting' and not controller._path and controller._debounce.isActive()
    finally:controller.shutdown()


@pytest.fixture
def scene(tmp_path):
    path=tmp_path/'source.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=30:d=2',
        '-c:v','ffv1',str(path)],check=True,capture_output=True,timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    suite=create_suite(tmp_path/'suite');p=suite.create_project(ProjectCreate(name='Interpolation safety',width=320,height=240,fps=30));pid=p['projectId']
    asset=suite.add_local_file(pid,path)
    p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],speed=.25,timeInterpolation='optical_flow'))
    try:yield suite,pid,p
    finally:shutdown_suite(suite)


def terminal(suite,job):
    end=time.monotonic()+90
    while time.monotonic()<end:
        row=suite.get_job(job['jobId'])
        if row['status'] in ('failed','completed','canceled'):return row
        time.sleep(.01)
    raise AssertionError('Job did not finish')


def test_changed_resource_after_interpolation_does_not_publish_segments(scene,monkeypatch):
    from editor_core import interpolation_cache
    suite,pid,p=scene;original=interpolation_cache.verify_resources;calls=[]
    path=suite._asset_local_path(p,p['assets'][0]['assetId'])
    def mutate_then_verify(suite,project,job,expected):
        calls.append(job)
        with path.open('ab') as stream:stream.write(b'changed after render')
        return original(suite,project,job,expected)
    monkeypatch.setattr(interpolation_cache,'verify_resources',mutate_then_verify)
    row=terminal(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=p['revision'],resolutionDivisor=1,segmentCache=True)))
    assert calls and row['status']=='failed' and row['error']['code']=='INTERPOLATION_SOURCE_CHANGED',row
    assert not list(suite._preview_dir(pid).glob('*.mp4'))
    assert not list((suite._preview_dir(pid)/'segments').glob('*.nut'))


def test_cancel_during_resource_hash_cannot_publish_preview(scene,monkeypatch):
    from editor_core import smart_export
    suite,pid,p=scene;original=smart_export._checked_digest;calls=[]
    def cancel(suite,job,path):
        calls.append(job);suite.cancel_job(job)
        return original(suite,job,path)
    monkeypatch.setattr(smart_export,'_checked_digest',cancel)
    row=terminal(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=p['revision'],resolutionDivisor=1,segmentCache=True)))
    assert calls and row['status']=='canceled',row
    assert not list(suite._preview_dir(pid).glob('*.mp4'))


def test_interpolated_region_reuses_only_verified_window_with_local_clock(scene):
    suite,pid,p=scene
    p=suite.set_region(pid,RegionPatch(expectedRevision=p['revision'],regionIn=2.015,regionOut=3.985))
    first=terminal(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=p['revision'],resolutionDivisor=1,
        segmentCache=True,regionOnly=True,sourceKey='a'*32)))
    assert first['status']=='completed',first
    a=first['result']['preview'];path=suite._preview_dir(pid)/a['filename']
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    assert a['outputStart']==61/30 and a['outputEnd']==4 and a['frameClock']['frames']==59
    assert 'segmentCache' not in a and not a['interpolationCache']['wholeReused']
    second=terminal(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=p['revision'],resolutionDivisor=1,
        segmentCache=True,regionOnly=True,sourceKey='b'*32)))
    assert second['status']=='completed',second
    b=second['result']['preview']
    assert b['interpolationCache']['wholeReused'] and b['interpolationCache']['sourceHashesVerified']
    assert hashlib.sha256((suite._preview_dir(pid)/b['filename']).read_bytes()).hexdigest()==digest
    assert not (suite._preview_dir(pid)/'segments').exists()
