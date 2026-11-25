"""Relink real moved media while retaining cuts, effects, source frame and audio."""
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
        print(json.dumps({'ok':False,'mode':'media-relink-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject, QUrl
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate, ClipEffect
    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'media-relink-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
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
            timeline=ctx.contextProperty('timelineController')
            pid=suite.create_project(ProjectCreate(name='Religação com efeitos',width=854,height=480,fps=30))['projectId']
            original=root/'Original vermelho.mkv';replacement=root/'Novo azul ação # 100% +.mkv'
            for file,color,fps,hz in [(original,'red',10,440),(replacement,'blue',20,880)]:
                command([ff,'-v','error','-f','lavfi','-i',f'color={color}:s=320x240:r={fps}:d=4',
                    '-f','lavfi','-i',f'sine=frequency={hz}:sample_rate=48000:duration=4',
                    '-c:v','ffv1','-c:a','pcm_s16le',str(file)])
            source_hashes={str(p):digest(p) for p in [original,replacement]}
            aid=suite.add_local_file(pid,original)['assetId']
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,
                sourceStart=1,sourceEnd=3,speed=1.25,volume=.4,audioStream=0,
                effects=[ClipEffect(type='brightness',value=.1,id='qa-brightness')]))
            first=suite.asset_path(pid,aid)[0];first_hash=digest(first)
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            clips=suite.get_project(pid)['clips'];timeline.selectClip(clips[0]['clipId']);timeline.setPlayhead(.5)
            selected=timeline.selectedClipIds
            evaluate('abaMonitor=1;sourceMonitor.openAsset('+json.dumps(aid)+')')
            until(lambda:evaluate('sourceMonitor.canMark'))
            assert media.sourceTransport.seek(1)
            until(lambda:media.sourceTransport.frameReady and abs(media.sourceTransport.position-1)<.002)
            dialog=window.findChild(QObject,'mediaRelinkFileDialog');assert dialog is not None and not dialog.property('visible')
            def accept(file):
                evaluate('libraryPane.relinkAssetId='+json.dumps(aid)+';libraryPane.relinkProjectId='+json.dumps(pid))
                assert dialog.setProperty('selectedFile',QUrl.fromLocalFile(str(file)))
                assert QMetaObject.invokeMethod(dialog,'accepted')
                until(lambda:not media.relink.busy)
            accept(replacement)
            assert media.relink.progress==100,media.relink.message
            until(lambda:not media._backfill_pending and not media.tasks.active)
            assert timeline.revision==suite.get_project(pid)['revision']
            assert suite.get_project(pid)['clips']==clips and timeline.selectedClipIds==selected and abs(timeline.playhead-.5)<.002
            assert digest(first)==first_hash
            until(lambda:evaluate('sourceMonitor.pendingReload===null') and media.sourceTransport.frameReady and abs(media.sourceTransport.position-1)<.002)
            sink=window.findChild(QObject,'sourceVideoOutput').property('videoSink')
            frame=sink.videoFrame().toImage();assert not frame.isNull()
            pixel=frame.pixelColor(frame.width()//2,frame.height()//2);assert pixel.blue()>200 and pixel.red()<30
            current=suite.asset_path(pid,aid)[0];current_hash=digest(current)
            corrupt=root/'Arquivo corrompido.mkv';corrupt.write_bytes(b'private corrupt media')
            before=suite._project_path(pid).read_bytes();accept(corrupt)
            assert 'INVALID_MEDIA' in media.relink.message
            assert suite._project_path(pid).read_bytes()==before and digest(current)==current_hash
            assert timeline.revision==suite.get_project(pid)['revision']
            assert suite.get_project(pid)['clips']==clips and timeline.selectedClipIds==selected
            # Move only a generated private project copy, after releasing its decoder.
            evaluate('sourceMonitor.openAsset("")');player.pauseSequence()
            until(lambda:window.findChild(QObject,'sourceMediaPlayer').property('source').isEmpty())
            moved=root/'Arquivo movido ação # 100% +.mkv'
            assert current.is_relative_to(root) and moved.is_relative_to(root)
            current.replace(moved);source_hashes[str(moved)]=digest(moved)
            media.refresh();assert next(a for a in media.assets if a['assetId']==aid)['offline']
            accept(moved);assert media.relink.progress==100,media.relink.message
            until(lambda:not media._backfill_pending and not media.tasks.active)
            new=suite.asset_path(pid,aid)[0]
            assert new!=current and new.is_file() and digest(new)==digest(moved)
            assert not next(a for a in media.assets if a['assetId']==aid)['offline']
            assert timeline.revision==suite.get_project(pid)['revision']
            assert suite.get_project(pid)['clips']==clips and timeline.selectedClipIds==selected and abs(timeline.playhead-.5)<.002
            assert projects.openProject(pid);assert suite.get_project(pid)['clips']==clips
            checks.append({'pickerCallback':True,'nativePickerApproved':False,'initialSourceFrameBlueAt':1,
                'assetIdPreserved':aid,'clipsEffectsSpeedGainUnchanged':True,'selectionCursorPreserved':True,
                'originalRegisteredMedia':str(first),'originalRegisteredSha256':first_hash,
                'corruptRejectedWithoutWriting':True,'offlineDetected':True,'movedSourceRetained':str(moved),
                'newRegisteredMedia':str(new),'newRegisteredSha256':digest(new),'reopened':True})
            path=replacement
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
                assert v['codec_name']=='h264' and int(v['nb_frames'])==48 and abs(float(v['duration'])-1.6)<.01
                if label=='export':assert (v['width'],v['height'])==(854,480)
                rgb=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vf','crop=iw/2:ih/2:iw/4:ih/4,scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
                red=(rgb[:,0]>200)&(rgb[:,2]<30);blue=(rgb[:,2]>200)&(rgb[:,0]<30)
                assert len(rgb)==48 and np.all((rgb[:,2]>220)&(rgb[:,0]>10)&(rgb[:,0]<70)),(label,rgb.tolist())
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                middle=pcm[12000:60000];freq=np.fft.rfftfreq(len(middle),1/48000);spectrum=abs(np.fft.rfft(middle))
                hz=float(freq[np.argmax(spectrum)]);ratio=float(np.sqrt(np.mean(middle**2)))/reference_rms
                assert abs(hz-880)<2 and abs(ratio-.4)<.03,(label,hz,ratio)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':digest(file),'frames':48,'duration':1.6,'redFrames':int(red.sum()),'blueFrames':int(blue.sum()),'audioHz':hz,'gain':ratio,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            assert all(digest(Path(p))==d for p,d in source_hashes.items())
            result.update(relinkVerified=True,effectsPreserved=True,movedMediaRecovered=True,sourceOriginalsUnchanged=source_hashes,ok=True,checks=checks,files=files,qmlWarnings=warnings,settingsPersisted=True,sourceAudioHz=880,physicalApproved=False)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,qmlWarnings=warnings)
        finally:
            multicam.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
