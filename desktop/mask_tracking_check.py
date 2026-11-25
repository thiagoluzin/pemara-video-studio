"""Own packaged QML mask workflow, measured target and independent references."""
from __future__ import annotations
import hashlib,json,os,subprocess,time,traceback
from pathlib import Path


def run(args):
    os.environ.update(QT_QPA_PLATFORM='offscreen',QT_QUICK_CONTROLS_STYLE='Fusion')
    import cv2
    import numpy as np
    from PySide6.QtCore import QUrl,QObject,QMetaObject,Qt,Q_ARG
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe
    from app.paths import REPO_ROOT
    from editor_suite import ProjectCreate,ClipCreate,ClipPatch,TrackCreate,RenderCreate,PreviewCreate
    from desktop.controllers.timeline_controller import TimelineController
    root=Path(args.data_dir).resolve()
    if root.exists() and any(root.iterdir()):raise ValueError('Use um perfil privado novo.')
    root.mkdir(parents=True);started=time.monotonic();app=QGuiApplication.instance() or QGuiApplication([])
    ff,probe=str(resolve_ffmpeg()),str(resolve_ffprobe());suite=create_suite(root/'suite');ctl=TimelineController(suite)
    engine=None;component=None;panel=None;warnings=[];files=[]
    result=dict(ok=False,physicalUiApproved=False,physicalGestureApproved=False,microphoneOpened=False,audioAudible=False)
    def cmd(argv,input=None):
        p=subprocess.run(argv,input=input,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        if p.returncode:raise AssertionError(p.stderr.decode(errors='replace')[-2000:])
        return p.stdout
    def until(check,seconds=120):
        end=min(started+300,time.monotonic()+seconds)
        while time.monotonic()<end:
            if check():return
            app.processEvents();time.sleep(.005)
        assert check(),'Prazo da jornada de máscara excedido.'
    def job(jid):
        until(lambda:suite.get_job(jid)['status'] in ('completed','failed','canceled','interrupted'))
        row=suite.get_job(jid);assert row['status']=='completed',row;return row['result']
    def click(name):assert QMetaObject.invokeMethod(panel.findChild(QObject,name),'clicked',Qt.DirectConnection)
    def clip():return next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)
    def export(name):
        job(suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],compatibilityPreset='tvbox480',outputDir=str(root/name)))['jobId'])
        path=next((root/name).glob('*.mp4'));files.append((name,path));return path
    def read(path):
        info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video')
        images=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,int(v['height']),int(v['width']),3)
        return info,v,images
    try:
        rng=np.random.default_rng(817);texture=rng.integers(35,235,(64,80,3),dtype=np.uint8);texture=cv2.GaussianBlur(texture,(3,3),.5);frames=[]
        for n in range(60):
            image=np.full((180,320,3),(160,30,15),dtype=np.uint8);image[48:112,64+n:144+n]=texture;frames.append(image)
        source=root/'moving-target.mkv';below=root/'yellow.mkv'
        cmd([ff,'-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(source)],np.stack(frames).tobytes())
        cmd([ff,'-v','error','-f','lavfi','-i','color=yellow:s=320x180:r=30:d=2','-c:v','ffv1',str(below)])
        originals={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,below)}
        pid=suite.create_project(ProjectCreate(name='Máscara no alvo',width=854,height=480,fps=30))['projectId'];base=suite.add_local_file(pid,below);asset=suite.add_local_file(pid,source)
        p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=base['assetId'],sourceStart=.3,sourceEnd=1.7))
        p=suite.add_track(pid,TrackCreate(expectedRevision=p['revision'],kind='video',name='Alvo rastreado'));tid=next(t['trackId'] for t in p['tracks'] if t['name']=='Alvo rastreado')
        p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='video',trackId=tid,assetId=asset['assetId'],sourceStart=.3,sourceEnd=1.7))
        cid=next(c['clipId'] for c in p['clips'] if c['trackId']==tid);suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],volume=.25))
        ctl.setProjectId(pid);ctl.selectClip(cid);tracking=ctl.maskTracking
        engine=QQmlEngine();engine.addImportPath(str(REPO_ROOT/'desktop/qml'));engine.warnings.connect(lambda rows:warnings.extend(x.toString() for x in rows))
        component=QQmlComponent(engine,QUrl.fromLocalFile(str(REPO_ROOT/'desktop/qml/MaskTrackingPanel.qml')));assert not component.errors(),component.errors()
        panel=component.createWithInitialProperties(dict(timeline=ctl,expanded=True));assert panel
        export('before')
        for name,value in [('X','22'),('Y','24'),('W','28'),('H','42')]:assert panel.findChild(QObject,'maskTrackRoi'+name).setProperty('text',value)
        before=suite._project_path(pid).read_bytes();history=ctl.historyIndex;click('maskTrackAnalyze');until(lambda:not tracking.busy)
        assert tracking.ready,tracking.message
        trajectory=__import__('copy').deepcopy(tracking._data['trajectory'])
        error=max(abs(p['x']-n) for n,p in enumerate(trajectory['points']))
        assert trajectory['decodeClock']=='trim-reset-v2' and len(trajectory['points'])==42 and error<.8
        assert suite._project_path(pid).read_bytes()==before and ctl.historyIndex==history
        shape=panel.findChild(QObject,'maskTrackShape');shape.setProperty('currentIndex',1);assert QMetaObject.invokeMethod(shape,'activated',Qt.DirectConnection,Q_ARG(int,1))
        click('maskTrackApply');assert ctl.historyIndex==history+1;first=__import__('copy').deepcopy(clip()['maskTracking']);assert first['mask']['shape']=='ellipse'
        export('tracked')
        prev=job(suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=2))['jobId'])['preview'];retained=root/'preview-retained.mp4';retained.write_bytes((suite._preview_dir(pid)/prev['filename']).read_bytes());files.append(('preview',retained))
        click('maskTrackLoad');assert tracking.ready
        for name,value in [('Time','.8'),('X','5'),('Y','0')]:panel.findChild(QObject,'maskTrackFix'+name).setProperty('text',value)
        click('maskTrackCorrect');h0=ctl.historyIndex;click('maskTrackApply');assert ctl.historyIndex==h0+1
        corrected=__import__('copy').deepcopy(clip()['maskTracking']);assert len(corrected['corrections'])==3
        export('corrected');assert ctl.undoLast()['ok'] and clip()['maskTracking']==first;export('undo')
        assert ctl.redoLast()['ok'] and clip()['maskTracking']==corrected;export('redo')
        click('maskTrackLoad');assert tracking.setEnabled(False);click('maskTrackApply');export('disabled');assert ctl.undoLast()['ok'] and clip()['maskTracking']==corrected
        # File metadata guard refuses an old draft without changing the project.
        click('maskTrackLoad');before=suite._project_path(pid).read_bytes();actual_source=suite._asset_local_path(suite.get_project(pid),asset['assetId']);stat=actual_source.stat();os.utime(actual_source,ns=(stat.st_atime_ns,stat.st_mtime_ns+1_000_000_000))
        assert not tracking.apply() and suite._project_path(pid).read_bytes()==before
        os.utime(actual_source,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        current=suite.get_project(pid);reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips']==current['clips']
        finally:shutdown_suite(reopened)
        # Analytic reference uses the authored motion (one pixel/frame), not
        # product tracking samples, masks, filter graphs or export commands.
        media=[];reference_errors=[];center_errors=[]
        for name,path in files:
            info,v,images=read(path);height,width=int(v['height']),int(v['width']);assert len(images)==42 and v['codec_name']=='h264'
            assert height==(240 if name=='preview' else 480)
            if name not in ('before','disabled'):
                for n in (0,15,41):
                    fix=float(np.interp(.3+n/30,[.3,.8,50/30],[0,.05,0])) if name in ('corrected','redo') else 0.
                    cx=(.36+n/320+fix)*width;cy=.45*height
                    yy,xx=np.indices((height,width));inside=((xx-cx)/(.14*width))**2+((yy-cy)/(.21*height))**2<=1
                    # codec edges are not included in centroid measurement.
                    visible=~((images[n,:,:,0]>200)&(images[n,:,:,1]>200)&(images[n,:,:,2]<40))
                    visible[:3,:]=False;visible[-3:,:]=False;visible[:,:3]=False;visible[:,-3:]=False
                    ys,xs=np.where(visible);assert len(xs)>100
                    delta=float(np.linalg.norm([xs.mean()-cx,ys.mean()-cy]));center_errors.append(delta);assert delta<2.5,(name,n,delta)
                    ref=np.full((height,width,3),(255,255,0),dtype=np.uint8)
                    fitted=cv2.resize(cv2.cvtColor(frames[n+9],cv2.COLOR_BGR2RGB),(width,height),interpolation=cv2.INTER_LANCZOS4);ref[inside]=fitted[inside]
                    mse=float(np.mean((ref[3:-3,3:-3].astype(float)-images[n,3:-3,3:-3].astype(float))**2));psnr=10*np.log10(255**2/max(1e-8,mse));reference_errors.append(float(psnr));assert psnr>27,(name,n,psnr)
            else:assert images[15,4,4,2]>100 and images[15,4,4,0]<50
            pcm=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4');segment=pcm[4800:60000]
            frequency=float(np.fft.rfftfreq(len(segment),1/48000)[np.argmax(np.abs(np.fft.rfft(segment)))]);rms=float(np.sqrt(np.mean(segment**2)))
            assert abs(frequency-660)<1 and .019<rms<.025
            cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
            media.append(dict(name=name,path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),ffprobe=info,fullDecode=True,frequency=frequency,rms=rms))
        assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==v for p,v in originals.items()) and not warnings,warnings
        result.update(ok=True,projectId=pid,clipId=cid,analysisPointCount=42,analysisMaximumErrorPx=error,sourceBegin=.3,sourceClock=trajectory['decodeClock'],
            referenceBorderExcludedPx=3,maximumMaskCentroidErrorPx=max(center_errors),minimumReferencePsnrDb=min(reference_errors),qmlAnalyzeShapeCorrectionApplyVerified=True,
            oneCommitUndoRedoVerified=True,disabledAndSourceRefusalVerified=True,reopenVerified=True,originals=originals,files=media,qmlWarnings=warnings)
    except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
    finally:
        ctl.maskTracking.cancel();ctl.motion.cancel();ctl.autoReframe.cancel();ctl.sourceFrames.shutdown()
        if panel:panel.deleteLater();app.processEvents()
        shutdown_suite(suite)
    result['seconds']=time.monotonic()-started;(root/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
