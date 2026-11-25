"""Own-EXE mesh journey with independent OpenCV triangle references."""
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
    root=Path(args.data_dir).resolve();root.mkdir(parents=True,exist_ok=True);started=time.monotonic();app=QGuiApplication.instance() or QGuiApplication([])
    ff=str(resolve_ffmpeg());probe=str(resolve_ffprobe());suite=create_suite(root/'suite');ctl=TimelineController(suite)
    engine=None;component=None;panel=None;warnings=[];result=dict(ok=False,physicalUiApproved=False,physicalGestureApproved=False,audioAudible=False,microphoneOpened=False)
    def cmd(command,input=None):
        p=subprocess.run(command,input=input,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        if p.returncode:raise AssertionError(p.stderr.decode(errors='replace')[-2000:])
        return p.stdout
    def job(jid):
        stop=time.monotonic()+120
        while suite.get_job(jid)['status'] not in ('completed','failed','canceled','interrupted'):
            if time.monotonic()>stop:raise TimeoutError('Jornada Warp excedeu dois minutos.')
            app.processEvents();time.sleep(.01)
        row=suite.get_job(jid);assert row['status']=='completed',row;return row['result']
    def click(name):assert QMetaObject.invokeMethod(panel.findChild(QObject,name),'clicked',Qt.DirectConnection)
    def export(label):
        job(suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],compatibilityPreset='tvbox480',outputDir=str(root/label)))['jobId'])
        return next((root/label).glob('*.mp4'))
    def images(path):
        return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,480,854,3)
    def reference(image,points):
        h,w=image.shape[:2];out=np.zeros_like(image);out[:]=(0,0,255);interior=np.zeros((h,w),np.uint8);cover=np.zeros((h,w),np.uint8)
        for row in range(2):
            for col in range(2):
                src=np.float32([(col*w/2,row*h/2),((col+1)*w/2,row*h/2),((col+1)*w/2,(row+1)*h/2),(col*w/2,(row+1)*h/2)])
                ids=[row*3+col,row*3+col+1,row*3+col+4,row*3+col+3];dst=np.float32([(points[i]['x']*w,points[i]['y']*h) for i in ids])
                for tri in [(0,1,2),(0,2,3)]:
                    a,b=src[list(tri)],dst[list(tri)];matrix=cv2.getAffineTransform(a,b)
                    warped=cv2.warpAffine(image,matrix,(w,h),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
                    mask=np.zeros((h,w),np.uint8);cv2.fillConvexPoly(mask,np.rint(b).astype('int32'),255)
                    out[mask>0]=warped[mask>0];cover|=mask;interior|=cv2.erode(mask,np.ones((7,7),np.uint8))
        return out,interior>0,cover>0
    files=[]
    try:
        w,h=320,180;yy,xx=np.indices((h,w));grid=np.stack([xx*255//w,yy*255//h,40+180*((xx//20+yy//20)%2)],axis=-1).astype('uint8');grid[::30]=245;grid[:,::40]=245
        png=root/'grid.png';cv2.imwrite(str(png),cv2.cvtColor(grid,cv2.COLOR_RGB2BGR));source=root/'grid.mkv';blue=root/'blue.mkv'
        cmd([ff,'-v','error','-y','-loop','1','-i',str(png),'-t','2','-r','30','-c:v','ffv1',str(source)])
        cmd([ff,'-v','error','-y','-f','lavfi','-i','color=blue:s=320x180:r=30:d=2','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(blue)])
        originals={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [png,source,blue]}
        pid=suite.create_project(ProjectCreate(name='Mesh Warp',width=854,height=480,fps=30))['projectId'];base=suite.add_local_file(pid,blue);top=suite.add_local_file(pid,source)
        p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=base['assetId']));bid=p['clips'][0]['clipId'];suite.patch_clip(pid,bid,ClipPatch(expectedRevision=p['revision'],volume=.25))
        p=suite.add_track(pid,TrackCreate(expectedRevision=suite.get_project(pid)['revision'],kind='video',name='Warp'));tid=next(t['trackId'] for t in p['tracks'] if t['name']=='Warp')
        p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='video',trackId=tid,assetId=top['assetId']));cid=next(c['clipId'] for c in p['clips'] if c['trackId']==tid);ctl.setProjectId(pid);ctl.selectClip(cid)
        engine=QQmlEngine();engine.addImportPath(str(REPO_ROOT/'desktop/qml'));engine.warnings.connect(lambda rows:warnings.extend(x.toString() for x in rows))
        component=QQmlComponent(engine,QUrl.fromLocalFile(str(REPO_ROOT/'desktop/qml/WarpPanel.qml')));assert not component.errors()
        panel=component.createWithInitialProperties(dict(timeline=ctl));assert panel;click('warpBegin');assert ctl.warp.ready
        points=[dict(x=x,y=y) for x,y in [(.08,.08),(.5,.02),(.92,.08),(.03,.5),(.62,.45),(.98,.55),(.08,.92),(.5,.98),(.92,.92)]]
        for index,p in enumerate(points):
            combo=panel.findChild(QObject,'warpPoint');assert combo.setProperty('currentIndex',index)
            assert QMetaObject.invokeMethod(combo,'activated',Qt.DirectConnection,Q_ARG(int,index))
            assert panel.findChild(QObject,'warpPointX').setProperty('text',str(p['x']));assert panel.findChild(QObject,'warpPointY').setProperty('text',str(p['y']));click('warpSetPoint')
            assert ctl.warp.points[index]==p
        # Metadata revision is not a different image target and must not lose draft.
        p=suite.get_project(pid);p['name']='Mesh Warp ready';suite._save_project(p);click('warpApply')
        cfg=next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['warp'];assert cfg==dict(enabled=True,points=points)
        warped=export('warped');files.append(warped)
        prev=job(suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['preview'];retained=root/'preview-retained.mp4';retained.write_bytes((suite._preview_dir(pid)/prev['filename']).read_bytes());files.append(retained)
        fitted=np.frombuffer(cmd([ff,'-v','error','-i',str(source),'-vf','format=rgba,scale=854:480:force_original_aspect_ratio=decrease,pad=854:480:(ow-iw)/2:(oh-ih)/2:black@0,setsar=1','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(480,854,3)
        expected,inside,coverage=reference(fitted,points);actual=images(warped);pre=images(retained);assert len(actual)==len(pre)==60
        mse=float(np.mean((actual[0,inside].astype(float)-expected[inside].astype(float))**2));psnr=float(10*np.log10(255**2/mse));assert psnr>28,psnr
        preview_error=float(np.mean(np.abs(actual[0].astype(float)-pre[0].astype(float))));assert preview_error<5
        outside=~cv2.dilate(coverage.astype('uint8'),np.ones((5,5),np.uint8)).astype(bool);assert np.mean(actual[0,outside,2])>245
        click('warpBegin');ctl.warp.setEnabled(False);click('warpApply');disabled=export('disabled');files.append(disabled)
        assert ctl.undoLast()['ok'] and next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['warp']==cfg
        assert ctl.redoLast()['ok'];click('warpRemove');assert not next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid).get('warp')
        assert ctl.undoLast()['ok'];assert ctl.warp.begin();assert not ctl.warp.setPoint(4,-.4,-.4)
        # One source mesh works in both legacy overlay render branches.
        assert ctl.deleteClip(cid);asset=suite.add_local_file(pid,png);p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='overlay',assetId=asset['assetId'],duration=2));oid=next(c['clipId'] for c in p['clips'] if c['track']=='overlay')
        suite.patch_clip(pid,oid,ClipPatch(expectedRevision=p['revision'],warp=cfg,overlayScale=.6,overlayX=.2,overlayY=.3));static=export('overlay-static');files.append(static)
        suite.patch_clip(pid,oid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],keyframes=dict(opacity=[dict(t=0,v=1),dict(t=2,v=1)])));animated=export('overlay-animated');files.append(animated)
        a,b=images(static),images(animated);overlay_error=float(np.mean(np.abs(a[20].astype(float)-b[20].astype(float))));assert len(a)==len(b)==60 and overlay_error<3
        current=suite.get_project(pid);reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips']==current['clips']
        finally:shutdown_suite(reopened)
        media=[]
        for path in files:
            info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));video=next(s for s in info['streams'] if s['codec_type']=='video');audio=next(s for s in info['streams'] if s['codec_type']=='audio')
            assert video['height']==480 and video['codec_name']=='h264' and int(video['nb_frames'])==60 and audio['codec_name']=='aac'
            pcm=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4');frequency=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))];rms=float(np.sqrt(np.mean(pcm[:90000]**2)))
            assert abs(frequency-660)<1 and .019<rms<.025
            cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
            media.append(dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),ffprobe=info,frequency=float(frequency),rms=rms,fullDecode=True))
        assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==digest for p,digest in originals.items()) and not warnings,warnings
        result.update(ok=True,projectId=pid,meshPoints=points,referencePsnrDb=psnr,previewMeanAbsoluteError=preview_error,overlayStaticAnimatedError=overlay_error,
                      alphaRevealVerified=True,qmlNumericPointsVerified=True,metadataDraftPreserved=True,foldRefusalVerified=True,historyAndReopenVerified=True,
                      overlayStaticAndAnimatedVerified=True,sourceSha256=originals,files=media)
    except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
    finally:
        ctl.motion.cancel();ctl.autoReframe.cancel();ctl.sourceFrames.shutdown()
        if panel:panel.deleteLater();app.processEvents()
        shutdown_suite(suite)
    result['seconds']=time.monotonic()-started;(root/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
