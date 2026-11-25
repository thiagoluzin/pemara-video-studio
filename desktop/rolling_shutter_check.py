"""Packaged scanline calibration against a known linear-readout pattern."""
from __future__ import annotations
import hashlib,json,os,subprocess,time,traceback
from pathlib import Path


def run(args):
    os.environ.update(QT_QPA_PLATFORM='offscreen',QT_QUICK_CONTROLS_STYLE='Fusion')
    import cv2
    import numpy as np
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtCore import QUrl,QObject,QMetaObject,Qt
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
    from app.paths import REPO_ROOT
    from editor_suite import ProjectCreate,ClipCreate,ClipPatch,RenderCreate,PreviewCreate
    from desktop.controllers.timeline_controller import TimelineController
    root=Path(args.data_dir).resolve();root.mkdir(parents=True,exist_ok=True);started=time.monotonic()
    ff=str(resolve_ffmpeg());probe=str(resolve_ffprobe());app=QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(root/'suite');ctl=TimelineController(suite);engine=None;component=None;panel=None;warnings=[]
    result=dict(ok=False,physicalUiApproved=False,audioAudible=False,microphoneOpened=False)
    def cmd(command,input=None):
        p=subprocess.run(command,input=input,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        if p.returncode:raise AssertionError(p.stderr.decode(errors='replace')[-2000:])
        return p.stdout
    def wait(predicate):
        stop=time.monotonic()+120
        while not predicate():
            if time.monotonic()>stop:raise TimeoutError('Jornada de rolling shutter excedeu dois minutos.')
            app.processEvents();time.sleep(.01)
    def job(jid):
        wait(lambda:suite.get_job(jid)['status'] in ('completed','failed','canceled','interrupted'))
        row=suite.get_job(jid);assert row['status']=='completed',row;return row['result']
    def images(path):
        return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-an','-vf','scale=320:180','-pix_fmt','bgr24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,180,320,3)
    def measure(images):
        values=[];centers=[]
        for n,image in enumerate(images):
            gray=image.mean(axis=2);ys=np.arange(25,155);xs=np.arange(85+n*3,min(320,120+n*3))
            weights=np.maximum(gray[np.ix_(ys,xs)]-160,0);assert np.min(weights.sum(axis=1))>100
            positions=(weights*xs[None]).sum(axis=1)/weights.sum(axis=1)
            values.append(float(np.polyfit(ys,positions,1)[0]*180));centers.append(float(positions.mean()))
        return dict(meanLeanPx=float(np.mean(np.abs(values))),panCenters=centers)
    files=[];measurements={}
    try:
        w,h=320,180;rng=np.random.default_rng(73);base=cv2.GaussianBlur(rng.integers(10,120,(h,w,3),dtype=np.uint8),(3,3),.6);base[:,100:104]=245
        yy,xx=np.indices((h,w),dtype=np.float32)
        frames=[cv2.remap(base,xx-3*n-.9*3*(yy/h-.5),yy,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT) for n in range(30)]
        source=root/'rolling.mkv';cmd([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-f','lavfi','-i','sine=frequency=770:sample_rate=48000:duration=1','-c:v','ffv1','-c:a','pcm_s16le',str(source)],np.stack(frames).tobytes())
        original=hashlib.sha256(source.read_bytes()).hexdigest()
        pid=suite.create_project(ProjectCreate(name='Rolling Shutter',width=854,height=480,fps=30))['projectId']
        asset=suite.add_local_file(pid,source);p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
        cid=p['clips'][0]['clipId'];suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],volume=.25));ctl.setProjectId(pid);ctl.selectClip(cid)
        engine=QQmlEngine();engine.addImportPath(str(REPO_ROOT/'desktop/qml'));engine.warnings.connect(lambda rows:warnings.extend(x.toString() for x in rows))
        component=QQmlComponent(engine,QUrl.fromLocalFile(str(REPO_ROOT/'desktop/qml/MotionPanel.qml')));assert not component.errors()
        panel=component.createWithInitialProperties(dict(timeline=ctl));assert panel
        assert QMetaObject.invokeMethod(panel.findChild(QObject,'motionAnalyze'),'clicked',Qt.DirectConnection)
        wait(lambda:not ctl.motion.busy);assert ctl.motion.ready,ctl.motion.message
        assert job(suite.start_motion_analysis(pid,cid,[.1,.1,.8,.8])['jobId'])['reused']
        # Exercise the actual QML calibration fields and Apply handler.
        assert panel.findChild(QObject,'motionMode').setProperty('currentIndex',2)
        assert panel.findChild(QObject,'rollingEnabled').setProperty('checked',True)
        assert panel.findChild(QObject,'rollingDirection').setProperty('currentIndex',0)
        assert panel.findChild(QObject,'rollingReadout').setProperty('text','0')
        # Preserve framing to compare the same source lines and camera motion.
        auto_scale=next(item for item in panel.findChildren(QObject) if item.property('text')=='Auto Scale')
        assert auto_scale.setProperty('checked',False)
        for label,ms in [('zero',0),('half',15),('full',30)]:
            if label!='zero':assert QMetaObject.invokeMethod(panel.findChild(QObject,'motionEdit'),'clicked',Qt.DirectConnection)
            assert panel.findChild(QObject,'rollingReadout').setProperty('text',str(ms))
            assert QMetaObject.invokeMethod(panel.findChild(QObject,'motionApply'),'clicked',Qt.DirectConnection)
            current=suite.get_project(pid)['clips'][0]['motionStabilization']
            assert current['mode']=='rolling' and not current['autoScale'] and current['rollingShutter']['readoutMs']==ms
            job(suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],compatibilityPreset='tvbox480',encoder='cpu',outputDir=str(root/label)))['jobId'])
            path=next((root/label).glob('*.mp4'));frames=images(path);assert len(frames)==30
            measurements[label]=measure(frames);files.append(path)
        before=measurements['zero']['meanLeanPx'];half=measurements['half']['meanLeanPx'];full=measurements['full']['meanLeanPx']
        assert 2<before<3.5 and full<.35 and full+.5<half<before-.5,(before,half,full)
        pan=measurements['full']['panCenters'];assert 85<pan[-1]-pan[0]<89
        full_state=suite.get_project(pid)['clips'][0]['motionStabilization']
        assert ctl.undoLast()['ok'] and suite.get_project(pid)['clips'][0]['motionStabilization']['rollingShutter']['readoutMs']==15
        assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'][0]['motionStabilization']==full_state
        preview=job(suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['preview']
        retained=root/'preview-retained.mp4';retained.write_bytes((suite._preview_dir(pid)/preview['filename']).read_bytes());files.append(retained)
        measurements['preview']=measure(images(retained));assert measurements['preview']['meanLeanPx']<.35
        assert QMetaObject.invokeMethod(panel.findChild(QObject,'motionEdit'),'clicked',Qt.DirectConnection)
        assert panel.findChild(QObject,'rollingReadout').property('text')=='30'
        assert panel.findChild(QObject,'rollingEnabled').property('checked') and panel.findChild(QObject,'motionMode').property('currentIndex')==2
        reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips'][0]['motionStabilization']==full_state
        finally:shutdown_suite(reopened)
        media=[]
        for path in files:
            info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));video=next(s for s in info['streams'] if s['codec_type']=='video');audio=next(s for s in info['streams'] if s['codec_type']=='audio')
            assert video['height']==480 and video['codec_name']=='h264' and int(video['nb_frames'])==30 and audio['codec_name']=='aac'
            pcm=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
            frequency=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))];rms=float(np.sqrt(np.mean(pcm[:45000]**2)))
            assert abs(frequency-770)<2 and .019<rms<.025
            cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
            media.append(dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),ffprobe=info,frequency=float(frequency),rms=rms,fullDecode=True))
        assert hashlib.sha256(source.read_bytes()).hexdigest()==original and not warnings,warnings
        result.update(ok=True,projectId=pid,measurements=measurements,cameraPanPreserved=True,cacheReused=True,historyAndReopenVerified=True,qmlCalibrationVerified=True,knownReadoutMs=30,files=media,sourceSha256=original)
    except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
    finally:
        ctl.motion.cancel();ctl.autoReframe.cancel();ctl.sourceFrames.shutdown()
        if panel:panel.deleteLater();app.processEvents()
        shutdown_suite(suite)
    result['seconds']=time.monotonic()-started;(root/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
