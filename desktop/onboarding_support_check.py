"""One private, silent journey through the flattened composition copies and render."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import traceback


def run(data_dir):
    try:
        return _run(data_dir)
    except Exception as exc:
        traceback.print_exc()
        print(json.dumps({'ok': False, 'mode': 'onboarding-support-check', 'error': str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE'] = 'Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from editor_suite import RenderCreate, AssistantCreate, EditorSuiteError
    root = Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True, exist_ok=True)
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    from desktop.window import run_desktop
    started = time.monotonic()
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    result = dict(ok=False, mode='onboarding-support-check', screenInputsUsed=False,
                  microphoneUsed=False, audioPlayed=False, physicalDragApproved=False)
    original_volume = QAudioOutput.setVolume

    def silent(output, _value):
        original_volume(output, 0)
    QAudioOutput.setVolume = silent

    def command(args):
        return subprocess.run(args, check=True, capture_output=True, timeout=40,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def ready(suite, engine, app):
        import numpy as np
        window = engine.rootObjects()[0]
        ctx = engine.rootContext()
        projects = ctx.contextProperty('projectController')
        media = ctx.contextProperty('mediaController')
        timeline = ctx.contextProperty('timelineController')
        player = ctx.contextProperty('playerController')
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))

        def evaluate(code):
            expression = QQmlExpression(QQmlEngine.contextForObject(window), window, code)
            value = expression.evaluate()
            assert not expression.hasError(), expression.error().toString()
            return value[0] if isinstance(value, tuple) else value

        def until(predicate):
            deadline = min(started + 180, time.monotonic() + 30)
            while time.monotonic() < deadline:
                if predicate():
                    return
                QCoreApplication.processEvents()
                time.sleep(.004)
            assert predicate(), 'Condição não chegou no prazo'

        def item(name):
            direct = window.findChild(QObject, name)
            if direct is not None:
                return direct
            def walk(node):
                if node.objectName() == name:
                    return node
                for child in getattr(node, 'childItems', lambda: [])():
                    found = walk(child)
                    if found is not None:
                        return found
                return None
            found = walk(window.contentItem())
            assert found is not None, name
            return found

        def digest(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        try:
            evaluate('abaMonitor=0')
            for name in ['sourceMediaPlayer', 'multicamMediaPlayer']:
                audio = window.findChild(QObject, name).property('audioOutput')
                audio.setProperty('volume', 0.0)
                audio.setProperty('muted', True)
                assert audio.property('volume') == 0
            from app.log_safety import register_secret
            from app.logging_setup import log_exception, log_dir_for
            from desktop.controllers.project_controller import ProjectController
            from PySide6.QtCore import QUrl
            import zipfile
            settings=ctx.contextProperty('settingsController')
            appctl=ctx.contextProperty('appController')
            wizard=window.findChild(QObject,'setupWizard')
            assert wizard is not None
            # This new profile has no config; the opened signal chooses manual editing
            # before the deferred local-provider probe can run.
            until(lambda:settings.isConfigured())
            assert settings.currentSettings()['ai']['mode']=='none'
            assert json.loads((root/'config.json').read_bytes())['initialized']
            assert not http_calls,http_calls
            no_ai_network_calls=len(http_calls)
            until(lambda:appctl.mediaDependencies.get('checked'))
            assert appctl.mediaDependencies['ready']
            actual_tools=appctl.mediaDependencies
            formats=[]
            for orientation,resolution,custom,fps,expected in [
                (0,0,None,'30',(1920,1080,30)),
                (1,0,None,'25',(1080,1920,25)),
                (2,4,(1440,1440),'29,97',(1440,1440,29.97))]:
                evaluate('modoProjeto="novo"')
                item('newProjectName').setProperty('text','Projeto '+str(orientation)+' á')
                item('newProjectFormat').setProperty('currentIndex',orientation)
                item('newProjectResolution').setProperty('currentIndex',resolution)
                evaluate('aplicarFormatoProjeto()')
                if custom:
                    item('newProjectWidth').setProperty('text',str(custom[0]))
                    item('newProjectHeight').setProperty('text',str(custom[1]))
                item('newProjectFps').setProperty('text',fps)
                assert QMetaObject.invokeMethod(item('confirmProject'),'clicked')
                pid=projects.currentProjectId
                assert pid and evaluate('modoProjeto')==''
                expected_settings=dict(zip(('width','height','fps'),expected,strict=True))
                assert all(suite.get_project(pid)['settings'][k]==v for k,v in expected_settings.items())
                fresh=ProjectController(suite)
                assert fresh.openProject(pid)
                assert all(fresh.getProject(pid)['settings'][k]==v for k,v in expected_settings.items())
                fresh.shutdown()
                formats.append(dict(projectId=pid,settings=expected_settings,reopened=True))
            assert not item('copilotPrompt').property('enabled') and not item('copilotSend').property('enabled')
            copilot=ctx.contextProperty('copilotController')
            disabled_pid=projects.currentProjectId
            disabled_before=suite._project_path(disabled_pid).read_bytes()
            for autonomy in ('assistido','autonomo'):
                assert copilot.setAutonomy(autonomy)
                assert not copilot.sendInstruction('aumentar volume')
                assert not copilot.busy and not copilot.messages
            copilot.setAutonomy('assistido')
            disabled_spec=AssistantCreate(expectedRevision=suite.get_project(disabled_pid)['revision'],instruction='editar')
            for operation in (suite.start_assistant,suite.assist):
                try:
                    operation(disabled_pid,disabled_spec)
                except EditorSuiteError as exc:
                    assert exc.code=='AI_DISABLED'
                else:
                    raise AssertionError('No-AI API accepted work')
            assert not suite.list_jobs(disabled_pid) and suite._project_path(disabled_pid).read_bytes()==disabled_before
            evaluate('lastError=""')
            original_id=formats[0]['projectId']
            original_tools=(suite.ffmpeg,suite.ffprobe)
            suite.ffmpeg=str(root/'absent-ffmpeg.exe');suite.ffprobe=str(root/'absent-ffprobe.exe')
            assert appctl.refreshMediaDependencies()
            until(lambda:appctl.mediaDependencies['checked'])
            missing=appctl.mediaDependencies
            assert not missing['ready'] and all(row['status']=='missing' for row in missing['items'])
            assert item('mediaDependenciesBanner').property('visible')
            assert QMetaObject.invokeMethod(item('showMediaDependencies'),'clicked')
            dependency_dialog=window.findChild(QObject,'mediaDependenciesDialog')
            assert dependency_dialog.property('visible')
            assert QMetaObject.invokeMethod(item('closeMediaDependencies'),'clicked')
            assert projects.openProject(original_id)
            evaluate('settingsDialog.open()')
            assert window.findChild(QObject,'settingsDialog').property('visible')
            evaluate('settingsDialog.close()')
            suite.ffmpeg,suite.ffprobe=original_tools
            assert appctl.refreshMediaDependencies()
            until(lambda:appctl.mediaDependencies['checked'])
            assert appctl.mediaDependencies['ready']
            video=root/'Fonte manual á.mkv'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=320x240:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2',
                '-c:v','ffv1','-c:a','pcm_s16le',str(video)])
            originals={str(video):digest(video)}
            aid=suite.add_local_file(original_id,video)['assetId']
            assert timeline.addClipFromAsset('video',aid,0)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            before=suite.get_project(original_id)
            original_media=suite._asset_local_path(before,aid)
            originals[str(original_media)]=digest(original_media)
            assert QMetaObject.invokeMethod(item('btnDuplicarProjeto'),'clicked')
            item('duplicateProjectName').setProperty('text','Cópia independente á')
            assert QMetaObject.invokeMethod(item('confirmDuplicateProject'),'clicked')
            until(lambda:not projects.duplicationActive and projects.currentProjectId!=original_id)
            copy_id=projects.currentProjectId
            copied=suite.get_project(copy_id)
            copied_media=suite._asset_local_path(copied,aid)
            assert copied_media!=original_media and digest(copied_media)==digest(original_media)
            assert copied['clips']==before['clips'] and copied['settings']==before['settings']
            evaluate('modoProjeto="renomear"')
            item('newProjectName').setProperty('text','Renomeado ç')
            assert QMetaObject.invokeMethod(item('confirmProject'),'clicked')
            assert suite.get_project(copy_id)['name']=='Renomeado ç'
            assert next(r for r in projects.recentProjects if r['projectId']==copy_id)['name']=='Renomeado ç'
            kept=suite._project_path(copy_id).read_bytes()
            evaluate('deleteProjectDialog.request('+json.dumps(copy_id)+',"Renomeado ç")')
            assert not evaluate('deleteProjectDialog.confirmDelete()')
            item('confirmarExclusaoCampo').setProperty('text','nome incorreto')
            assert not item('confirmarExclusaoProjeto').property('enabled')
            assert not evaluate('deleteProjectDialog.confirmDelete()')
            assert QMetaObject.invokeMethod(item('cancelarExclusaoProjeto'),'clicked')
            assert suite._project_path(copy_id).read_bytes()==kept and copied_media.is_file()
            evaluate('deleteProjectDialog.request('+json.dumps(copy_id)+',"Renomeado ç")')
            item('confirmarExclusaoCampo').setProperty('text','Renomeado ç')
            assert item('confirmarExclusaoProjeto').property('enabled')
            assert QMetaObject.invokeMethod(item('confirmarExclusaoProjeto'),'clicked')
            assert not suite._project_dir(copy_id).exists() and original_media.is_file()
            assert all(r['projectId']!=copy_id for r in projects.recentProjects)
            assert projects.openProject(original_id)
            assert suite.get_project(original_id)['clips']==before['clips']
            # A deliberately unreachable provider must not prevent a manual edit.
            before_probe=len(http_calls)
            assert settings.saveAi('local','local-openai','http://127.0.0.1:1/v1','','unavailable-model')
            probe_errors=[]
            settings.errorOccurred.connect(probe_errors.append)
            try:
                assert settings.listModels('local-openai','http://127.0.0.1:1/v1','')==[]
            finally:
                settings.errorOccurred.disconnect(probe_errors.append)
            from providers import build_provider, ProviderError
            import config
            try:
                build_provider(config.load_config().ai).chat([{'role':'user','content':'offline QA'}],timeout=1)
            except ProviderError as exc:
                assert exc.code=='OFFLINE',exc.code
                probe_errors.append(str(exc))
            else:
                raise AssertionError('The private offline guard was bypassed')
            unavailable_calls=http_calls[before_probe:]
            assert unavailable_calls and probe_errors
            original_clip=suite.get_project(original_id)['clips'][0]
            before_index=timeline.historyIndex
            assert timeline.setClipVolume(original_clip['clipId'],.5)
            assert timeline.historyIndex==before_index+1 and suite.get_project(original_id)['clips'][0]['volume']==.5
            assert timeline.undoLast()['ok'] and suite.get_project(original_id)['clips'][0]['volume']==original_clip['volume']
            until(lambda:not suite._model_cache['refreshing'])
            unavailable_calls=http_calls[before_probe:]
            assert settings.saveAi('none','ollama','','','')
            evaluate('lastError=""')
            from editor_core.edit_commands import SetClipFieldsCommand
            unchanged=suite._project_path(original_id).read_bytes();history_index=timeline.historyIndex
            assert not timeline._execute(SetClipFieldsCommand(clip_id='missing-clip-123',fields={'volume':.5}))
            assert suite._project_path(original_id).read_bytes()==unchanged and timeline.historyIndex==history_index
            evaluate('lastError=""')
            secret='opaque-onboarding-sentinel-123'
            register_secret(secret)
            try:
                raise RuntimeError('provider failed Authorization: Bearer bearer-onboarding-sentinel api_key=api-onboarding-sentinel '+secret)
            except RuntimeError as exc:
                log_exception('copilot','proposal-apply revision='+str(before['revision']),exc)
            legacy=log_dir_for(suite.root)/'render.log.1'
            legacy.write_text('export-start jobId=17 password="legacy-onboarding-sentinel"',encoding='utf-8')
            archive=root/'Diagnóstico á.zip'
            picker=window.findChild(QObject,'diagnosticsSaveDialog')
            assert picker is not None and item('exportDiagnosticsButton').property('enabled')
            assert picker.setProperty('selectedFile',QUrl.fromLocalFile(str(archive)))
            assert QMetaObject.invokeMethod(picker,'accepted')
            assert archive.is_file()
            with zipfile.ZipFile(archive) as zipped:
                names=zipped.namelist()
                assert set(names)=={'manifest.json','logs/pvs.log','logs/render.log','logs/copilot.log','logs/render.log.1'}
                payload=b'\n'.join(zipped.read(name) for name in names).decode('utf-8')
                assert all(value not in payload for value in [secret,'bearer-onboarding-sentinel','api-onboarding-sentinel','legacy-onboarding-sentinel'])
                assert 'proposal-apply revision=' in payload and 'jobId=17' in payload
                assert 'operation=SetClipFieldsCommand' in payload and 'project='+original_id in payload
                manifest=json.loads(zipped.read('manifest.json'))
                assert manifest['metadata']['project']['projectId']==original_id
            archive_before=digest(archive)
            rejected=appctl.exportDiagnostics(str(archive))
            assert not rejected['ok'] and digest(archive)==archive_before
            evaluate('abaMonitor=0;irParaTempo(1)')
            player.preview._debounce.setInterval(20);player.refreshPreview()
            until(lambda:player.preview.state in ('ready','error'))
            assert player.preview.state=='ready',player.preview.message
            until(lambda:player.composedActive and player.preview._revision==suite.get_project(original_id)['revision'])
            sink=item('programVideoOutput').property('videoSink')
            assert player._player.videoSink()==sink
            def red_frame():
                frame=sink.videoFrame();picture=frame.toImage()
                if picture.isNull():return False
                pixel=picture.pixelColor(picture.width()//2,picture.height()//2)
                return pixel.red()>230 and pixel.green()<25 and abs(frame.startTime()/1e6-1)<.04
            until(red_frame)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(original_id,RenderCreate(expectedRevision=suite.get_project(original_id)['revision'],
                encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'));files={}
            for label,path in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(path)]))
                v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
                assert v['codec_name']=='h264' and a['codec_name']=='aac' and int(v['nb_frames'])==60 and abs(float(v['duration'])-2)<.01
                if label=='export':assert (v['width'],v['height'])==(854,480)
                rgb=np.frombuffer(command([ff,'-v','error','-i',str(path),'-vf','crop=iw/2:ih/2:iw/4:ih/4,scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
                assert len(rgb)==60 and (rgb[:,0]>230).all() and (rgb[:,1:]<25).all()
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')[24000:72000]
                hz=float(np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(abs(np.fft.rfft(pcm)))])
                gain=float(np.sqrt(np.mean(pcm**2))/(.125/2**.5))
                assert abs(hz-440)<2 and abs(gain-1)<.04,(label,hz,gain)
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]=dict(path=str(path),sha256=digest(path),frames=60,duration=2,audioHz=hz,audioGain=gain,redFrames=60,fullDecode=True,ffprobe=info)
            assert all(digest(Path(p))==value for p,value in originals.items())
            assert len(http_calls)==len(unavailable_calls),http_calls
            assert all(j['kind'] in ('preview','render') for j in suite.list_jobs(original_id,limit=200))
            result.update(ok=True,formats=formats,noAiVerified=True,noAiDispatchRefused=True,projectManagementVerified=True,
                dependenciesVerified=True,supportBundleVerified=True,actualTools=actual_tools,missingTools=missing,
                diagnostics=dict(path=str(archive),sha256=digest(archive),manifest=manifest,files=names,existingRefused=True),
                copiedProject=dict(projectId=copy_id,independentMedia=True,renamed=True,invalidConfirmationRefused=True,cancelPreserved=True,deletedAfterExactName=True),
                files=files,effectiveSinkPts=sink.videoFrame().startTime()/1e6,sourceOriginalsUnchanged=originals,
                pythonNetworkCalls=http_calls,noAiNetworkCalls=no_ai_network_calls,
                unavailableProviderVerified=True,deliberateUnavailableProviderCalls=unavailable_calls,unavailableProviderErrors=probe_errors,physicalFilePickerApproved=False)
            assert not warnings, warnings
            assert all(digest(Path(p)) == value for p, value in originals.items())
        except Exception as exc:
            result.update(error=str(exc), traceback=traceback.format_exc(), qmlWarnings=warnings, appError=evaluate('lastError'),previewState=player.preview.state,previewMessage=player.preview.message,previewManaged=player.preview.managed,previewRevision=player.preview._revision,projectRevision=None)
        finally:
            media.shutdown()
            ctx.contextProperty('multicamController').shutdown()
            player.pauseSequence()
            window.close()
            app.quit()
    import socket
    http_calls=[]
    original_connect=socket.socket.connect
    def no_connect(self,address):
        http_calls.append(str(address))
        raise OSError('Network disabled in this private no-AI journey')
    socket.socket.connect=no_connect
    original_ready=ready
    def choose_manual(suite,engine,app):
        window=engine.rootObjects()[0]
        wizard=window.findChild(QObject,'setupWizard')
        def save_none():
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,"setupWizard.setMode('none')")
            expression.evaluate();assert not expression.hasError()
            assert QMetaObject.invokeMethod(window.findChild(QObject,'setupSaveButton'),'clicked')
        if wizard.property('opened'):
            save_none()
        else:
            wizard.opened.connect(save_none)
        original_ready(suite,engine,app)
    try:
        code = run_desktop(root / 'data', on_ready=choose_manual)
    finally:
        QAudioOutput.setVolume = original_volume
        socket.socket.connect=original_connect
    result.update(exitCode=code, seconds=time.monotonic() - started)
    (root / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result['ok'] else 1
