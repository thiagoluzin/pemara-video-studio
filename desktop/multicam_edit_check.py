"""Atomic Multicam settings/cuts/history and measured master audio in real media."""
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
        print(json.dumps({'ok':False,'mode':'multicam-edit-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate,TrackPatch
    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'multicam-edit-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    def silent(output,_value):original_volume(output,0)
    QAudioOutput.setVolume=silent
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        import numpy as np
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        player=ctx.contextProperty('playerController');timeline=ctx.contextProperty('timelineController')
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
            pid=suite.create_project(ProjectCreate(name='Cortes e mestre',width=854,height=480,fps=30))['projectId']
            ids=[];source_files=[]
            for index,color,fps,hz in [(0,'red',10,440),(1,'blue',20,880)]:
                path=root/f'Câmera {index+1}.mkv'
                command([ff,'-v','error','-f','lavfi','-i',f'color={color}:s=320x240:r={fps}:d=4',
                    '-f','lavfi','-i',f'sine=frequency={hz}:sample_rate=48000:duration=4',
                    '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=4',
                    '-map','0:v','-map','1:a','-map','2:a','-c:v','ffv1','-c:a','pcm_s16le',str(path)])
                ids.append(suite.add_local_file(pid,path)['assetId']);source_files.append(path)
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=ids[0],sourceStart=0,sourceEnd=3,volume=.25))
            assert projects.openProject(pid);media.refresh();until(lambda:not media._backfill_pending)
            assert multicam.createMulticam(ids,'Corte sincronizado','marker',{ids[0]:1,ids[1]:0})
            evaluate('abaMonitor=2;irParaTempo(.5)')
            until(lambda:transport.available and not transport.busy)
            original=suite.get_project(pid)['clips'];source_id=multicam.sourceId;angles=multicam.angles
            revision=multicam.sourceRevision()
            assert multicam.saveSourceSettings(source_id,revision,{'audioMode':'master','masterAngleId':angles[0]['angleId'],
                'masterAudioStream':1,'angles':[{'angleId':angles[1]['angleId'],'inPoint':.5}]})
            until(lambda:not transport.busy)
            assert timeline.historyIndex==1 and multicam.currentSource['audioMode']=='master'
            seek(1);assert multicam.recordCut(1.2)
            until(lambda:not transport.busy and abs(transport.position-2.2)<.002)
            multicam.activateAngleIndex(1);until(lambda:not transport.busy)
            assert multicam.recordCut(1.2);until(lambda:not transport.busy)
            assert len(multicam.cuts)==2
            # The locked master lane refuses all video changes and keeps the queue.
            suite.patch_track(pid,'voice',TrackPatch(expectedRevision=suite.get_project(pid)['revision'],locked=True))
            timeline.refresh();before=suite._project_path(pid).read_bytes();index=timeline.historyIndex
            assert not multicam.applyCutsAt(.5,'video','voice')
            assert suite._project_path(pid).read_bytes()==before and timeline.historyIndex==index and len(multicam.cuts)==2
            suite.patch_track(pid,'voice',TrackPatch(expectedRevision=suite.get_project(pid)['revision'],locked=False))
            timeline.refresh();assert multicam.applyCutsAt(.5,'video','voice')
            until(lambda:timeline.historyIndex==index+1)
            applied=suite.get_project(pid)['clips'];created=[c for c in applied if c.get('multicamId')]
            video=sorted([c for c in created if c['track']=='video'],key=lambda c:c['timelineStart'])
            master=[c for c in created if c.get('multicamRole')=='masterAudio']
            assert len(video)==2 and len(master)==1 and all(not c['audioLinked'] for c in video)
            assert [(c['timelineStart'],c['sourceStart'],c['sourceEnd']) for c in video]==[(.5,1,2.2),(1.7,1.7,2.9)]
            assert (master[0]['timelineStart'],master[0]['sourceStart'],master[0]['sourceEnd'],master[0]['audioStream'])==(.5,1,3.4,1)
            retained=[c for c in applied if not c.get('multicamId')]
            assert [(c['timelineStart'],c['sourceStart'],c['sourceEnd'],c['volume']) for c in retained]==[(0,0,.5,.25),(2.9,2.9,3,.25)]
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==original
            assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==applied
            checks.append({'atomicLockedRefusal':True,'oneHistoryEntry':True,'headTailGain':.25,'videoTargets':[.5,1.7],'masterOrdinal':1,'masterRange':[1,3.4]})
            # Adjust the applied cut through the existing temporal edit route.
            timeline.selectClip(video[0]['clipId'])
            token=timeline.beginTemporalEdit('roll');assert token,multicam.lastError
            assert timeline.applyTemporalEdit(token,.1,'end')
            rolled=suite.get_project(pid)['clips']
            pictures=sorted([c for c in rolled if c.get('multicamId') and c['track']=='video'],key=lambda c:c['timelineStart'])
            assert pictures[0]['sourceEnd']==2.3 and pictures[1]['timelineStart']==1.8 and pictures[1]['sourceStart']==1.8
            assert next(c for c in rolled if c.get('multicamRole')=='masterAudio')==master[0]
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==applied
            assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==rolled
            assert projects.openProject(pid);multicam.refresh();multicam.selectSource(source_id)
            assert multicam.currentSource['audioMode']=='master' and multicam.currentSource['masterAudioStream']==1
            assert suite.get_project(pid)['clips']==rolled
            checks.append({'rollDelta':.1,'rollUndoRedo':True,'reopenPreservedSettingsAndClips':True})
            evaluate('abaMonitor=0');player.preview._debounce.setInterval(20);player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'));files={}
            reference=np.frombuffer(command([ff,'-v','error','-i',str(source_files[0]),'-map','0:a:1','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
            reference_rms=float(np.sqrt(np.mean(reference[48000:163200]**2)))
            for label,file in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(file)]))
                v=next(s for s in info['streams'] if s['codec_type']=='video')
                assert v['codec_name']=='h264' and int(v['nb_frames'])==90 and abs(float(v['duration'])-3)<.01
                if label=='export':assert (v['width'],v['height'])==(854,480)
                rgb=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vf','scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
                red=(rgb[:,0]>200)&(rgb[:,2]<30);blue=(rgb[:,2]>200)&(rgb[:,0]<30)
                assert len(rgb)==90 and np.all(red[:54]) and np.all(blue[54:87]) and np.all(red[87:])
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                middle=pcm[36000:129600];freq=np.fft.rfftfreq(len(middle),1/48000);spectrum=abs(np.fft.rfft(middle))
                hz=float(freq[np.argmax(spectrum)]);ratio=float(np.sqrt(np.mean(middle**2)))/reference_rms
                leakage=float(max(spectrum[abs(freq-440)<3]))/float(max(spectrum[abs(freq-660)<3]))
                assert abs(hz-660)<2 and abs(ratio-1)<.05 and leakage<.02,(label,hz,ratio,leakage)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':digest(file),'frames':90,'duration':3,'redFrames':57,'blueFrames':33,'audioHz':hz,'gain':ratio,'cameraAudioLeakage':leakage,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            result.update(ok=True,checks=checks,files=files,qmlWarnings=warnings,historyVerified=True,settingsPersisted=True,masterAudioHz=660,physicalApproved=False)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,qmlWarnings=warnings)
        finally:
            multicam.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
