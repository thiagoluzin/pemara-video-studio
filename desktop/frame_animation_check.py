"""Silent frame-time curves/copy/retime/split journey with analytic RGB references."""
from __future__ import annotations
import hashlib,json,os,shutil,subprocess,time,traceback
from pathlib import Path


def run(data_dir,reopening=False):
    try:return _run(data_dir,reopening)
    except Exception as exc:
        traceback.print_exc();print(json.dumps(dict(ok=False,error=str(exc))));return 1


def _run(data_dir,reopening):
    os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    root=Path(data_dir).resolve()
    if not reopening:
        assert not root.exists() or not any(root.iterdir());root.mkdir(parents=True,exist_ok=True)
        (root/'config.json').write_text(json.dumps(dict(initialized=True,ai=dict(mode='none'))),encoding='utf-8')
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    from app.bootstrap import ensure_backend_on_path,resolve_ffmpeg,resolve_ffprobe
    ensure_backend_on_path()
    from PySide6.QtCore import QCoreApplication,QObject,QMetaObject,Q_ARG,qVersion
    from PySide6.QtMultimedia import QAudioOutput,QVideoFrame
    from PySide6.QtQml import QQmlExpression,QQmlEngine
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate,ClipCreate,RenderCreate,TrackCreate,ClipPatch
    import numpy as np
    original=QAudioOutput.setVolume;QAudioOutput.setVolume=lambda output,_value:original(output,0)
    ff,probe=resolve_ffmpeg(),resolve_ffprobe();started=time.monotonic()
    result=dict(ok=False,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False,qtVersion=qVersion())
    def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext();timeline=ctx.contextProperty('timelineController');player=ctx.contextProperty('playerController');projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        warnings=[];engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
        def until(predicate):
            end=min(started+300,time.monotonic()+45)
            while time.monotonic()<end:
                if predicate():return
                QCoreApplication.processEvents();time.sleep(.004)
            assert predicate(),'Condition timed out'
        def evaluate(obj,code):
            expression=QQmlExpression(QQmlEngine.contextForObject(obj),obj,code);value=expression.evaluate()
            assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def find(name):
            direct=window.findChild(QObject,name)
            if direct is not None:return direct
            def walk(node):
                if node.objectName()==name:return node
                for child in getattr(node,'childItems',lambda:[])():
                    found=walk(child)
                    if found is not None:return found
                return None
            return walk(window.contentItem())
        def item(name):until(lambda:find(name) is not None);return find(name)
        def progress(stage):(root/'progress.json').write_text(json.dumps(dict(stage=stage,seconds=time.monotonic()-started)),encoding='utf-8')
        def raw_frame_rgb(frame):
            fmt=frame.surfaceFormat();assert str(fmt.colorSpace()).endswith('ColorSpace_BT709') and str(fmt.colorRange()).endswith('ColorRange_Video')
            copy=QVideoFrame(frame);assert copy.map(QVideoFrame.MapMode.ReadOnly),'Cannot read decoder planes'
            try:
                w,h=copy.width(),copy.height()
                def plane(index,rows,columns):
                    stride=copy.bytesPerLine(index)
                    return np.frombuffer(copy.bits(index),np.uint8,count=rows*stride).reshape(rows,stride)[:,:columns].astype(float)
                y=plane(0,h,w)
                if str(fmt.pixelFormat()).endswith('Format_NV12'):
                    uv=plane(1,h//2,w).reshape(h//2,w//2,2);u,v=uv[:,:,0],uv[:,:,1]
                elif str(fmt.pixelFormat()).endswith('Format_YUV420P'):
                    u,v=plane(1,h//2,w//2),plane(2,h//2,w//2)
                else:raise AssertionError('Unverified decoded sample format: '+str(fmt.pixelFormat()))
                u=np.repeat(np.repeat(u,2,0),2,1);v=np.repeat(np.repeat(v,2,0),2,1)
                yy=(y-16)*(255/219);cb=(u-128)*(255/224);cr=(v-128)*(255/224)
                rgb=np.stack([yy+1.5748*cr,yy-.187324*cb-.468124*cr,yy+1.8556*cb],axis=2)
                return np.clip(np.rint(rgb),0,255)
            finally:copy.unmap()
        try:
            from desktop.controllers import decoder_acceleration
            for output_player in decoder_acceleration._PLAYERS.values():
                audio=output_player.audioOutput()
                if audio is not None:audio.setVolume(0);audio.setMuted(True)
            evaluate(window,'setupWizard.close();abaMonitor=0;abaFerramentas=4')
            if reopening:
                expected=json.loads((root/'result.json').read_bytes());assert expected['ok']
                assert projects.openProject(expected['projectId']);timeline.refresh()
                actual=suite.get_project(expected['projectId'])
                assert actual['clips']==expected['expectedClips'] and actual['tracks']==expected['expectedTracks']
                result.update(ok=True,persistenceVerified=True)
            else:
                progress('sources');base=root/'Azul áudio á.mkv';foreground=root/'Vermelho á.mkv';sprite=root/'Overlay 2x1 á.mkv'
                cmd([ff,'-v','error','-f','lavfi','-i','color=blue:s=854x480:r=60:d=2','-f','lavfi','-i',"aevalsrc=exprs='0.2*sin(2*PI*440*t)|0.2*sin(2*PI*440*t)':s=48000:d=2",'-c:v','ffv1','-c:a','pcm_f32le',str(base)])
                cmd([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=60:d=2','-c:v','ffv1',str(foreground)])
                cmd([ff,'-v','error','-f','lavfi','-i','color=0x00ff00:s=320x160:r=60:d=2','-f','lavfi','-i','color=red:s=320x160:r=60:d=2','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','ffv1',str(sprite)])
                sources={str(p):sha(p) for p in (base,foreground,sprite)}
                pid=suite.create_project(ProjectCreate(name='Animação por quadro',width=854,height=480,fps=60))['projectId']
                aids=[suite.add_local_file(pid,p)['assetId'] for p in (base,foreground,sprite)]
                p=suite.add_track(pid,TrackCreate(expectedRevision=suite.get_project(pid)['revision'],kind='video',name='Objeto'));tid=p['tracks'][-1]['trackId']
                # Find the concrete new video track; decorated order can include audio lanes.
                tid=next(t['trackId'] for t in p['tracks'] if t['name']=='Objeto' and t['kind']=='video')
                for aid,lane in ((aids[0],'video'),(aids[1],tid)):
                    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',trackId=lane,assetId=aid,sourceStart=0,sourceEnd=2))
                assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active);timeline.refresh()
                cid=next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['trackId']==tid);timeline.selectClip(cid);timeline.setSnapEnabled(False)
                preview=player.preview;preview._debounce.setInterval(1000);preview.setPlaybackDivisor(2);preview.setPausedDivisor(2)
                assert QMetaObject.invokeMethod(item('curvaProp_opacity'),'clicked')
                assert timeline.keyframeProp=='opacity' and timeline.keyframeGraph['animavel']
                for t,v in ((0,.1),(2,.9)):assert timeline.addKeyframe(t,v)
                box=item('curvaTipo_0');model=box.property('model');model=model.toVariant() if hasattr(model,'toVariant') else list(model)
                index=model.index('ease-out');box.setProperty('currentIndex',index);assert QMetaObject.invokeMethod(box,'activated',Q_ARG(int,index))
                assert timeline.beginKeyframeGesture(2)
                for value in (.8,.7):
                    # Each synthetic move must get its own UI event turn,
                    # as real pointer input does; let ListView rebind delegates.
                    QCoreApplication.processEvents()
                    slider=item('curvaValor_1');assert slider.setProperty('value',value)
                    assert float(slider.property('value'))==value
                    assert QMetaObject.invokeMethod(slider,'moved')
                    until(lambda expected=value:next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['keyframes']['opacity'][1]['v']==expected)
                    QCoreApplication.processEvents()
                timeline.endKeyframeGesture()
                def clip(clipid):return next(c for c in suite.get_project(pid)['clips'] if c['clipId']==clipid)
                assert clip(cid)['keyframes']['opacity'][1]['v']==.7
                assert timeline.undoLast()['ok'] and clip(cid)['keyframes']['opacity'][1]['v']==.9
                assert timeline.redoLast()['ok'] and clip(cid)['keyframes']['opacity'][1]['v']==.7
                original_curve=clip(cid)['keyframes'];states=[];files={};preview._debounce.setInterval(20)
                def ease(u):
                    u=max(0.,min(1.,u));return .1+.6*(1.26*u*(1-u)**2+3*u*u*(1-u)+u**3)
                def reference(width,height,label,stamp):
                    rgb=np.zeros((height,width,3),float);rgb[:,:,2]=255;keep=np.ones((height,width),bool)
                    if label=='overlay-retimed':
                        u=max(0.,min(1.,stamp/2));w=854*.4;h=428*.4;x=(854-w)*u;y=(480-h)*.5
                        xx,yy=np.meshgrid((np.arange(width)+.5)*854/width,(np.arange(height)+.5)*480/height)
                        shape=(xx>=x)&(xx<x+w)&(yy>=y)&(yy<y+h)
                        rgb[shape]=[0,255,0] if stamp<1 else [255,0,0]
                        for edge,axis in ((x,xx),(x+w,xx),(y,yy),(y+h,yy)):keep&=abs(axis-edge)>5
                    else:
                        if label=='pulse-60fps':alpha=1. if round(stamp*60)==31 else 0.
                        elif label=='copy-retime-split':alpha=ease(stamp if stamp<1 else stamp-1)
                        else:alpha=ease(stamp/2)
                        rgb[:,:,0]=255*alpha;rgb[:,:,2]=255*(1-alpha)
                    return rgb,keep
                def capture(label):
                    progress(label);player.refreshPreview();until(lambda:preview.state in ('ready','error'));assert preview.state=='ready',preview.message
                    until(lambda:player.composedActive and not player._preroll and player._composed_meta.get('sourceKey')==preview._identity)
                    until(lambda:Path(player._player.source().toLocalFile()).resolve()==Path(preview._path).resolve())
                    sink=player._player.videoSink()
                    player.seekSequence(.1);until(lambda:not player._preroll and sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-100000)<20000)
                    player.seekSequence(.75);until(lambda:not player._preroll and sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-750000)<20000)
                    frame=sink.videoFrame();raw=raw_frame_rgb(frame);ref,keep=reference(frame.width(),frame.height(),label,frame.startTime()/1000000);error=abs(raw-ref)[keep]
                    measurement=dict(ptsUs=frame.startTime(),dimensions=[frame.width(),frame.height()],meanAbsoluteRgbError=float(np.mean(error)),p99AbsoluteRgbError=float(np.percentile(error,99)),physicalPresentationMeasured=False,sampleConversion='Independent BT709 Video-range planes; no toImage or screen capture')
                    assert measurement['meanAbsoluteRgbError']<2 and measurement['p99AbsoluteRgbError']<6,measurement
                    pre=root/(label+'-preview.mp4');shutil.copy2(preview._path,pre)
                    job=suite.start_render(pid,RenderCreate(expectedRevision=timeline.revision,encoder='cpu',resolution='480p',outputDir=str(root/(label+'-export'))))
                    until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'));assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                    exported=next((root/(label+'-export')).glob('*.mp4'));measurements=[]
                    for kind,path in [('preview',pre),('export',exported)]:
                        info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
                        assert int(v['nb_frames'])==120 and a['channels']==2 and a['sample_rate']=='48000' and v['avg_frame_rate']=='60/1'
                        assert (v['width'],v['height'])==((428,240) if kind=='preview' else (854,480)),v
                        cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-']);checks=[]
                        samples=(0,15,30,31,32,60,90,119)
                        for n in samples:
                            raw=cmd([ff,'-v','error','-i',str(path),'-vf',f'select=eq(n\\,{n})','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
                            image=np.frombuffer(raw,np.uint8).reshape(v['height'],v['width'],3).astype(float);ref,keep=reference(v['width'],v['height'],label,n/60);error=abs(image-ref)[keep]
                            check=dict(frame=n,meanAbsoluteRgbError=float(np.mean(error)),p99AbsoluteRgbError=float(np.percentile(error,99)))
                            assert check['meanAbsoluteRgbError']<2 and check['p99AbsoluteRgbError']<6,check
                            reference_path=root/(label+'-'+kind+'-'+str(n)+'-reference.rgb');reference_path.write_bytes(np.rint(ref).astype(np.uint8).tobytes())
                            files[reference_path.name]=dict(path=str(reference_path),sha256=sha(reference_path),dimensions=[v['width'],v['height']],scope='Independent analytic RGB geometry/curve; packed RGB24')
                            checks.append(check)
                        audio=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','2','-ar','48000','-f','f32le','-']),'<f4').reshape(-1,2)
                        rms=float(np.sqrt(np.mean(audio.astype(float)**2)));assert abs(rms-.2/np.sqrt(2))<.003,rms
                        data=dict(frames=checks,audioRms=rms);measurements.append(data);files[label+'-'+kind]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,measurement=data)
                    states.append(dict(label=label,sink=measurement,measurements=measurements))
                capture('video-ease-out')
                progress('pulse-ui');preview._debounce.setInterval(1000)
                assert timeline.setClipKeyframes(cid,{})
                for t,v in ((0,0),(.5,0),(31/60,1),(32/60,0),(2,0)):assert timeline.addKeyframe(t,v)
                assert len(clip(cid)['keyframes']['opacity'])==5
                preview._debounce.setInterval(20);capture('pulse-60fps')
                progress('copy-retime');preview._debounce.setInterval(1000);assert timeline.setClipKeyframes(cid,original_curve)
                token=timeline.beginTemporalEdit('rate_stretch');assert token and timeline.applyTemporalEdit(token,1,'end')
                suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',trackId=tid,assetId=aids[1],timelineStart=1,sourceStart=0,sourceEnd=2))
                timeline.refresh();second=next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['trackId']==tid and c['clipId']!=cid);timeline.selectClip(second)
                token=timeline.beginTemporalEdit('rate_stretch');assert token and timeline.applyTemporalEdit(token,1,'end')
                suite.patch_clip(pid,second,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],keyframes=dict(volume=[dict(t=0,v=.8)])))
                timeline.refresh();assert timeline.pasteClipAttributes(cid,[second],['transform']);copied=suite.get_project(pid)
                assert clip(second)['keyframes']['volume'][0]['v']==.8
                assert timeline.undoLast()['ok'] and set(clip(second)['keyframes'])=={'volume'}
                assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==copied['clips']
                assert timeline.splitClip(second,1.5);split=suite.get_project(pid)
                assert timeline.undoLast()['ok'] and len(suite.get_project(pid)['clips'])==3
                assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==split['clips']
                result['copyStageClips']=split['clips'];preview._debounce.setInterval(20);capture('copy-retime-split')
                progress('overlay');preview._debounce.setInterval(1000)
                for c in list(suite.get_project(pid)['clips']):
                    if c['trackId']==tid:assert timeline.deleteClip(c['clipId'])
                p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='overlay',assetId=aids[2],sourceStart=0,sourceEnd=4))
                cid=next(c['clipId'] for c in p['clips'] if c['track']=='overlay')
                suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],overlayX=0,overlayY=.5,overlayScale=.4))
                timeline.refresh();timeline.selectClip(cid);assert QMetaObject.invokeMethod(item('curvaProp_x'),'clicked')
                for t,v in ((0,0),(4,1)):assert timeline.addKeyframe(t,v)
                token=timeline.beginTemporalEdit('rate_stretch');assert token and timeline.applyTemporalEdit(token,2,'end')
                assert clip(cid)['speed']==2 and clip(cid)['keyframes']['x'][-1]['t']==2
                preview._debounce.setInterval(20);capture('overlay-retimed')
                for path,digest in sources.items():
                    assert sha(path)==digest;cmd([ff,'-v','error','-xerror','-i',path,'-f','null','-']);files['source-'+Path(path).name]=dict(path=path,sha256=digest,fullDecode=True)
                assert not warnings,warnings
                p=suite.get_project(pid);result.update(ok=True,curveUiVerified=True,curveFramePtsVerified=True,pulse60fpsVerified=True,copyRetimeSplitVerified=True,independentVolumePreserved=True,historyVerified=True,overlayAspectAndSourceTimeVerified=True,decodedFrameSamplesVerified=True,projectId=pid,expectedClips=p['clips'],expectedTracks=p['tracks'],states=states,files=files,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=str(window.property('lastError')))
        finally:media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/('reopen-result.json' if reopening else 'result.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
