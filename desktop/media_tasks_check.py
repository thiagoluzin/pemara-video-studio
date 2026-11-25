"""Real preview/proxy cancel, retry, cache integrity and export journey."""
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
        print(json.dumps({'ok':False,'mode':'media-tasks-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject, QThread
    from PySide6.QtGui import QImage
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate
    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'media-tasks-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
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
            from engines.media import process as runner
            original_run=runner.run_media_process;owned=[];states=[];threads=[];errors=[]
            tasks=media.tasks
            tasks.changed.connect(lambda:(states.append([tasks.status,tasks.progress,tasks.message]),threads.append(QThread.currentThread()==tasks.thread())))
            media.errorOccurred.connect(errors.append)
            pid=suite.create_project(ProjectCreate(name='Prévias e proxies',width=854,height=480,fps=30))['projectId']
            path=root/'Câmera HD original.mkv'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=1920x1080:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2',
                '-c:v','ffv1','-c:a','pcm_s16le',str(path)])
            source_hashes={str(path):digest(path)}
            aid=suite.add_local_file(pid,path)['assetId']
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=2,volume=.25))
            clips=suite.get_project(pid)['clips']
            assert projects.openProject(pid)
            until(lambda:not tasks.active and not media._backfill_pending)
            assert tasks.status=='completed'
            thumb=suite.asset_preview_file(pid,aid,'thumb');wave=suite.asset_preview_file(pid,aid,'wave')
            assert thumb and wave and QImage(str(thumb)).width()==320
            color=QImage(str(thumb)).pixelColor(100,50);assert color.red()>200 and color.blue()<30
            peaks=json.loads(wave.read_bytes())['peaks'];assert peaks and max(peaks)>0
            thumb_hash=digest(thumb);wave_hash=digest(wave)
            assert media.createProxyWithPreset(aid,'540p')
            until(lambda:not tasks.active);assert tasks.status=='completed' and tasks.progress==100
            old,_=suite.proxy_path(pid,aid);old_hash=digest(old)
            before=suite._project_path(pid).read_bytes()
            def slow(cmd,**kwargs):
                if '-c:v' in cmd:
                    kwargs['process_started']=owned.append;cmd=[cmd[0],'-re',*cmd[1:]]
                return original_run(cmd,**kwargs)
            runner.run_media_process=slow
            try:
                assert media.createProxyWithPreset(aid,'720p')
                until(lambda:bool(owned))
                assert QMetaObject.invokeMethod(visual('mediaTaskCancel'),'clicked')
                until(lambda:not tasks.active)
                assert tasks.status=='canceled' and tasks.canRetry and all(p.poll() is not None for p in owned)
            finally:runner.run_media_process=original_run
            assert suite._project_path(pid).read_bytes()==before and suite.proxy_path(pid,aid)[0]==old
            assert digest(old)==old_hash and digest(thumb)==thumb_hash and digest(wave)==wave_hash
            assert QMetaObject.invokeMethod(visual('mediaTaskRetry'),'clicked')
            until(lambda:not tasks.active)
            assert tasks.status=='completed' and tasks.progress==100
            current,_=suite.proxy_path(pid,aid)
            assert current!=old and current.is_file() and digest(old)==old_hash
            probe_data=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(current)]))
            assert next(x for x in probe_data['streams'] if x['codec_type']=='video')['height']==720
            command([ff,'-v','error','-xerror','-i',str(current),'-f','null','-'])
            checks.append({'automaticThumbnailWaveform':True,'thumbnail':str(thumb),'thumbnailSha256':thumb_hash,
                'waveform':str(wave),'waveformInitialSha256':wave_hash,'wavePeaks':len(peaks),
                'cancelButton':True,'retryButton':True,'ownedEncoderExitCodes':[p.poll() for p in owned],
                'oldProxy':str(old),'oldProxySha256':old_hash,'newProxy':str(current),'newProxySha256':digest(current),
                'proxyHeight':720,'proxyDecode':True,'cancelKeptProjectBytes':True})
            assert wave.is_relative_to(root);wave.unlink()
            valid_ffmpeg=suite.ffmpeg;suite.ffmpeg=str(root/'missing-ffmpeg.exe')
            try:
                assert tasks.startPreviews(aid)
                until(lambda:not tasks.active)
                assert tasks.status=='failed' and tasks.canRetry and digest(thumb)==thumb_hash
            finally:suite.ffmpeg=valid_ffmpeg
            assert QMetaObject.invokeMethod(visual('mediaTaskRetry'),'clicked')
            until(lambda:not tasks.active)
            assert tasks.status=='completed' and tasks.progress==100 and wave.is_file()
            assert digest(thumb)==thumb_hash and json.loads(wave.read_bytes())['peaks']
            assert suite.get_project(pid)['clips']==clips and all(threads)
            assert len(errors)==1 and 'PREVIEW_FAILED' in errors[0],errors
            checks.append({'previewFailureReported':True,'previewRetry':True,'thumbnailKept':True,
                'recoveredWaveformSha256':digest(wave),'clipsUnchanged':True,'ownerThreadUpdates':True,
                'states':states,'expectedErrors':errors})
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
                assert abs(hz-440)<2 and abs(ratio-.25)<.02,(label,hz,ratio)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':digest(file),'frames':60,'duration':2,'redFrames':int(red.sum()),'blueFrames':int(blue.sum()),'audioHz':hz,'gain':ratio,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            assert all(digest(Path(p))==d for p,d in source_hashes.items())
            result.update(mediaTasksVerified=True,cancelReaped=True,retryVerified=True,sourceOriginalsUnchanged=source_hashes,ok=True,checks=checks,files=files,qmlWarnings=warnings,settingsPersisted=True,sourceAudioHz=440,physicalApproved=False)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,qmlWarnings=warnings)
        finally:
            multicam.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
