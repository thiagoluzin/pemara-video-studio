"""Silent visual-layer controls/history journey with analytic RGB references."""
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
    from PySide6.QtGui import QImage
    from PySide6.QtQml import QQmlExpression,QQmlEngine
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate,ClipCreate,RenderCreate,TrackCreate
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
        def toggle(name,checked):
            obj=item(name);obj.setProperty('checked',checked);assert QMetaObject.invokeMethod(obj,'toggled')
        def slide(kind,key,value):
            token=timeline.beginParameterGesture('visual:'+cid+':'+kind+':'+key)
            for current in (value,value):
                obj=item('visualParam_'+kind+'_'+key);obj.setProperty('value',current);assert QMetaObject.invokeMethod(obj,'moved')
            timeline.endParameterGesture(token)
        def select(name,index):
            obj=item(name);obj.setProperty('currentIndex',index);assert QMetaObject.invokeMethod(obj,'activated',Q_ARG(int,index))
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
            evaluate(window,'setupWizard.close();abaMonitor=0;abaFerramentas=0')
            if reopening:
                expected=json.loads((root/'result.json').read_bytes());assert expected['ok']
                assert projects.openProject(expected['projectId']);timeline.refresh()
                actual=suite.get_project(expected['projectId'])
                assert actual['clips']==expected['expectedClips'] and actual['tracks']==expected['expectedTracks']
                result.update(ok=True,persistenceVerified=True)
            else:
                progress('sources');base=root/'Fundo azul á.mkv';foreground=root/'Objeto verde á.mkv';matte=root/'Matte alfa á.png'
                cmd([ff,'-v','error','-f','lavfi','-i','color=blue:s=1280x720:r=30:d=2','-f','lavfi','-i',"aevalsrc=exprs='0.2*sin(2*PI*440*t)|0.2*sin(2*PI*440*t)':s=48000:d=2",'-c:v','ffv1','-c:a','pcm_f32le',str(base)])
                cmd([ff,'-v','error','-f','lavfi','-i','color=0x00ff00:s=1280x720:r=30:d=2,drawbox=x=320:y=180:w=640:h=360:color=red:t=fill','-c:v','ffv1',str(foreground)])
                cmd([ff,'-v','error','-f','lavfi','-i','color=black@0:s=1280x720:r=30:d=1,format=rgba,drawbox=x=0:y=0:w=640:h=720:color=white@1:t=fill:replace=1','-frames:v','1','-update','1',str(matte)])
                sources={str(p):sha(p) for p in (base,foreground,matte)}
                pid=suite.create_project(ProjectCreate(name='Composição visual',width=1280,height=720,fps=30))['projectId']
                aids=[suite.add_local_file(pid,p)['assetId'] for p in (base,foreground,matte)]
                tids=[]
                for name in ('Fundo','Objeto','Matte'):
                    p=suite.add_track(pid,TrackCreate(expectedRevision=suite.get_project(pid)['revision'],kind='video',name=name));tids.append(next(t['trackId'] for t in p['tracks'] if t['name']==name))
                for aid,tid in zip(aids[:2],tids[:2],strict=True):
                    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',trackId=tid,assetId=aid,sourceStart=0,sourceEnd=2))
                assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active);timeline.refresh()
                cid=next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['trackId']==tids[1]);timeline.selectClip(cid)
                assert timeline.setTrackVolume(tids[0],.5)
                preview=player.preview;preview._debounce.setInterval(1000);preview.setPlaybackDivisor(2);preview.setPausedDivisor(2)
                progress('visual-ui')
                toggle('visualEnable_mask',True)
                for key,value in [('x',160),('y',90),('w',640),('h',540)]:slide('mask',key,value)
                toggle('visualEnable_chromaKey',True);toggle('visualChromaSpill',False)
                slide('chromaKey','similarity',.1);slide('chromaKey','blend',0)
                p=suite.get_project(pid);actual=next(c for c in p['clips'] if c['clipId']==cid)
                assert actual['mask']['w']==640 and actual['chromaKey']['enabled']
                color=item('visualChromaColor');color.setProperty('text','#not-a-color');assert QMetaObject.invokeMethod(color,'editingFinished')
                assert 'cor' in str(window.property('lastError')) and suite.get_project(pid)==p
                color=item('visualChromaColor');color.setProperty('text','#00FF00')
                states=[];files={};preview._debounce.setInterval(20)
                def reference(width,height,label,stamp):
                    x=(np.arange(width)+.5)*1280/width;y=(np.arange(height)+.5)*720/height
                    xx,yy=np.meshgrid(x,y);rgb=np.zeros((height,width,3),dtype=float);rgb[:,:,2]=255
                    if label=='transform-crop':
                        shape=(xx>=710)&(xx<890)&(yy>=360)&(yy<520);rgb[shape]=[127.5,0,127.5];edges=[710,890,360,520]
                    else:
                        shape=(xx>=320)&(xx<960)&(yy>=180)&(yy<540);edges=[320,960,180,540]
                        if label=='mask-key':shape&=xx<800;edges.append(800)
                        elif label=='mask-inverted':shape&=xx>=800;edges.append(800)
                        elif label.startswith('matte-'):
                            if not .5<=stamp<1.5:
                                if label=='matte-alpha':shape&=False
                            elif label=='matte-alpha':shape&=xx<640
                            else:shape&=xx>=640
                            edges.append(640)
                        rgb[shape]=[255,0,255] if label=='blend-screen' else [255,0,0]
                        if label=='matte-show-source' and .5<=stamp<1.5:rgb[xx<640]=[255,255,255]
                    keep=np.ones((height,width),bool)
                    # Known geometric edges only; no fitted offset/color/gain.
                    for edge in edges:
                        keep &= (abs(xx-edge)>6) & (abs(yy-edge)>6)
                    return rgb,keep
                def capture(label):
                    progress(label);player.refreshPreview();until(lambda:preview.state in ('ready','error'));assert preview.state=='ready',preview.message
                    until(lambda:player.composedActive and not player._preroll and player._composed_meta.get('sourceKey')==preview._identity)
                    until(lambda:Path(player._player.source().toLocalFile()).resolve()==Path(preview._path).resolve())
                    sink=player._player.videoSink()
                    # A different first seek prevents an old same-PTS frame
                    # from satisfying this state's monitor assertion.
                    player.seekSequence(.1);until(lambda:not player._preroll and sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-100000)<20000)
                    player.seekSequence(.75);until(lambda:not player._preroll and sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-750000)<20000)
                    sink_frame=sink.videoFrame();sink_image=sink_frame.toImage().convertToFormat(QImage.Format.Format_RGB888)
                    sink_rgb=np.frombuffer(sink_image.constBits(),np.uint8,count=sink_image.sizeInBytes()).reshape(sink_image.height(),sink_image.bytesPerLine())[:,:sink_image.width()*3].reshape(sink_image.height(),sink_image.width(),3).astype(float)
                    sink_ref,sink_keep=reference(sink_image.width(),sink_image.height(),label,sink_frame.startTime()/1000000)
                    sink_error=abs(sink_rgb-sink_ref)[sink_keep]
                    fmt=sink_frame.surfaceFormat()
                    cpu_measurement=dict(status='not_approved',ptsUs=sink_frame.startTime(),dimensions=[sink_image.width(),sink_image.height()],meanAbsoluteRgbError=float(np.mean(sink_error)),p99AbsoluteRgbError=float(np.percentile(sink_error,99)),physicalPresentationMeasured=False,colorSpace=str(fmt.colorSpace()),colorRange=str(fmt.colorRange()),colorTransfer=str(fmt.colorTransfer()),pixelFormat=str(fmt.pixelFormat()))
                    cpu_path=root/(label+'-qt-cpu.rgb');cpu_path.write_bytes(sink_rgb.astype(np.uint8).tobytes())
                    cpu_measurement.update(path=str(cpu_path),sha256=sha(cpu_path))
                    result.setdefault('qtCpuImageComparisons',[]).append(cpu_measurement)
                    raw_rgb=raw_frame_rgb(sink_frame);raw_error=abs(raw_rgb-sink_ref)[sink_keep]
                    sink_measurement=dict(ptsUs=sink_frame.startTime(),dimensions=[sink_frame.width(),sink_frame.height()],meanAbsoluteRgbError=float(np.mean(raw_error)),p99AbsoluteRgbError=float(np.percentile(raw_error,99)),physicalPresentationMeasured=False,sampleConversion='Independent BT709 video-range 8-bit NV12/YUV420P planes; not Qt toImage or a display capture',pixelFormat=str(fmt.pixelFormat()))
                    assert sink_measurement['meanAbsoluteRgbError']<2 and sink_measurement['p99AbsoluteRgbError']<6,sink_measurement
                    pre=root/(label+'-preview.mp4');shutil.copy2(preview._path,pre)
                    job=suite.start_render(pid,RenderCreate(expectedRevision=timeline.revision,encoder='cpu',resolution='480p',outputDir=str(root/(label+'-export'))))
                    until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'));assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                    exported=next((root/(label+'-export')).glob('*.mp4'));measurements=[]
                    for kind,path in [('preview',pre),('export',exported)]:
                        info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
                        assert int(v['nb_frames'])==60 and a['channels']==2 and a['sample_rate']=='48000'
                        assert (v['width'],v['height'])==((640,360) if kind=='preview' else (854,480)),v
                        cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                        frames=[]
                        for frame in (7,22,52):
                            raw=cmd([ff,'-v','error','-i',str(path),'-vf',f'select=eq(n\\,{frame})','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
                            image=np.frombuffer(raw,np.uint8).reshape(v['height'],v['width'],3).astype(float)
                            ref,keep=reference(v['width'],v['height'],label,frame/30)
                            error=abs(image-ref)[keep];mae=float(np.mean(error));p99=float(np.percentile(error,99))
                            assert mae<2 and p99<6,(label,kind,frame,mae,p99)
                            frames.append(dict(frame=frame,meanAbsoluteRgbError=mae,p99AbsoluteRgbError=p99,comparedPixels=int(keep.sum())))
                            if frame==22:
                                ref_path=root/(label+'-'+kind+'-reference.rgb');ref_path.write_bytes(ref.astype(np.uint8).tobytes());files[label+'-'+kind+'-reference']=dict(path=str(ref_path),sha256=sha(ref_path),scope='Analytic RGB geometry; packed RGB24',dimensions=[v['width'],v['height']])
                        audio=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
                        rms=float(np.sqrt(np.mean(audio[4800:91200].astype(float)**2)));assert abs(rms-.1/np.sqrt(2))<.003,rms
                        measurement=dict(frames=frames,audioRms=rms);measurements.append(measurement)
                        files[label+'-'+kind]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,measurement=measurement)
                    states.append(dict(name=label,sourceKey=preview._identity,measurements=measurements,sink=sink_measurement))
                capture('mask-key')
                toggle('visualInvert',True);capture('mask-inverted')
                assert timeline.undoLast()['ok'] and not next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['mask']['invert']
                assert timeline.redoLast()['ok'];toggle('visualEnable_mask',False)
                toggle('visualEnable_visualTransform',True)
                for key,value in [('left',.5),('rotation',90),('scale',.5),('x',.125),('opacity',.5)]:slide('visualTransform',key,value)
                capture('transform-crop');toggle('visualEnable_visualTransform',False)
                assert timeline.setTrackBlendMode(tids[1],'screen');capture('blend-screen');assert timeline.undoLast()['ok']
                p=suite.add_clip(pid,ClipCreate(expectedRevision=timeline.revision,track='video',trackId=tids[2],assetId=aids[2],timelineStart=.5,duration=1))
                matte_cid=next(c['clipId'] for c in p['clips'] if c['trackId']==tids[2]);timeline.refresh();timeline.selectClip(cid)
                panel=item('visualCompositionPanel');cfg=panel.property('sources');cfg=cfg.toVariant() if hasattr(cfg,'toVariant') else list(cfg)
                index=next(i for i,t in enumerate(cfg) if t['trackId']==tids[2]);select('visualMatteSource',index)
                capture('matte-alpha');select('visualMatteMode',1);toggle('visualMatteInvert',True);capture('matte-luma-invert')
                toggle('visualMatteShow',True);capture('matte-show-source')
                # Cycle and deletion remain refused with identical model bytes.
                before=suite.get_project(pid);assert not timeline.setTrackMatte(tids[2],tids[1],'alpha',False,False)
                assert suite.get_project(pid)==before and 'ciclo' in str(window.property('lastError'))
                assert timeline.deleteClip(matte_cid);assert timeline.undoLast()['ok'];assert suite.get_project(pid)['clips']==before['clips']
                for kind in ('mask','chromaKey','visualTransform'):
                    button=item('visualRemove_'+kind);assert QMetaObject.invokeMethod(button,'clicked')
                    assert not next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid).get(kind)
                    assert timeline.undoLast()['ok']
                    assert suite.get_project(pid)['clips']==before['clips']
                for path,digest in sources.items():
                    assert sha(path)==digest;cmd([ff,'-v','error','-xerror','-i',path,'-f','null','-'])
                    files['source-'+Path(path).name]=dict(path=path,sha256=digest,fullDecode=True)
                assert not warnings,warnings
                p=suite.get_project(pid);result.update(ok=True,visualUiVerified=True,alphaIntersectionVerified=True,maskInvertVerified=True,transformCropVerified=True,rgbBlendVerified=True,trackMatteAlphaLumaVerified=True,matteTimingAndShowSourceVerified=True,historyAndRefusalVerified=True,exportMaskScalingVerified=True,emptyFirstTrackGainVerified=True,decodedFrameSamplesVerified=True,
                    projectId=pid,expectedClips=p['clips'],expectedTracks=p['tracks'],states=states,files=files,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=str(window.property('lastError')))
        finally:media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/('reopen-result.json' if reopening else 'result.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
