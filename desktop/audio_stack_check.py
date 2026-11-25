"""Private audio effect stack journey, with independent PCM references and no audible sound."""
from __future__ import annotations
import hashlib,json,os,shutil,subprocess,time,traceback
from pathlib import Path

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def reopen(data_dir):
    try:return _reopen(data_dir)
    except Exception as exc:
        traceback.print_exc();print(json.dumps(dict(ok=False,error=str(exc))));return 1

def _reopen(data_dir):
    from app.bootstrap import create_suite,shutdown_suite
    root=Path(data_dir);os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    expected=json.loads((root/'result.json').read_bytes());suite=create_suite(root/'data')
    try:
        assert expected['ok']
        project=suite.get_project(expected['projectId'])
        assert project['clips']==expected['expectedClips']
        assert suite.get_preset(expected['presetId'])['documento']==expected['expectedPreset']
        assert sha(expected['sharedPreset']['path'])==expected['sharedPreset']['sha256']
        result=dict(ok=True,persistenceVerified=True,projectId=expected['projectId'],presetId=expected['presetId'],screenInputsUsed=False,microphoneUsed=False,audioPlayed=False)
        (root/'reopen-result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0
    finally:shutdown_suite(suite)

def upgrade(data_dir):
    try:return _upgrade(data_dir)
    except Exception as exc:
        traceback.print_exc();print(json.dumps(dict(ok=False,error=str(exc))));return 1

def _upgrade(data_dir):
    """Old DSP/cache fixture is supplied by the explicit private QA generator."""
    from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg,resolve_ffprobe,ensure_backend_on_path
    ensure_backend_on_path()
    from PySide6.QtCore import QCoreApplication
    from desktop.controllers.preview_controller import PreviewController
    import numpy as np
    root=Path(data_dir);os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    old=json.loads((root/'old-fixture.json').read_bytes())
    app=QCoreApplication.instance() or QCoreApplication([]);suite=create_suite(root/'data');controller=PreviewController(suite)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    def command(args):return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    try:
        controller.setProjectId(old['projectId']);controller._debounce.setInterval(20)
        assert controller._identity!=old['sourceKey'] and controller.state=='waiting',controller.state
        end=time.monotonic()+45
        while controller.state not in ('ready','error') and time.monotonic()<end:app.processEvents();time.sleep(.005)
        assert controller.state=='ready',controller.message
        meta=suite.preview_state(old['projectId'],resolution_divisor=1,source_key=controller._identity)
        assert meta['segmentCache']['reused']==0 and not meta['segmentCache']['audioReused'],meta['segmentCache']
        path=root/'new-preview.mp4';shutil.copy2(controller._path,path)
        info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(path)]));video=next(v for v in info['streams'] if v['codec_type']=='video');assert int(video['nb_frames'])==240
        command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
        def peak(media):return float(np.max(abs(np.frombuffer(command([ff,'-v','error','-i',str(media),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4'))))
        old_peak=peak(old['retained']['path']);new_peak=peak(path)
        assert old_peak>.9 and new_peak<.27,(old_peak,new_peak)
        assert sha(old['retained']['path'])==old['retained']['sha256']
        result=dict(ok=True,oldCacheRefused=True,wholeAndSegmentRebuilt=True,sourceKeyBefore=old['sourceKey'],sourceKeyAfter=controller._identity,oldPeak=old_peak,newPeak=new_peak,oldRetained=old['retained'],newRetained=dict(path=str(path),sha256=sha(path)),ffprobe=info,metadata=meta,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False,seconds=time.monotonic()-started)
        (root/'upgrade-result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0
    finally:controller.shutdown();shutdown_suite(suite)


def run(data_dir):
    try:return _run(data_dir)
    except Exception as exc:traceback.print_exc();print(json.dumps(dict(ok=False,error=str(exc))));return 1

def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    root=Path(data_dir).resolve();assert not root.exists() or not any(root.iterdir());root.mkdir(parents=True,exist_ok=True)
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    (root/'config.json').write_text(json.dumps(dict(initialized=True,ai=dict(mode='none'))),encoding='utf-8')
    from app.bootstrap import ensure_backend_on_path,resolve_ffmpeg,resolve_ffprobe
    ensure_backend_on_path()
    from PySide6.QtCore import QCoreApplication,QObject,QMetaObject,QUrl
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression,QQmlEngine
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate,ClipCreate,RenderCreate
    original_volume=QAudioOutput.setVolume;QAudioOutput.setVolume=lambda output,_value:original_volume(output,0)
    ff,probe=resolve_ffmpeg(),resolve_ffprobe();started=time.monotonic()
    result=dict(ok=False,mode='audio-stack-check',screenInputsUsed=False,microphoneUsed=False,audioPlayed=False)
    def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        import numpy as np
        window=engine.rootObjects()[0];ctx=engine.rootContext();timeline=ctx.contextProperty('timelineController');player=ctx.contextProperty('playerController');media=ctx.contextProperty('mediaController');projects=ctx.contextProperty('projectController');warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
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
        def item(name):
            until(lambda:find(name) is not None);return find(name)
        def click(name):
            target=item(name)
            if target.metaObject().indexOfSignal('clicked()')>=0:
                assert QMetaObject.invokeMethod(target,'clicked');return
            for child in target.childItems():
                mo=child.metaObject()
                if any(bytes(mo.method(i).methodSignature()).startswith(b'clicked(') for i in range(mo.methodOffset(),mo.methodCount())):
                    evaluate(child,'clicked(null)');return
            raise AssertionError('No click handler: '+name)
        def progress(stage):(root/'progress.json').write_text(json.dumps(dict(stage=stage,seconds=time.monotonic()-started)),encoding='utf-8')
        try:
            from desktop.controllers import decoder_acceleration
            for output_player in decoder_acceleration._PLAYERS.values():
                audio=output_player.audioOutput()
                if audio is not None:audio.setVolume(0);audio.setMuted(True)
            evaluate(window,'setupWizard.close();abaMonitor=0;abaFerramentas=0')
            progress('source')
            source=root/'Som e vídeo á.mkv'
            expression="if(lt(t,1.5),0.08,0.55)*(sin(2*PI*440*t)+0.3*sin(2*PI*2500*t))"
            cmd([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=30:d=3','-f','lavfi','-i',f"aevalsrc=exprs='{expression}|{expression}':s=48000:d=3",'-c:v','ffv1','-c:a','pcm_f32le',str(source)])
            source_sha=sha(source)
            pid=suite.create_project(ProjectCreate(name='Cadeia de áudio',width=854,height=480,fps=30))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=3));cid=p['clips'][0]['clipId']
            assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active);timeline.refresh();timeline.selectClip(cid)
            preview=player.preview;preview._debounce.setInterval(1000)
            def stack():return timeline.audioEffectStack(cid)
            def adjust(entry,key,value):
                gesture='audio:'+cid+':'+entry['id']+':'+key;token=timeline.beginParameterGesture(gesture)
                for current in (value-.01,value):
                    slider=item('audioFxParam_'+entry['id']+'_'+key);slider.setProperty('value',current);assert QMetaObject.invokeMethod(slider,'moved')
                timeline.endParameterGesture(token)
            browser=item('navegadorEfeitos')
            def browser_apply(kind,name):
                evaluate(window,'abaFerramentas=3');browser.setProperty('aba',kind);item('browserBusca').setProperty('text',name)
                until(lambda:find('browserItem_'+name) is not None);click('browserItem_'+name);evaluate(window,'abaFerramentas=0')
            progress('video-scope-catalog')
            from PySide6.QtCore import Q_ARG
            project_clip=suite.get_project(pid)['clips'][0]
            scope_choices=[]
            for scope,reference,control in [('master',aid,'mestreNovo'),('track',project_clip['trackId'],'trilhaNovo')]:
                box=item(control);choices=list(box.property('model').toVariant()) if hasattr(box.property('model'),'toVariant') else list(box.property('model'))
                for entry in timeline.effectCatalog:
                    if entry['id'] not in ('saturation',):assert entry['label'] in choices,entry['label']
                selected=choices.index('Desfoque gaussiano');box.setProperty('currentIndex',selected)
                assert QMetaObject.invokeMethod(box,'activated',Q_ARG(int,selected))
                effect=timeline.stackFor(scope,reference)[0];assert effect['type']=='gaussian_blur'
                slider=item('effectParam_'+scope+'_'+effect['id']+'_sigma');slider.setProperty('value',2);assert QMetaObject.invokeMethod(slider,'moved')
                assert timeline.stackFor(scope,reference)[0]['params']['sigma']==2
                assert timeline.undoLast()['ok'];assert timeline.undoLast()['ok'] and not timeline.stackFor(scope,reference)
                scope_choices.append(dict(scope=scope,choices=len(choices),type=effect['type'],parameter=2))
            progress('audio-ui');browser_apply('audioEffects','compressor');compressor=stack()[0]
            before=stack();adjust(compressor,'razao',4);changed=stack();assert changed[0]['params']['razao']==4
            assert timeline.undoLast()['ok'] and stack()==before;assert timeline.redoLast()['ok'] and stack()==changed
            for key,value in [('limiar',-18),('ataque',10),('solta',100),('ganho',6)]:adjust(compressor,key,value)
            # The inspector add dropdown is live, in addition to the browser route.
            dropdown=item('audioFxAdd');index=next(i+1 for i,e in enumerate(timeline.audioEffectCatalog) if e['id']=='limiter');dropdown.setProperty('currentIndex',index)
            from PySide6.QtCore import Q_ARG
            assert QMetaObject.invokeMethod(dropdown,'activated',Q_ARG(int,index))
            limiter=stack()[1];adjust(limiter,'teto',.25)
            assert [e['type'] for e in stack()]==['compressor','limiter']
            assert stack()[1]['params']['teto']==.25
            progress('audio-presets');item('audioPresetName').setProperty('text','Cadeia á #31');click('audioPresetSave')
            preset=next(p for p in timeline.presetLibrary['presets'] if p['label']=='Cadeia á #31');preset_id=preset['id']
            assert preset['kind']=='audio' and len(preset['campos']['audioEffects'])==2
            old_ids=[e['id'] for e in stack()];browser_apply('custom',preset_id)
            assert not set(old_ids)&{e['id'] for e in stack()};base_stack=stack()
            exported=root/'Áudio #31%.pvs.json';dialog=item('presetExportDialog');dialog.setProperty('selectedFile',QUrl.fromLocalFile(str(exported)));assert QMetaObject.invokeMethod(dialog,'accepted')
            assert exported.is_file();shared_sha=sha(exported);expected_preset=suite.get_preset(preset_id)['documento'];assert json.loads(exported.read_bytes())==expected_preset
            assert timeline.deletePreset(preset_id)
            imported=item('presetImportDialog');imported.setProperty('selectedFile',QUrl.fromLocalFile(str(exported)));assert QMetaObject.invokeMethod(imported,'accepted')
            assert suite.get_preset(preset_id)['documento']==expected_preset
            invalid={**expected_preset,'campos':{'audioEffects':[{'type':'unknown-audio'}]}};invalid_path=root/'inválido.pvs.json';invalid_path.write_text(json.dumps(invalid),encoding='utf-8')
            pristine=suite.get_project(pid);evaluate(window,'lastError=""');imported.setProperty('selectedFile',QUrl.fromLocalFile(str(invalid_path)));assert QMetaObject.invokeMethod(imported,'accepted')
            invalid_error=str(window.property('lastError'));assert invalid_error and suite.get_project(pid)==pristine and suite.get_preset(preset_id)['documento']==expected_preset
            partial={**expected_preset,'id':'audio-partial','label':'Áudio parcial','campos':{'audioEffects':[*expected_preset['campos']['audioEffects'],{'type':'unknown-audio'}]}}
            partial_path=root/'parcial.pvs.json';partial_path.write_text(json.dumps(partial),encoding='utf-8');imported.setProperty('selectedFile',QUrl.fromLocalFile(str(partial_path)));assert QMetaObject.invokeMethod(imported,'accepted')
            warning=str(item('browserAviso').property('text'));assert 'ressalvas' in warning
            # Volume-only legacy presets change the fader without replacing DSP.
            assert timeline.applyPresetToClip(cid,'audio_fundo','substituir') and stack()==base_stack
            assert timeline.undoLast()['ok'] and stack()==base_stack and suite.get_project(pid)['clips'][0]['volume']==1
            assert timeline.applyPresetToClip(cid,preset_id,'acrescentar');expanded=stack();assert len({e['id'] for e in expanded})==4
            button=item('audioFxEnable_'+expanded[-1]['id']);button.setProperty('checked',False);click('audioFxEnable_'+expanded[-1]['id'])
            assert stack()[-1]['enabled'] is False and stack()[:-1]==expanded[:-1]
            click('audioFxRemove_'+expanded[-1]['id']);assert len(stack())==3
            for _ in range(3):assert timeline.undoLast()['ok']
            assert stack()==base_stack
            assert timeline.addTextClip('Sem áudio',4,1);bad_clip=next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['track']=='text');timeline.selectClip(bad_clip)
            before=suite.get_project(pid);assert not timeline.addAudioEffect(bad_clip,'limiter') and not timeline.applyPresetToClip(bad_clip,preset_id,'substituir') and suite.get_project(pid)==before
            assert not item('audioEffectStackPanel').property('visible')
            assert timeline.undoLast()['ok'];timeline.selectClip(cid);assert stack()==base_stack
            progress('audio-media');preview._debounce.setInterval(20);files={};states=[]
            compressor_filter='acompressor=threshold=-18dB:ratio=4:attack=10:release=100:makeup=6dB'
            limiter_filter='alimiter=limit=0.25:attack=5:release=50:latency=1:level=0'
            def samples(path):return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
            def compare(actual,reference):
                n=min(len(actual),len(reference));pad=4800;target=reference[pad:n-pad].astype(float)
                rms=float(np.sqrt(np.mean(target**2)));choices=[]
                for lag in range(-2,3):
                    selected=actual[pad+lag:n-pad+lag].astype(float)
                    choices.append((float(np.sqrt(np.mean((selected-target)**2))/rms),lag,float(np.sqrt(np.mean(selected**2))/rms)))
                error,lag,gain=min(choices)
                return dict(normalizedRmsError=error,lagSamples=lag,rmsGain=gain,peak=float(np.max(abs(actual))))
            def capture(label,filters):
                player.refreshPreview();until(lambda:preview.state in ('ready','error'));assert preview.state=='ready',preview.message
                until(lambda:player.composedActive and player._composed_meta.get('sourceKey')==preview._identity and preview._revision==suite.get_project(pid)['revision'])
                player.seekSequence(.5);sink=player._player.videoSink();until(lambda:sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-500000)<1000 and not player._preroll)
                color=sink.videoFrame().toImage().pixelColor(10,10);assert color.red()>220 and color.green()<30 and color.blue()<30
                pre=root/(label+'-preview.mp4');shutil.copy2(preview._path,pre)
                job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/(label+'-export'))))
                until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'));assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                export=next((root/(label+'-export')).glob('*.mp4'));reference=root/(label+'-reference.wav')
                reference_filters='aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,'+filters+',alimiter=limit=0.95:latency=1:level=0,atrim=duration=3'
                cmd([ff,'-v','error','-i',str(source),'-vn','-af',reference_filters,'-c:a','pcm_f32le',str(reference)])
                expected=samples(reference);assert len(expected)==144000
                files[label+'-reference']=dict(path=str(reference),sha256=sha(reference),fullDecode=True,scope='Independent explicit FFmpeg DSP chain plus known master output limiter; float stereo PCM 48kHz.')
                observations=[]
                for kind,path in [('preview',pre),('export',export)]:
                    info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
                    assert (v['width'],v['height'],int(v['nb_frames']))==(854,480,90) and a['sample_rate']=='48000' and a['channels']==2
                    cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-']);actual=samples(path);measurement=compare(actual,expected)
                    assert measurement['normalizedRmsError']<.04 and abs(measurement['lagSamples'])<=1 and abs(measurement['rmsGain']-1)<.04,measurement
                    files[label+'-'+kind]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,measurement=measurement);observations.append(measurement)
                states.append(dict(name=label,effects=stack(),sourceKey=preview._identity,sinkPts=.5,observations=observations))
                return pre,reference
            first,first_ref=capture('compressor-then-limiter',compressor_filter+','+limiter_filter)
            assert files['compressor-then-limiter-preview']['measurement']['peak']<.27
            click('audioFxDown_'+stack()[0]['id']);assert [e['type'] for e in stack()]==['limiter','compressor']
            second,second_ref=capture('limiter-then-compressor',limiter_filter+','+compressor_filter)
            wrong=compare(samples(first),samples(second_ref));assert wrong['normalizedRmsError']>.08,wrong
            limiter=stack()[0];button=item('audioFxEnable_'+limiter['id']);button.setProperty('checked',False);click('audioFxEnable_'+limiter['id']);assert stack()[0]['enabled'] is False
            assert not item('audioFxParam_'+limiter['id']+'_teto').property('enabled')
            capture('limiter-disabled',compressor_filter)
            assert not warnings,warnings
            assert sha(source)==source_sha and sha(exported)==shared_sha
            result.update(ok=True,audioEffectsUiVerified=True,audioPresetsVerified=True,historyAndIdentityVerified=True,renderOrderVerified=True,limiterCeilingVerified=True,noAudioClipRefused=True,
                videoScopeCatalogVerified=True,videoScopeChoices=scope_choices,projectId=pid,presetId=preset_id,expectedClips=suite.get_project(pid)['clips'],expectedPreset=expected_preset,sharedPreset=dict(path=str(exported),sha256=shared_sha),source=dict(path=str(source),sha256=source_sha),
                invalidImportError=invalid_error,partialImportWarning=warning,files=files,states=states,wrongOrderMeasurement=wrong,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=str(window.property('lastError')))
        finally:media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result,ensure_ascii=True));return 0 if result['ok'] else 1
