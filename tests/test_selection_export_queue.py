"""Selection in the normal asynchronous renderer; original timeline stays intact."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'backend')]
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
from editor_suite import ProjectCreate,ClipCreate,RenderCreate,RegionPatch
from editor_core.common import EditorSuiteError
from desktop.controllers.export_controller import ExportController
from desktop.controllers.timeline_controller import TimelineController
from PySide6.QtGui import QGuiApplication


@pytest.fixture
def scene(tmp_path):
    app=QGuiApplication.instance() or QGuiApplication([])
    source=tmp_path/'red.mp4'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','color=red:s=320x240:r=30:d=2',
                    '-f','lavfi','-i','sine=frequency=660:duration=2:sample_rate=48000',
                    '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)],check=True,timeout=15,
                   creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    suite=create_suite(tmp_path/'suite');p=suite.create_project(ProjectCreate(name='Selection',width=320,height=240,fps=30));pid=p['projectId']
    asset=suite.add_local_file(pid,source);ids=[]
    for start in (0.,3.,6.):
        p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],assetId=asset['assetId'],track='video',timelineStart=start,sourceEnd=1.))
        ids.append(next(c['clipId'] for c in p['clips'] if c['timelineStart']==start))
    timeline=TimelineController(suite);timeline.setProjectId(pid)
    export=ExportController(suite);export.bindTimeline(timeline);export.setProjectId(pid)
    try:yield app,suite,pid,ids,timeline,export,tmp_path
    finally:export._poller.stop();shutdown_suite(suite)


def wait(suite,job):
    deadline=time.monotonic()+25
    while time.monotonic()<deadline:
        state=suite.get_job(job)
        if state['status'] in ('completed','failed','canceled'):return state
        time.sleep(.01)
    pytest.fail('Render timeout')


def test_selection_job_preserves_gap_and_original_clock(scene):
    _,suite,pid,ids,_,_,folder=scene
    before=suite.get_project(pid)
    job=suite.start_render(pid,RenderCreate(expectedRevision=before['revision'],selectedClipIds=ids[1:],outputDir=str(folder),resolution='480p'))
    state=wait(suite,job['jobId']);assert state['status']=='completed',state
    exported=state['result']['export'];assert exported['scope']=='selection' and exported['selectedClipIds']==ids[1:]
    path=Path(exported['absolutePath'])
    probe=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-of','json',str(path)],capture_output=True,check=True,timeout=10).stdout)
    video=next(s for s in probe['streams'] if s['codec_type']=='video')
    assert int(video['nb_frames'])==120 and abs(float(video['duration'])-4)<.001
    raw=subprocess.run([resolve_ffmpeg(),'-v','error','-i',str(path),'-vf','scale=1:1','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=10).stdout
    assert raw[0]>180 and max(raw[50*3:51*3])<15 and raw[100*3]>180
    import numpy as np
    pcm=np.frombuffer(subprocess.run([resolve_ffmpeg(),'-v','error','-i',str(path),'-vn','-ac','1','-ar','8000','-f','f32le','-'],capture_output=True,check=True,timeout=10).stdout,dtype='<f4')
    assert np.sqrt(np.mean(pcm[800:6400]**2))>.07 and np.sqrt(np.mean(pcm[12000:20000]**2))<.001
    after=suite.get_project(pid);assert after['clips']==before['clips'] and after.get('region')==before.get('region')
    assert suite.selection_export_info(pid,ids[1:])['duration']==4


@pytest.mark.parametrize('kind',['stale','conflict'])
def test_invalid_selection_refused_before_job(scene,kind):
    _,suite,pid,ids,_,_,_=scene
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError) as error:
        suite.start_render(pid,RenderCreate(expectedRevision=before['revision'],selectedClipIds=['missing'] if kind=='stale' else [ids[0]],regionOnly=kind=='conflict'))
    assert error.value.code==('EXPORT_SELECTION_STALE' if kind=='stale' else 'EXPORT_SCOPE_CONFLICT')
    assert not suite.job_service.list()


def test_desktop_selection_and_inout_are_exclusive_and_capture_ids(scene,monkeypatch):
    _,suite,pid,ids,timeline,export,_=scene
    timeline.selectClip(ids[1]);assert export.selectionCount==1
    export.setSelectionOnly(True);export.setRegionOnly(True);assert export.regionOnly and not export.selectionOnly
    export.setSelectionOnly(True);assert not export.regionOnly
    calls=[]
    monkeypatch.setattr(suite,'start_render',lambda _pid,spec:calls.append(spec) or {'jobId':'captured'})
    assert export.startExport('480p','mp4','cpu',30.,'')
    timeline.selectClip(ids[2]);assert calls[0].selectedClipIds==[ids[1]]
    assert calls[0].resolution=='480p' and calls[0].fps==30


def test_empty_selection_does_not_fall_back_to_whole_sequence(scene):
    _,suite,_,_,_,export,_=scene
    export.setSelectionOnly(True);errors=[];export.errorOccurred.connect(errors.append)
    assert not export.startExport('480p','mp4','cpu',30.,'')
    assert 'Selecione' in errors[-1] and not suite.job_service.list()


def test_inout_stays_on_original_sequence_clock(scene):
    _,suite,pid,_,_,_,folder=scene
    before=suite.get_project(pid)
    p=suite.set_region(pid,RegionPatch(expectedRevision=before['revision'],regionIn=3.2,regionOut=3.8))
    job=suite.start_render(pid,RenderCreate(expectedRevision=p['revision'],regionOnly=True,outputDir=str(folder)))
    state=wait(suite,job['jobId']);assert state['status']=='completed',state
    out=state['result']['export'];assert out['scope']=='inout' and out['selectedClipIds']==[]
    probe=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-of','json',out['absolutePath']],capture_output=True,check=True,timeout=10).stdout)
    video=next(s for s in probe['streams'] if s['codec_type']=='video')
    assert int(video['nb_frames'])==18 and abs(float(video['duration'])-.6)<.001
    assert suite.get_project(pid)['clips']==before['clips']


def test_qml_selection_toggle_and_start_use_same_queue(scene,monkeypatch):
    from PySide6.QtCore import QObject,QUrl,QMetaObject,QCoreApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from PySide6.QtQuick import QQuickWindow
    _,suite,_,ids,timeline,export,_=scene
    timeline.selectClip(ids[1]);calls=[]
    monkeypatch.setattr(suite,'start_render',lambda _pid,spec:calls.append(spec) or {'jobId':'captured'})
    engine=QQmlEngine();warnings=[];engine.warnings.connect(lambda rows:warnings.extend(w.toString() for w in rows))
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(ROOT/'desktop/qml/ExportDialog.qml')))
    obj=component.createWithInitialProperties({'controller':export});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(1000,800);obj.setProperty('parent',window.contentItem());window.show()
    QMetaObject.invokeMethod(obj,'open');QCoreApplication.processEvents()
    toggle=obj.findChild(QObject,'exportSelectionOnly');assert toggle and toggle.property('enabled')
    assert QMetaObject.invokeMethod(toggle,'click');QCoreApplication.processEvents();assert export.selectionOnly
    start=obj.findChild(QObject,'startExportButton');assert start.property('enabled')
    QMetaObject.invokeMethod(start,'clicked');export._poller.stop();assert calls and calls[0].selectedClipIds==[ids[1]]
    assert not warnings,warnings
    QMetaObject.invokeMethod(obj,'close');window.close();obj.deleteLater();QCoreApplication.processEvents()
