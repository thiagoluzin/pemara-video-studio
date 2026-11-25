"""Private effects/preset UI-to-render journey, with independent FFmpeg references."""
from __future__ import annotations
import hashlib,json,os,re,shutil,subprocess,time,traceback
from pathlib import Path

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def reopen(data_dir):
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
    result=dict(ok=False,mode='effects-workflow-check',screenInputsUsed=False,microphoneUsed=False,audioPlayed=False)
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
            evaluate(window,'setupWizard.close();abaMonitor=0;abaFerramentas=3')
            progress('source')
            source=root/'Fonte detalhada á.mkv'
            cmd([ff,'-v','error','-f','lavfi','-i','testsrc2=s=854x480:r=30:d=2','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(source)])
            source_sha=sha(source)
            pid=suite.create_project(ProjectCreate(name='Pilha e presets',width=854,height=480,fps=30))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=2));cid=p['clips'][0]['clipId']
            assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active);timeline.refresh();timeline.selectClip(cid)
            preview=player.preview;preview._debounce.setInterval(1000)
            browser=item('navegadorEfeitos')
            def stack():return timeline.effectStack(cid)
            def browser_apply(effect):
                evaluate(window,'abaFerramentas=3');browser.setProperty('aba','videoEffects');item('browserBusca').setProperty('text',effect)
                until(lambda:item('browserLista').property('count')==1)
                click('browserItem_'+effect);evaluate(window,'abaFerramentas=0')
            def adjust(scope,reference,effect,key,value):
                slider=item('effectParam_'+scope+'_'+effect['id']+'_'+key)
                gesture=('effect:' if scope=='clip' else 'stack:'+scope+':')+reference+':'+effect['id']+':'+key
                token=timeline.beginParameterGesture(gesture)
                slider.setProperty('value',value-1);assert QMetaObject.invokeMethod(slider,'moved')
                slider=item('effectParam_'+scope+'_'+effect['id']+'_'+key);slider.setProperty('value',value);assert QMetaObject.invokeMethod(slider,'moved')
                timeline.endParameterGesture(token)
            progress('browser-and-parameters');browser_apply('pixelate');pixel=stack()[0];before=stack();adjust('clip',cid,pixel,'size',32)
            assert stack()[0]['params']['size']==32
            changed=stack();assert timeline.undoLast()['ok'] and stack()==before;assert timeline.redoLast()['ok'] and stack()==changed
            browser_apply('gaussian_blur');blur=stack()[1];adjust('clip',cid,blur,'sigma',3)
            assert stack()[1]['params']['sigma']==3
            clip=suite.get_project(pid)['clips'][0]
            for scope,reference in [('master',aid),('track',clip['trackId'])]:
                assert timeline.addStackEffect(scope,reference,'gaussian_blur',0)
                entry=timeline.stackFor(scope,reference)[0];adjust(scope,reference,entry,'sigma',2)
                assert timeline.stackFor(scope,reference)[0]['params']['sigma']==2
                assert timeline.undoLast()['ok'];assert timeline.undoLast()['ok'] and not timeline.stackFor(scope,reference)
            assert timeline.addRegistryEffect(cid,'saturation');assert stack()[-1]['value']==1.3
            assert timeline.undoLast()['ok']
            progress('presets-share')
            evaluate(window,'abaFerramentas=3');item('browserNomePreset').setProperty('text','Meu look á #31');click('browserSalvar')
            preset=next(p for p in timeline.presetLibrary['presets'] if p['label']=='Meu look á #31');preset_id=preset['id']
            item('browserBusca').setProperty('text',preset_id);until(lambda:item('browserLista').property('count')==1);click('browserItem_'+preset_id)
            assert all(e.get('id') for e in stack());base_stack=stack();assert len({e['id'] for e in base_stack})==2
            exported=root/'Look á #31%.pvs.json';dialog=item('presetExportDialog');dialog.setProperty('selectedFile',QUrl.fromLocalFile(str(exported)));assert QMetaObject.invokeMethod(dialog,'accepted')
            assert exported.is_file();shared_sha=sha(exported);expected_preset=suite.get_preset(preset_id)['documento']
            assert json.loads(exported.read_bytes())==expected_preset
            assert timeline.deletePreset(preset_id)
            imported=item('presetImportDialog');imported.setProperty('selectedFile',QUrl.fromLocalFile(str(exported)));assert QMetaObject.invokeMethod(imported,'accepted')
            assert suite.get_preset(preset_id)['documento']==expected_preset
            pristine=suite.get_project(pid);negative=[]
            for label,data in [('invalid-json',b'{bad'),('future',json.dumps({**expected_preset,'pvsPreset':999}).encode()),('invalid-utf8',b'\xff\xfe')]:
                bad=root/(label+'.pvs.json');bad.write_bytes(data);evaluate(window,'lastError=""')
                imported.setProperty('selectedFile',QUrl.fromLocalFile(str(bad)));assert QMetaObject.invokeMethod(imported,'accepted')
                error=str(window.property('lastError'));assert error and suite.get_project(pid)==pristine
                assert suite.get_preset(preset_id)['documento']==expected_preset;negative.append(dict(case=label,error=error))
            partial={**expected_preset,'id':'partial-import','label':'Com ressalvas','campos':{'effects':[*expected_preset['campos']['effects'],{'type':'future-unknown'}]}}
            partial_path=root/'Parcial á.pvs.json';partial_path.write_text(json.dumps(partial),encoding='utf-8')
            imported.setProperty('selectedFile',QUrl.fromLocalFile(str(partial_path)));assert QMetaObject.invokeMethod(imported,'accepted')
            assert 'ressalvas' in str(item('browserAviso').property('text'))
            warning=str(item('browserAviso').property('text'))
            corrupt=suite.presets_root/'corrupt.pvs.json';corrupt.write_text('{bad',encoding='utf-8');timeline.timelineChanged.emit()
            assert 'corrupt.pvs.json' in str(item('browserInvalidPresets').property('text'))
            assert timeline.applyPresetToClip(cid,preset_id,'acrescentar');expanded=stack();assert len({e['id'] for e in expanded})==4
            evaluate(window,'abaFerramentas=0');click('efeitoLiga_'+expanded[-1]['id']);assert stack()[-1]['enabled'] is False and stack()[:-1]==expanded[:-1]
            click('efeitoRemove_'+expanded[-1]['id']);assert len(stack())==3
            for _ in range(3):assert timeline.undoLast()['ok']
            assert stack()==base_stack
            # Reorder and preset rejection must preserve the model and its history.
            assert timeline.addRegistryEffect(cid,'reverse');invalid_before=suite.get_project(pid)
            assert not timeline.moveEffect(cid,stack()[-1]['id'],-1) and suite.get_project(pid)==invalid_before
            assert not timeline.applyPresetToClip(cid,preset_id,'acrescentar') and suite.get_project(pid)==invalid_before
            assert timeline.undoLast()['ok'] and stack()==base_stack
            progress('media');preview._debounce.setInterval(20);files={};states=[]
            def psnr(path,reference,label):
                r=subprocess.run([ff,'-v','info','-i',str(path),'-i',str(reference),'-lavfi','[0:v]settb=AVTB,setpts=N/(30*TB)[a];[1:v]settb=AVTB,setpts=N/(30*TB)[b];[a][b]psnr','-an','-f','null','-'],capture_output=True,timeout=35,creationflags=subprocess.CREATE_NO_WINDOW);assert r.returncode==0
                log=r.stderr.decode('utf-8',errors='replace');(root/(label+'-psnr.log')).write_text(log,encoding='utf-8')
                return float(re.findall(r'average:([0-9.]+)',log)[-1])
            def capture(label,filters):
                player.refreshPreview();until(lambda:preview.state in ('ready','error'));assert preview.state=='ready',preview.message
                until(lambda:player.composedActive and player._composed_meta.get('sourceKey')==preview._identity and preview._revision==suite.get_project(pid)['revision'])
                player.seekSequence(.5);sink=player._player.videoSink();until(lambda:sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-500000)<1000 and not player._preroll)
                pre=root/(label+'-preview.mp4');shutil.copy2(preview._path,pre)
                job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/(label+'-export'))))
                until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'));assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                export=next((root/(label+'-export')).glob('*.mp4'));reference=root/(label+'-reference.mkv')
                cmd([ff,'-v','error','-i',str(source),'-vf',filters+',format=yuv420p','-an','-c:v','ffv1',str(reference)])
                scores=[]
                for kind,path in [('preview',pre),('export',export)]:
                    info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video');assert (v['width'],v['height'],int(v['nb_frames']))==(854,480,60)
                    cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-']);score=psnr(path,reference,label+'-'+kind);assert score>35,score;scores.append(score)
                    pcm=np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')[12000:60000]
                    hz=float(np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(abs(np.fft.rfft(pcm)))]);gain=float(np.sqrt(np.mean(pcm**2))/(.125/2**.5));assert abs(hz-440)<2 and abs(gain-1)<.05
                    files[label+'-'+kind]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,psnr=score,audioHz=hz,audioGain=gain)
                reference_info=json.loads(cmd([probe,'-v','error','-select_streams','v:0','-count_frames','-show_entries','stream=nb_read_frames,r_frame_rate','-of','json',str(reference)]))
                assert reference_info['streams'][0]['nb_read_frames']=='60' and reference_info['streams'][0]['r_frame_rate']=='30/1'
                files[label+'-reference']=dict(path=str(reference),sha256=sha(reference),ffprobe=reference_info,fullDecode=True,scope='Independent direct source + explicit FFmpeg filters, lossless FFV1 reference')
                states.append(dict(name=label,effects=stack(),sourceKey=preview._identity,psnr=scores,sinkPts=sink.videoFrame().startTime()/1e6))
                return pre,reference
            a_path,a_ref=capture('pixel-then-blur','pixelize=w=32:h=32,gblur=sigma=3')
            click('efeitoDesce_'+stack()[0]['id']);assert [e['type'] for e in stack()]==['gaussian_blur','pixelate']
            b_path,b_ref=capture('blur-then-pixel','gblur=sigma=3,pixelize=w=32:h=32')
            wrong=psnr(a_path,b_ref,'wrong-order');assert wrong<files['pixel-then-blur-preview']['psnr']-2
            click('efeitoLiga_'+stack()[1]['id']);assert stack()[1]['enabled'] is False
            capture('disabled-pixel','gblur=sigma=3')
            assert not warnings,warnings
            assert sha(source)==source_sha and sha(exported)==shared_sha
            result.update(ok=True,effectsUiVerified=True,presetsShareVerified=True,parameterScopesVerified=True,historyAndIdentityVerified=True,renderOrderVerified=True,
                projectId=pid,presetId=preset_id,expectedClips=suite.get_project(pid)['clips'],expectedPreset=expected_preset,sharedPreset=dict(path=str(exported),sha256=shared_sha),negativeImportCases=negative,partialImportWarning=warning,
                source=dict(path=str(source),sha256=source_sha),files=files,states=states,wrongOrderPsnr=wrong,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=str(window.property('lastError')))
        finally:media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result,ensure_ascii=True));return 0 if result['ok'] else 1
