"""Silent own-window proof of exact envelopes, GUI knots and composed output."""
from __future__ import annotations
import hashlib,json,os,shutil,subprocess,time,traceback,wave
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
    from PySide6.QtCore import QCoreApplication,QObject,QMetaObject,Q_ARG
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression,QQmlEngine
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate,ClipCreate,RenderCreate
    import numpy as np
    original=QAudioOutput.setVolume;QAudioOutput.setVolume=lambda output,_value:original(output,0)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result=dict(ok=False,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False)
    def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext();timeline=ctx.contextProperty('timelineController');player=ctx.contextProperty('playerController');projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        warnings=[];engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
        def until(predicate):
            end=min(started+240,time.monotonic()+35)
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
        try:
            from desktop.controllers import decoder_acceleration
            for output_player in decoder_acceleration._PLAYERS.values():
                audio=output_player.audioOutput()
                if audio is not None:audio.setVolume(0);audio.setMuted(True)
            evaluate(window,'setupWizard.close();abaMonitor=0;abaFerramentas=4')
            if reopening:
                expected=json.loads((root/'result.json').read_bytes());assert expected['ok']
                assert projects.openProject(expected['projectId']);timeline.refresh()
                assert suite.get_project(expected['projectId'])['clips']==expected['expectedClips']
                result.update(ok=True,persistenceVerified=True)
            else:
                source=root/'Fade estéreo á.mkv'
                cmd([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=60:d=2','-f','lavfi','-i',"aevalsrc=exprs='0.4*sin(2*PI*440*t)|0.2*sin(2*PI*880*t)':s=48000:d=2",'-c:v','ffv1','-c:a','pcm_f32le',str(source)])
                source_sha=sha(source)
                pid=suite.create_project(ProjectCreate(name='Envelopes 60fps',width=854,height=480,fps=60))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
                p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=2));cid=p['clips'][0]['clipId']
                assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active);timeline.refresh();timeline.selectClip(cid)
                timeline.setSnapEnabled(False);timeline.keyframeProp='volume'
                assert timeline.setTrackVolume('video',.5) and timeline.setMixBus('master','volume',.5)
                preview=player.preview;preview._debounce.setInterval(1000)
                def curve():return next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid).get('keyframes',{}).get('volume',[])
                def create(points):
                    for point in reversed(list(curve())):assert timeline.removeKeyframe(point['t'])
                    for t,v in points:assert timeline.addKeyframe(t,v)
                progress('curve-ui')
                create([(0,0),(.5,1),(1.5,1),(2,0)])
                # Two value moves are one gesture, and real QML handler updates it.
                assert timeline.beginKeyframeGesture(.5)
                for value in (.8,1.0):
                    slider=item('curvaValor_1');slider.setProperty('value',value);assert QMetaObject.invokeMethod(slider,'moved')
                timeline.endKeyframeGesture()
                assert curve()[1]['v']==1
                assert timeline.undoLast()['ok'] and curve()[1]['v']==1
                assert timeline.redoLast()['ok'] and curve()[1]['v']==1
                states=[];files={};preview._debounce.setInterval(20)
                def samples(path):return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
                source_pcm=samples(source);assert len(source_pcm)==96000
                clock=np.arange(len(source_pcm))/48000
                def capture(label,envelope,lowpass=False):
                    progress(label);player.refreshPreview();until(lambda:preview.state in ('ready','error'));assert preview.state=='ready',preview.message
                    until(lambda:player.composedActive and not player._preroll and player._composed_meta.get('sourceKey')==preview._identity)
                    player.seekSequence(.5);sink=player._player.videoSink();until(lambda:not player._preroll and sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-500000)<1000)
                    assert sink.videoFrame().toImage().pixelColor(10,10).red()>220
                    pre=root/(label+'-preview.mp4');shutil.copy2(preview._path,pre)
                    job=suite.start_render(pid,RenderCreate(expectedRevision=timeline.revision,encoder='cpu',resolution='480p',outputDir=str(root/(label+'-export'))))
                    until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'));assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                    exported=next((root/(label+'-export')).glob('*.mp4'));expected=source_pcm.astype(float)*envelope[:,None]*.25
                    reference=root/(label+'-reference.wav')
                    with wave.open(str(reference),'wb') as output:
                        output.setnchannels(2);output.setsampwidth(4);output.setframerate(48000);output.writeframes(np.round(expected*2147483647).astype('<i4').tobytes())
                    if lowpass:
                        before_filter=root/(label+'-before-filter.wav');reference.rename(before_filter)
                        cmd([ff,'-v','error','-i',str(before_filter),'-af','lowpass=f=900:poles=2','-c:a','pcm_f32le',str(reference)])
                        expected=samples(reference)
                        files[label+'-reference-input']=dict(path=str(before_filter),sha256=sha(before_filter),fullDecode=True)
                    files[label+'-reference']=dict(path=str(reference),sha256=sha(reference),fullDecode=True,scope='Independent NumPy envelope multiplied by decoded source and explicit track/master gains; PCM signed32 stereo48kHz.')
                    measurements=[]
                    for kind,path in [('preview',pre),('export',exported)]:
                        info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
                        assert (v['width'],v['height'],int(v['nb_frames']))==(854,480,120) and a['channels']==2 and a['sample_rate']=='48000'
                        cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-']);actual=samples(path)[:len(expected)]
                        assert len(actual)==len(expected)
                        error=float(np.sqrt(np.mean((actual.astype(float)-expected)**2)));rms=float(np.sqrt(np.mean(expected**2)))
                        gain=float(np.sqrt(np.mean(actual.astype(float)**2))/rms)
                        measurement=dict(normalizedRmsError=error/rms,rmsGain=gain,peak=float(np.max(abs(actual))),pulsePeak=float(np.max(abs(actual[24000:26000]))))
                        assert error/rms<.07 and abs(gain-1)<.04,measurement
                        if label=='pulse-60fps':assert measurement['pulsePeak']>.07 and float(np.max(abs(actual[30000:])))<.0001,measurement
                        files[label+'-'+kind]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,measurement=measurement);measurements.append(measurement)
                    states.append(dict(name=label,sourceKey=preview._identity,measurements=measurements))
                fade=np.interp(clock,[0,.5,1.5,2],[0,1,1,0]);capture('fade-linear',fade)
                # Hold selected via the production QML ComboBox signal.
                box=item('curvaTipo_0');model=box.property('model');model=model.toVariant() if hasattr(model,'toVariant') else list(model)
                index=model.index('hold');box.setProperty('currentIndex',index);assert QMetaObject.invokeMethod(box,'activated',Q_ARG(int,index))
                assert curve()[0]['type']=='hold';capture('hold-and-fade-out',np.where(clock<.5,0,np.interp(clock,[.5,1.5,2],[1,1,0])))
                assert timeline.undoLast()['ok'] and curve()[0]['type']=='linear'
                assert timeline.redoLast()['ok'] and curve()[0]['type']=='hold'
                create([(0,0),(.5,0),(31/60,0),(32/60,0),(2,0)])
                stamp=curve()[2]['t'];assert timeline.beginKeyframeGesture(stamp)
                slider=item('curvaValor_2');slider.setProperty('value',1);assert QMetaObject.invokeMethod(slider,'moved');timeline.endKeyframeGesture()
                points=curve();pulse=np.interp(clock,[p['t'] for p in points],[p['v'] for p in points]);capture('pulse-60fps',pulse)
                create([(0,0),(.5,1),(1.5,1),(2,0)])
                assert timeline.splitClip(cid,.25)
                assert timeline.undoLast()['ok'] and len(suite.get_project(pid)['clips'])==1
                assert timeline.redoLast()['ok'] and len(suite.get_project(pid)['clips'])==2
                capture('fade-split',fade)
                player.setMuted(True);player.seekSequence(.2);until(lambda:not player._preroll)
                records=[]
                def collect():
                    row=player.audioLevels
                    if row['active']:records.append(row)
                player.audioLevelsChanged.connect(collect);player.playSequence();until(lambda:len(records)>12);player.pauseSequence();player.audioLevelsChanged.disconnect(collect)
                actual=samples(files['fade-split-preview']['path']);meter_errors=[]
                for row in records:
                    start=round(row['startUs']*48000/1000000);part=actual[start:start+row['frames']]
                    assert len(part)==row['frames']
                    rms=np.sqrt(np.mean(part.astype(float)**2,axis=0));observed=np.array([c['rms'] for c in row['channels']]);error=float(np.max(abs(rms-observed)));assert error<.00001,error;meter_errors.append(error)
                assert not player.audioLevels['active'] and not warnings,warnings
                # Audio-only clips have their own producer path, same envelope,
                # track fader and DSP stack. Keep the red picture, mute its audio.
                for clip in suite.get_project(pid)['clips']:
                    assert timeline.toggleClipMuted(clip['clipId'])
                wav=root/'Som.wav';cmd([ff,'-v','error','-i',str(source),'-vn','-c:a','pcm_f32le',str(wav)])
                audio_id=suite.add_local_file(pid,wav)['assetId']
                suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='voice',assetId=audio_id,sourceStart=0,sourceEnd=2))
                timeline.refresh();cid=next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['track']=='voice');timeline.selectClip(cid)
                assert timeline.setTrackVolume('voice',.5)
                create([(0,0),(.5,1),(1.5,1),(2,0)])
                assert timeline.addAudioEffect(cid,'low_pass');effect=timeline.audioEffectStack(cid)[0]
                assert timeline.setAudioEffectParam(cid,effect['id'],'frequencia',900)
                capture('audio-only-fade',fade,lowpass=True)
                assert sha(source)==source_sha
                files['source']=dict(path=str(source),sha256=source_sha,fullDecode=True)
                result.update(ok=True,curveUiVerified=True,historyVerified=True,linearFadesVerified=True,holdVerified=True,pulse60fpsVerified=True,splitPreservesEnvelope=True,pcmMeterVerified=True,audioOnlyStackAndTrackGainVerified=True,
                    states=states,files=files,meterMaximumError=max(meter_errors),projectId=pid,expectedClips=suite.get_project(pid)['clips'],qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=str(window.property('lastError')))
        finally:media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/('reopen-result.json' if reopening else 'result.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
