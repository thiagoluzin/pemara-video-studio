"""Caption output clocks, safe publication and actual burn/sidecar/none media."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'backend')]
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
from editor_core.caption_delivery import output_segments
from editor_core.caption_formats import parse_caption_text
from editor_suite import ProjectCreate,ClipCreate,RenderCreate,RegionPatch


def video(cid,start=0,**extra):
    return dict(clipId=cid,track='video',assetId='v',timelineStart=start,sourceStart=0,sourceEnd=2,duration=2,**extra)


def test_caption_clock_accounts_for_transition_and_window(tmp_path):
    p=dict(clips=[video('one'),video('two',2,transitionIn=dict(type='fade',duration=.5)),
                  dict(clipId='caption',track='caption',timelineStart=2.2,duration=.6,text='Olá')])
    rows=output_segments(p);assert len(rows)==1
    assert rows[0]['start']==pytest.approx(1.7) and rows[0]['end']==pytest.approx(2.3)
    suite=create_suite(tmp_path/'suite')
    try:
        result=suite.write_caption_sidecar(p,tmp_path/'video.mp4','srt',window=(2.1,2.9))
        cues=parse_caption_text('x.srt',Path(result['path']).read_text(encoding='utf-8'))['segments']
        assert cues[0]['start']==pytest.approx(.1) and cues[0]['end']==pytest.approx(.7)
    finally:shutdown_suite(suite)


@pytest.mark.parametrize('attrs,expected',[
    ({},(3.25,3.75)),({'speed':2},(3.125,3.375)),
    ({'speed':2,'reverse':True},(3.625,3.875)),
    ({'freeze':True,'sourceStart':.5},(3.,5.)),
    ({'speedRamp':[{'t':0,'speed':1},{'t':.5,'speed':2}]},(3.25,3.625)),
])
def test_nested_caption_uses_parent_temporal_map(attrs,expected):
    parent=video('parent',3);parent.pop('assetId');parent.update(sequenceId='child',**attrs)
    child=dict(sequenceId='child',clips=[video('inside'),dict(clipId='cue',track='caption',timelineStart=.25,duration=.5,text='Nested')])
    rows=output_segments(dict(activeSequenceId='root',clips=[parent],sequences=[child]))
    assert min(r['start'] for r in rows)==pytest.approx(expected[0])
    assert max(r['end'] for r in rows)==pytest.approx(expected[1])


def test_sidecar_preserves_existing_file_and_cleans_temporary(tmp_path):
    suite=create_suite(tmp_path/'suite');old=tmp_path/'movie.srt';old.write_bytes(b'keep existing')
    try:
        project=dict(clips=[video('v'),dict(clipId='c',track='caption',timelineStart=.2,duration=.5,text='New')])
        result=suite.write_caption_sidecar(project,tmp_path/'movie.mp4','srt')
        assert old.read_bytes()==b'keep existing' and Path(result['path'])!=old
        assert 'New' in Path(result['path']).read_text(encoding='utf-8')
        assert not list(tmp_path.glob('.pvs-caption-*'))
    finally:shutdown_suite(suite)


@pytest.fixture
def scene(tmp_path):
    from PySide6.QtGui import QGuiApplication
    app=QGuiApplication.instance() or QGuiApplication([])
    source=tmp_path/'black.mp4';native=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','color=black:s=320x240:r=30:d=2',
                    '-f','lavfi','-i','sine=frequency=660:duration=2:sample_rate=48000','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)],check=True,timeout=15,creationflags=native)
    suite=create_suite(tmp_path/'suite');pid=suite.create_project(ProjectCreate(name='Caption modes',width=320,height=240,fps=30))['projectId']
    asset=suite.add_local_file(pid,source)
    for n,start in enumerate((0,2)):
        suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],timelineStart=start,sourceEnd=2,transitionIn={'type':'fade','duration':.5} if n else None))
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='caption',timelineStart=2.2,duration=.6,text='Olá Pemara'))
    try:yield app,suite,pid,tmp_path
    finally:shutdown_suite(suite)


def export(suite,pid,folder,**kwargs):
    job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],outputDir=str(folder),**kwargs))
    end=time.monotonic()+25
    while time.monotonic()<end:
        state=suite.get_job(job['jobId'])
        if state['status'] in ('completed','failed','canceled'):break
        time.sleep(.01)
    assert state['status']=='completed',state
    return state


def test_real_burn_sidecar_none_and_scoped_outputs(scene):
    import numpy as np
    _,suite,pid,folder=scene;results={};raws={};before=suite.get_project(pid)
    for label,settings in [('burn',dict(burnCaptions=True)),('sidecar',dict(burnCaptions=False,captionSidecar='srt')),('none',dict(burnCaptions=False))]:
        state=export(suite,pid,folder,**settings);out=state['result']['export'];results[label]=out
        raw=subprocess.run([resolve_ffmpeg(),'-v','error','-i',out['absolutePath'],'-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=15).stdout
        raws[label]=np.frombuffer(raw,dtype='u1').reshape(-1,240,320,3)
        assert len(raws[label])==105
        if label!='sidecar':assert out['captionSidecar'] is None
    assert np.array_equal(raws['sidecar'],raws['none'])
    assert np.count_nonzero(raws['burn'][60]>180)>100 and np.max(raws['burn'][40])<20
    assert np.max(raws['none'])<20
    sidecar=results['sidecar']['captionSidecar'];cues=parse_caption_text('x.srt',Path(sidecar['path']).read_text(encoding='utf-8'))['segments']
    assert cues[0]['text']=='Olá Pemara' and cues[0]['start']==pytest.approx(1.7) and cues[0]['end']==pytest.approx(2.3)
    ids=[c['clipId'] for c in before['clips'] if c['timelineStart']>=2]
    selected=export(suite,pid,folder,burnCaptions=False,captionSidecar='vtt',selectedClipIds=ids)['result']['export']
    cues=parse_caption_text('x.vtt',Path(selected['captionSidecar']['path']).read_text(encoding='utf-8'))['segments'];assert cues[0]['start']==pytest.approx(.2)
    suite.set_region(pid,RegionPatch(expectedRevision=suite.get_project(pid)['revision'],regionIn=2.1,regionOut=2.9))
    region=export(suite,pid,folder,burnCaptions=False,captionSidecar='ass',regionOnly=True)['result']['export']
    cues=parse_caption_text('x.ass',Path(region['captionSidecar']['path']).read_text(encoding='utf-8'))['segments'];assert cues[0]['start']==pytest.approx(.1) and cues[0]['end']==pytest.approx(.7)
    for output in [*results.values(),selected,region]:
        probe=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-of','json',output['absolutePath']],capture_output=True,check=True,timeout=10).stdout)
        assert any(s['codec_name']=='aac' for s in probe['streams'])
        decoded=subprocess.run([resolve_ffmpeg(),'-v','error','-i',output['absolutePath'],'-f','null','-'],capture_output=True,timeout=10)
        assert decoded.returncode==0 and not decoded.stderr
    assert suite.get_project(pid)['clips']==before['clips']


@pytest.mark.parametrize('problem',['error','empty'])
def test_requested_sidecar_failure_is_reported_without_losing_video(scene,monkeypatch,problem):
    _,suite,pid,folder=scene
    def unavailable(*args,**kwargs):
        if problem=='error':raise PermissionError('Destination unavailable')
        return None
    monkeypatch.setattr(suite,'write_caption_sidecar',unavailable)
    state=export(suite,pid,folder,captionSidecar='srt')
    result=state['result']['export'];assert Path(result['absolutePath']).is_file()
    assert result['captionSidecar'] is None and result['captionSidecarWarning'] and 'legenda' in state['message'].lower()


def test_legacy_caption_obeys_none_while_user_title_stays_visible(scene):
    import numpy as np
    _,suite,pid,folder=scene
    p=suite._load_project(pid)
    cue=next(c for c in p['clips'] if c['track']=='caption');cue.update(track='text',generatedBy='caption_import')
    suite._save_project(p)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',timelineStart=.1,duration=.5,text='TITLE'))
    frames=[]
    for burn in (False,True):
        out=export(suite,pid,folder,burnCaptions=burn)['result']['export']
        raw=subprocess.run([resolve_ffmpeg(),'-v','error','-i',out['absolutePath'],'-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=15).stdout
        frames.append(np.frombuffer(raw,dtype='u1').reshape(-1,240,320,3))
    assert np.count_nonzero(frames[0][7]>180)>50
    assert np.max(frames[0][60])<20 and np.count_nonzero(frames[1][60]>180)>100


def test_qml_burn_sidecar_none_options_reach_render_spec(scene,monkeypatch):
    from PySide6.QtCore import QObject,QUrl,QMetaObject,QCoreApplication,Q_ARG
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from PySide6.QtQuick import QQuickWindow
    from desktop.controllers.export_controller import ExportController
    _,suite,pid,_=scene;controller=ExportController(suite);controller.setProjectId(pid);calls=[]
    monkeypatch.setattr(suite,'start_render',lambda _pid,spec:calls.append(spec) or {'jobId':'captured'})
    engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(ROOT/'desktop/qml/ExportDialog.qml')))
    obj=component.createWithInitialProperties({'controller':controller});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(1000,800);obj.setProperty('parent',window.contentItem());window.show();QMetaObject.invokeMethod(obj,'open');QCoreApplication.processEvents()
    burn=obj.findChild(QObject,'exportBurnCaptions');sidecar=obj.findChild(QObject,'exportCaptionSidecar');start=obj.findChild(QObject,'startExportButton')
    assert QMetaObject.invokeMethod(burn,'click') and not controller.burnCaptions
    for index,expected in [(0,None),(1,'srt')]:
        sidecar.setProperty('currentIndex',index);assert QMetaObject.invokeMethod(sidecar,'activated',Q_ARG(int,index))
        assert QMetaObject.invokeMethod(start,'clicked');controller._poller.stop()
        assert calls[-1].burnCaptions is False and calls[-1].captionSidecar==expected
        controller._set_state('idle')
    QMetaObject.invokeMethod(obj,'close');window.close();obj.deleteLater();QCoreApplication.processEvents()


def test_real_nested_caption_speed_matches_burned_frame_and_sidecar(scene):
    import numpy as np
    from editor_suite import SequenceNest,ClipPatch
    _,suite,pid,folder=scene;p=suite.get_project(pid)
    suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[c['clipId'] for c in p['clips']],name='Captions inside'))
    p=suite.get_project(pid);parent=p['clips'][0]
    suite.patch_clip(pid,parent['clipId'],ClipPatch(expectedRevision=p['revision'],speed=2))
    out=export(suite,pid,folder,burnCaptions=True,captionSidecar='srt')['result']['export']
    cues=parse_caption_text('x.srt',Path(out['captionSidecar']['path']).read_text(encoding='utf-8'))['segments']
    assert cues[0]['start']==pytest.approx(.85) and cues[0]['end']==pytest.approx(1.15)
    raw=subprocess.run([resolve_ffmpeg(),'-v','error','-i',out['absolutePath'],'-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=15).stdout
    frames=np.frombuffer(raw,dtype='u1').reshape(-1,240,320,3)
    assert np.max(frames[20])<20 and np.count_nonzero(frames[30]>180)>100
