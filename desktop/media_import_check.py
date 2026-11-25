"""Project-bound import, real media metadata and file-backed proxy state."""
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
    try:return _run(data_dir)
    except Exception as exc:
        traceback.print_exc()
        print(json.dumps({'ok':False,'mode':'media-import-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject, QUrl, QThread
    from PySide6.QtGui import QImage,QColor
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, RenderCreate
    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'media-import-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    def silent(output,_value):original_volume(output,0)
    QAudioOutput.setVolume=silent
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        import numpy as np
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        player=ctx.contextProperty('playerController')
        projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        multicam=ctx.contextProperty('multicamController');transport=multicam.transport
        checks=[];warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expression.evaluate();assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def pump():QCoreApplication.processEvents();time.sleep(.004)
        def until(predicate):
            deadline=min(started+180,time.monotonic()+30)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError({'position':transport.position,'busy':transport.busy,'error':multicam.lastError,'preview':player.preview.state,'checks':checks})
        def seek(point):
            assert transport.seek(point)
            until(lambda:not transport.busy and abs(transport.position-point)<.002)
        def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
        try:
            evaluate('setupWizard.close();abaMonitor=2')
            for name in ['sourceMediaPlayer','multicamMediaPlayer']:
                audio=window.findChild(QObject,name).property('audioOutput')
                audio.setProperty('volume',0.0);audio.setProperty('muted',True)
                assert audio.property('volume')==0
            def visual(name):
                pending=[window.contentItem()]
                while pending:
                    obj=pending.pop()
                    if obj.objectName()==name:return obj
                    pending.extend(obj.childItems())
                return None
            pid=suite.create_project(ProjectCreate(name='Importação e metadados',width=854,height=480,fps=30))['projectId']
            assert projects.openProject(pid)
            external=root/'Pasta externa ação # 100% +';external.mkdir()
            video=external/'Vídeo vermelho.mkv';voice=external/'Áudio brasileiro.wav';image=external/'Imagem azul.png'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=1280x720:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2',
                '-c:v','ffv1','-c:a','pcm_s16le',str(video)])
            command([ff,'-v','error','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:a','pcm_s16le',str(voice)])
            picture=QImage(320,180,QImage.Format_RGB32);picture.fill(QColor('blue'));assert picture.save(str(image))
            source_hashes={str(p):digest(p) for p in [video,voice,image]}
            completed=[];errors=[];cancelled=[];threads=[]
            media.importFinished.connect(lambda ok,bad:completed.append([ok,bad]))
            media.errorOccurred.connect(errors.append);media.importCancelled.connect(lambda:cancelled.append(True))
            media.assetsChanged.connect(lambda:threads.append(QThread.currentThread()==media.thread()))
            picker=window.findChild(QObject,'mediaImportFileDialog');assert picker is not None and not picker.property('visible')
            urls=[QUrl.fromLocalFile(str(p)).toString() for p in [image,voice]]
            evaluate('libraryPane.importSelection('+json.dumps(urls)+')')
            until(lambda:len(completed)==1);assert completed==[[2,0]],(completed,errors)
            url=QUrl.fromLocalFile(str(video)).toString()
            assert evaluate('libraryPane.importDropped({hasUrls:true,urls:['+json.dumps(url)+']})')
            until(lambda:len(completed)==2 and not media._backfill_pending)
            assert completed==[[2,0],[1,0]] and not errors
            kinds={a['kind']:a for a in media.assets};assert set(kinds)=={'image','audio','video'}
            aid=kinds['video']['assetId']
            assert (kinds['video']['width'],kinds['video']['height'],kinds['video']['fps'])==(1280,720,30)
            assert abs(kinds['video']['duration']-2)<.02 and abs(kinds['audio']['duration']-2)<.02
            assert (kinds['image']['width'],kinds['image']['height'])==(320,180)
            text=json.loads(evaluate('JSON.stringify(mediaController.assets.map(a => ({kind:a.kind,text:libraryPane.assetMeta(a)})))'))
            assert '1280×720' in next(a['text'] for a in text if a['kind']=='video')
            assert '30.00 fps' in next(a['text'] for a in text if a['kind']=='video')
            media.library.query=video.name
            suite.create_proxy(pid,aid,'540p');media.refresh()
            state=lambda:next(a for a in media.assets if a['assetId']==aid)
            until(lambda:visual('assetProxyState_'+aid) is not None)
            assert state()['hasProxy'] and state()['proxyState']=='active'
            active_text=visual('assetProxyState_'+aid).property('text')
            assert '540p' in active_text
            suite.set_proxy_settings(pid,{'expectedRevision':suite.get_project(pid)['revision'],'proxyEnabled':False});media.refresh()
            until(lambda:'desligado' in visual('assetProxyState_'+aid).property('text'))
            assert state()['proxyState']=='disabled' and state()['hasProxy']
            proxy_asset=next(a for a in suite.get_project(pid)['assets'] if a['assetId']==aid)
            proxy_file=suite._project_dir(pid)/proxy_asset['proxyPath'];assert proxy_file.is_relative_to(root)
            proxy_file.unlink();before_refresh=suite._project_path(pid).read_bytes();media.refresh()
            until(lambda:visual('assetProxyState_'+aid).property('text')=='Proxy ausente')
            assert state()['proxyState']=='missing' and not state()['hasProxy']
            assert suite._project_path(pid).read_bytes()==before_refresh
            suite.set_proxy_settings(pid,{'expectedRevision':suite.get_project(pid)['revision'],'proxyEnabled':True});media.refresh()
            assert media.playablePath(aid)==str(suite.asset_path(pid,aid)[0])
            checks.append({'selectionCallback':True,'dropHandler':True,'nativePickerOrOSDropApproved':False,
                'metadata':kinds,'metadataLabels':text,'proxyStates':['active','disabled','missing'],
                'missingProxyFallsBackToOriginal':True,'refreshDidNotWrite':True})
            origin=projects.createProject('Origem cancelada');other=projects.createProject('Destino intacto')
            assert projects.openProject(origin)
            untouched=suite._project_path(other).read_bytes()
            def switch(_total):assert projects.openProject(other)
            media.importStarted.connect(switch)
            try:
                evaluate('libraryPane.importSelection(['+json.dumps(url)+'])')
                until(lambda:len(completed)==3)
            finally:media.importStarted.disconnect(switch)
            assert projects.currentProjectId==other and suite._project_path(other).read_bytes()==untouched
            assert not suite.get_project(origin)['assets'] and not suite.get_project(other)['assets']
            assert completed[-1]==[0,0] and cancelled and all(threads)
            assert projects.openProject(pid);media.library.query=video.name
            until(lambda:visual('mediaAddToTimeline_'+aid) is not None)
            assert QMetaObject.invokeMethod(visual('mediaAddToTimeline_'+aid),'clicked')
            assert len(suite.get_project(pid)['clips'])==1
            checks.append({'projectSwitchCanceled':True,'targetOriginalBytesUnchanged':True,
                'noFilesInWrongProject':True,'ownerThreadUpdates':True,'addButton':True})
            path=video
            evaluate('abaMonitor=0');player.preview._debounce.setInterval(20);player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'));files={}
            reference=np.frombuffer(command([ff,'-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
            reference_rms=float(np.sqrt(np.mean(reference[12000:72000]**2)))
            for label,file in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(file)]))
                v=next(s for s in info['streams'] if s['codec_type']=='video')
                assert v['codec_name']=='h264' and int(v['nb_frames'])==60 and abs(float(v['duration'])-2)<.01
                if label=='export':assert (v['width'],v['height'])==(854,480)
                rgb=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vf','scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
                red=(rgb[:,0]>200)&(rgb[:,2]<30);blue=(rgb[:,2]>200)&(rgb[:,0]<30)
                assert len(rgb)==60 and np.all(red) and not np.any(blue)
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                middle=pcm[12000:60000];freq=np.fft.rfftfreq(len(middle),1/48000);spectrum=abs(np.fft.rfft(middle))
                hz=float(freq[np.argmax(spectrum)]);ratio=float(np.sqrt(np.mean(middle**2)))/reference_rms
                assert abs(hz-440)<2 and abs(ratio-1)<.02,(label,hz,ratio)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':digest(file),'frames':60,'duration':2,'redFrames':int(red.sum()),'blueFrames':int(blue.sum()),'audioHz':hz,'gain':ratio,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            assert all(digest(Path(p))==d for p,d in source_hashes.items())
            result.update(importContextVerified=True,metadataVerified=True,proxyStateVerified=True,sourceOriginalsUnchanged=source_hashes,ok=True,checks=checks,files=files,qmlWarnings=warnings,settingsPersisted=True,sourceAudioHz=440,physicalApproved=False)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,qmlWarnings=warnings)
        finally:
            multicam.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
