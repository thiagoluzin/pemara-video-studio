"""One silent packaged motion journey, not a physical Windows approval."""
from __future__ import annotations
import hashlib
import json
import os
import subprocess
import time
import traceback
from pathlib import Path


def run(args):
    os.environ.update(QT_QPA_PLATFORM='offscreen',QT_QUICK_CONTROLS_STYLE='Fusion')
    import cv2
    import numpy as np
    from PySide6.QtCore import QUrl,QObject,QMetaObject,Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
    from app.paths import REPO_ROOT
    from editor_suite import ProjectCreate,ClipCreate,ClipPatch,RenderCreate,PreviewCreate
    from desktop.controllers.timeline_controller import TimelineController
    root=Path(args.data_dir).resolve();root.mkdir(parents=True,exist_ok=True)
    ff=str(resolve_ffmpeg());probe=str(resolve_ffprobe());app=QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(root/'suite');ctl=TimelineController(suite);started=time.monotonic();report=dict(ok=False,physicalUiApproved=False,audioAudible=False,microphoneOpened=False)
    component=None;panel=None;engine=None;warnings=[]
    def cmd(command,input=None):
        p=subprocess.run(command,input=input,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        if p.returncode:raise AssertionError(p.stderr.decode(errors='replace')[-2000:])
        return p.stdout
    def wait(predicate):
        stop=time.monotonic()+120
        while not predicate():
            if time.monotonic()>stop:raise TimeoutError('Jornada de movimento excedeu dois minutos.')
            app.processEvents();time.sleep(.01)
    def job(jid):
        wait(lambda:suite.get_job(jid)['status'] in ('completed','failed','canceled','interrupted'))
        row=suite.get_job(jid);assert row['status']=='completed',row
        return row['result']
    def images(path):
        return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-an','-vf','scale=320:180','-pix_fmt','bgr24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,180,320,3)
    def jitter(frames):
        ref=cv2.cvtColor(frames[0],cv2.COLOR_BGR2GRAY);mask=np.zeros_like(ref);mask[25:155,40:280]=255
        pts=cv2.goodFeaturesToTrack(ref,200,.01,5,mask=mask);shifts=[]
        for image in frames:
            nxt,status,_=cv2.calcOpticalFlowPyrLK(ref,cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),pts,None)
            valid=status.ravel()>0;matrix,_=cv2.estimateAffinePartial2D(pts[valid],nxt[valid]);assert matrix is not None
            shifts.append(float(np.linalg.norm(matrix@np.array([160,90,1.])-[160,90])))
        return float(np.sqrt(np.mean(np.square(shifts))))
    def exported(label):
        job(suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],compatibilityPreset='tvbox480',encoder='cpu',outputDir=str(root/label)))['jobId'])
        return next((root/label).glob('*.mp4'))
    files=[]
    try:
        rng=np.random.default_rng(761);base=cv2.GaussianBlur(rng.integers(25,230,(180,320,3),dtype=np.uint8),(3,3),.7)
        cv2.putText(base,'PVS',(120,95),cv2.FONT_HERSHEY_SIMPLEX,.8,(10,220,250),2)
        frames=[];expected=[]
        for n in range(60):
            m=cv2.getRotationMatrix2D((160,90),1.2*np.sin(n*.55),1+.009*np.sin(n*.4))
            m[:,2]+=[5*np.sin(n*1.4),3*np.sin(n*1.1)];expected.append(m)
            frames.append(cv2.warpAffine(base,m,(320,180),borderMode=cv2.BORDER_REFLECT))
        source=root/'shaky.mkv';cmd([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(source)],np.stack(frames).tobytes())
        source_sha=hashlib.sha256(source.read_bytes()).hexdigest()
        pid=suite.create_project(ProjectCreate(name='Jornada Movimento',width=854,height=480,fps=30))['projectId']
        asset=suite.add_local_file(pid,source);p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
        cid=p['clips'][0]['clipId'];suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],volume=.25))
        ctl.setProjectId(pid);ctl.selectClip(cid);engine=QQmlEngine();engine.addImportPath(str(REPO_ROOT/'desktop/qml'))
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        component=QQmlComponent(engine,QUrl.fromLocalFile(str(REPO_ROOT/'desktop/qml/MotionPanel.qml')))
        assert not component.errors(),[r.toString() for r in component.errors()]
        panel=component.createWithInitialProperties(dict(timeline=ctl));assert panel
        button=panel.findChild(QObject,'motionAnalyze');assert button and QMetaObject.invokeMethod(button,'clicked',Qt.DirectConnection)
        wait(lambda:not ctl.motion.busy);assert ctl.motion.ready,ctl.motion.message
        data=ctl.motion._data
        assert len(data['points'])==60
        error=max(abs(p['x']-m[0,2]) for p,m in zip(data['points'],expected,strict=True));assert error<1
        assert job(suite.start_motion_analysis(pid,cid,[.1,.1,.8,.8])['jobId'])['reused']
        assert ctl.motion.configure('fixed',.5,True,1.5);summary=ctl.motion.summary;assert not summary['borderRisk']
        assert ctl.motion.apply();applied=suite.get_project(pid)['clips'][0]
        fixed=exported('fixed')
        preview=job(suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['preview']
        retained=root/'preview-retained.mp4';retained.write_bytes((suite._preview_dir(pid)/preview['filename']).read_bytes())
        assert ctl.undoLast()['ok'] and not suite.get_project(pid)['clips'][0].get('motionStabilization')
        assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'][0]['motionStabilization']==applied['motionStabilization']
        assert ctl.motion.loadApplied() and ctl.motion.configure('smooth',.2,True,1.5)
        smooth_summary=ctl.motion.summary;assert ctl.motion.apply();smooth=exported('smooth')
        shaky_jitter=jitter(frames);fixed_jitter=jitter(images(fixed));preview_jitter=jitter(images(retained));smooth_jitter=jitter(images(smooth))
        assert shaky_jitter>2 and fixed_jitter<.65 and preview_jitter<.65 and smooth_jitter<shaky_jitter*.5,(shaky_jitter,fixed_jitter,preview_jitter,smooth_jitter)
        reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips'][0]['motionStabilization']==suite.get_project(pid)['clips'][0]['motionStabilization']
        finally:shutdown_suite(reopened)
        for path in [fixed,retained,smooth]:
            info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));video=next(s for s in info['streams'] if s['codec_type']=='video');audio=next(s for s in info['streams'] if s['codec_type']=='audio')
            assert video['codec_name']=='h264' and video['height']==480 and int(video['nb_frames'])==60 and audio['codec_name']=='aac'
            pcm=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
            frequency=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))];rms=float(np.sqrt(np.mean(pcm[:90000]**2)))
            assert abs(frequency-660)<1 and .019<rms<.025,(frequency,rms)
            cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
            files.append(dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),ffprobe=info,audioFrequency=float(frequency),audioRms=rms,fullDecode=True))
        assert hashlib.sha256(source.read_bytes()).hexdigest()==source_sha
        assert not warnings,warnings
        report.update(ok=True,projectId=pid,trackingMaxErrorPx=error,rawJitterPx=shaky_jitter,fixedJitterPx=fixed_jitter,previewJitterPx=preview_jitter,smoothJitterPx=smooth_jitter,fixedSummary=summary,smoothSummary=smooth_summary,qmlControlsVerified=True,cacheReused=True,historyAndReopenVerified=True,sourceSha256=source_sha,files=files)
    except Exception as exc:report.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
    finally:
        ctl.motion.cancel();ctl.autoReframe.cancel();ctl.sourceFrames.shutdown()
        if panel:panel.deleteLater();app.processEvents()
        shutdown_suite(suite)
    report['seconds']=time.monotonic()-started;(root/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report));return 0 if report['ok'] else 1
