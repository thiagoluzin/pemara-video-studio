"""Final lossless segment reuse must match ordinary full-graph export."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'backend')]
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
from editor_suite import ProjectCreate,ClipCreate,ClipPatch,RenderCreate
from editor_core.smart_export import eligibility


@pytest.fixture
def scene(tmp_path):
    source=tmp_path/'source.mp4';flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=30:d=8',
                    '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=8','-c:v','libx264','-pix_fmt','yuv420p',
                    '-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-c:a','aac',str(source)],check=True,timeout=20,creationflags=flags)
    suite=create_suite(tmp_path/'suite');pid=suite.create_project(ProjectCreate(name='Smart',width=320,height=240,fps=30))['projectId']
    asset=suite.add_local_file(pid,source)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],sourceEnd=8))
    p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='caption',timelineStart=1,duration=1,text='Antes'))
    cue=next(c['clipId'] for c in p['clips'] if c['track']=='caption')
    try:yield suite,pid,cue,tmp_path
    finally:shutdown_suite(suite)


def export(suite,pid,folder,smart=True,**kwargs):
    job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],outputDir=str(folder),smartRendering=smart,**kwargs))
    end=time.monotonic()+80
    while time.monotonic()<end:
        state=suite.get_job(job['jobId'])
        if state['status'] in ('completed','failed','canceled'):break
        time.sleep(.02)
    assert state['status']=='completed',state
    return state['result']['export']


def media(path):
    probe=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-of','json',str(path)],check=True,capture_output=True,timeout=15).stdout)
    rgb=subprocess.run([resolve_ffmpeg(),'-v','error','-i',str(path),'-pix_fmt','rgb24','-f','rawvideo','-'],check=True,capture_output=True,timeout=15).stdout
    pcm=(subprocess.run([resolve_ffmpeg(),'-v','error','-i',str(path),'-vn','-f','f32le','-'],check=True,capture_output=True,timeout=15).stdout
         if any(s['codec_type']=='audio' for s in probe['streams']) else b'')
    return probe,rgb,pcm


def test_cold_warm_and_local_caption_edit_match_full_export(scene):
    suite,pid,cue,folder=scene
    cold=export(suite,pid,folder);assert cold['smartRendering']['used'] and cold['smartRendering']['rendered']==2
    reference=export(suite,pid,folder,smart=False)
    cp,cr,ca=media(cold['absolutePath']);rp,rr,ra=media(reference['absolutePath'])
    assert cr==rr and ca==ra
    for kind in ('video','audio'):
        left=next(s for s in cp['streams'] if s['codec_type']==kind);right=next(s for s in rp['streams'] if s['codec_type']==kind)
        for key in ('codec_name','width','height','r_frame_rate','sample_rate','channels','duration','color_space','color_range','color_transfer','color_primaries'):
            assert left.get(key)==right.get(key),(key,left.get(key),right.get(key))
    warm=export(suite,pid,folder);assert warm['smartRendering']['reused']==2 and warm['smartRendering']['rendered']==0
    assert media(warm['absolutePath'])[1:]==(rr,ra)
    suite.patch_clip(pid,cue,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],text='Depois'))
    edited=export(suite,pid,folder);assert edited['smartRendering']['reused']==1 and edited['smartRendering']['rendered']==1 and edited['smartRendering']['audioReused']
    final_reference=export(suite,pid,folder,smart=False)
    assert media(edited['absolutePath'])[1:]==media(final_reference['absolutePath'])[1:]


@pytest.mark.parametrize('spec,metadata',[
    ({'regionOnly':True},{'fps':30,'duration':8}),
    ({'encoder':'nvenc'},{'fps':30,'duration':8}),
    ({},{'fps':29.97,'duration':8}),
    ({},{'fps':30,'duration':2}),
])
def test_incompatible_requests_use_normal_render(spec,metadata):
    assert eligibility(spec,metadata)


def test_corrupt_segment_is_rebuilt_before_decode(scene):
    suite,pid,_,folder=scene;first=export(suite,pid,folder)
    from editor_core.cache_policy import segment_directory
    directory=segment_directory(suite,pid)
    candidates=[]
    for sidecar in directory.glob('*.json'):
        data=json.loads(sidecar.read_bytes())
        if data.get('kind')=='final-lossless-v2' and data['end']-data['start']==4:candidates.append(sidecar.with_suffix('.nut'))
    assert len(candidates)==2
    path=candidates[0];data=bytearray(path.read_bytes());data[len(data)//2]^=1;path.write_bytes(data)
    repaired=export(suite,pid,folder)
    assert repaired['smartRendering']['reused']==1 and repaired['smartRendering']['rendered']==1
    assert media(repaired['absolutePath'])[1:]==media(first['absolutePath'])[1:]
    path.with_suffix('.json').write_text('[]',encoding='utf-8')
    malformed=export(suite,pid,folder)
    assert malformed['smartRendering']['rendered']==1 and malformed['smartRendering']['reused']==1
    assert media(malformed['absolutePath'])[1:]==media(first['absolutePath'])[1:]


def test_source_hash_invalidates_same_size_and_mtime_change(scene):
    suite,pid,_,folder=scene;export(suite,pid,folder)
    p=suite.get_project(pid);asset=next(a for a in p['assets'] if a['kind']=='video');path=Path(suite._asset_local_path(p,asset['assetId']))
    stat=path.stat();data=path.read_bytes();assert b'Lavf' in data
    path.write_bytes(data.replace(b'Lavf',b'Xavf',1));os.utime(path,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    after=export(suite,pid,folder)
    assert after['smartRendering']['reused']==0 and after['smartRendering']['rendered']==2


def test_cancel_during_hash_does_not_publish_output_or_leave_process(scene,monkeypatch):
    import editor_core.smart_export as module
    suite,pid,_,folder=scene;original=module._checked_digest
    def cancel(suite,job,path):
        suite.cancel_job(job)
        return original(suite,job,path)
    monkeypatch.setattr(module,'_checked_digest',cancel)
    job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],outputDir=str(folder),smartRendering=True))
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        state=suite.get_job(job['jobId'])
        if state['status'] in ('completed','failed','canceled'):break
        time.sleep(.02)
    assert state['status']=='canceled' and not suite.get_project(pid)['exports']
    assert not suite.job_service.processes and not list(folder.glob('Smart-*.mp4'))


def test_disabled_cache_uses_normal_renderer_with_reason(scene):
    from editor_core.cache_policy import set_budget
    suite,pid,_,folder=scene;set_budget(suite,0)
    out=export(suite,pid,folder);assert not out['smartRendering']['used'] and 'Cache desativado' in out['smartRendering']['reason']
    assert Path(out['absolutePath']).is_file()


@pytest.mark.parametrize('audio',['none','short'])
def test_no_audio_and_short_audio_match_full_track_duration(scene,audio):
    suite,old_pid,_,folder=scene
    source=Path(suite._asset_local_path(suite.get_project(old_pid),suite.get_project(old_pid)['assets'][0]['assetId']))
    target=folder/(audio+'.mp4')
    command=[resolve_ffmpeg(),'-v','error','-i',str(source),'-map','0:v:0','-c:v','copy']
    command += ['-an'] if audio=='none' else ['-map','0:a:0','-af','atrim=end=2.003','-c:a','aac']
    subprocess.run(command+[str(target)],check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    p=suite.create_project(ProjectCreate(name='Tail',width=320,height=240,fps=30));pid=p['projectId'];asset=suite.add_local_file(pid,target)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],sourceEnd=8))
    smart=export(suite,pid,folder);full=export(suite,pid,folder,smart=False)
    sm,srgb,spcm=media(smart['absolutePath']);fm,frgb,fpcm=media(full['absolutePath'])
    assert srgb==frgb and spcm==fpcm
    for left,right in zip(sm['streams'],fm['streams'],strict=True):
        assert left.get('duration')==right.get('duration') and left['codec_type']==right['codec_type']


def test_qml_smart_option_reaches_same_render_spec(scene,monkeypatch):
    from PySide6.QtCore import QObject,QUrl,QMetaObject,QCoreApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtGui import QGuiApplication
    from desktop.controllers.export_controller import ExportController
    _app=QGuiApplication.instance() or QGuiApplication([])
    suite,pid,_,_=scene;controller=ExportController(suite);controller.setProjectId(pid);calls=[]
    monkeypatch.setattr(suite,'start_render',lambda _pid,spec:calls.append(spec) or {'jobId':'captured'})
    engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(ROOT/'desktop/qml/ExportDialog.qml')))
    obj=component.createWithInitialProperties({'controller':controller});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(1000,800);obj.setProperty('parent',window.contentItem());window.show();QMetaObject.invokeMethod(obj,'open');QCoreApplication.processEvents()
    toggle=obj.findChild(QObject,'exportSmartRendering');assert toggle and QMetaObject.invokeMethod(toggle,'click')
    start=obj.findChild(QObject,'startExportButton');QMetaObject.invokeMethod(start,'clicked');controller._poller.stop()
    assert calls and calls[0].smartRendering and not calls[0].regionOnly
    QMetaObject.invokeMethod(obj,'close');window.close();obj.deleteLater();QCoreApplication.processEvents()
