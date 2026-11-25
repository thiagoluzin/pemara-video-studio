"""Recorded Multicam switching, queue recovery/edit and measured preview/export."""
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
        print(json.dumps({'ok':False,'mode':'multicam-live-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject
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
    result={'ok':False,'mode':'multicam-live-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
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
            seek(1.2)
            before=suite._project_path(pid).read_bytes()
            record=window.findChild(QObject,'multicamLiveRecord')
            assert record and record.property('enabled')
            assert QMetaObject.invokeMethod(record,'clicked')
            until(lambda:multicam.live.active and transport.framePosition>=1.6)
            multicam.activateAngleIndex(1)
            until(lambda:not multicam.live.busy and not transport.busy and transport.angleId==angles[1]['angleId'])
            boundary=multicam.live._take.current['start']
            until(lambda:transport.framePosition>=boundary+.5)
            assert QMetaObject.invokeMethod(record,'clicked')
            assert not multicam.live.active and not transport.playing
            queue=json.loads(json.dumps(multicam.cuts))
            assert len(queue)==2 and queue[0]['start']==1.2 and queue[1]['start']==boundary
            assert abs(queue[0]['duration']-(boundary-1.2))<1e-6
            assert suite._project_path(pid).read_bytes()==before
            # A shorter second segment preserves an ordinary unselected tail.
            assert multicam.editCut(1,queue[1]['angleId'],queue[1]['start'],round(queue[1]['duration']-.1,6))
            queue=json.loads(json.dumps(multicam.cuts))
            draft=suite._project_dir(pid)/'multicam-draft.json'
            assert json.loads(draft.read_bytes())['sessions'][source_id]['cuts']==queue
            multicam.setProjectId('');multicam.setProjectId(pid);multicam.refresh()
            until(lambda:multicam.sourceId==source_id and not transport.busy)
            assert multicam.cuts==queue
            index=timeline.historyIndex
            assert multicam.applyCutsAt(.5,'video','voice')
            applied=suite.get_project(pid)['clips'];created=[c for c in applied if c.get('multicamId')]
            video=sorted([c for c in created if c['track']=='video'],key=lambda c:c['timelineStart'])
            master=[c for c in created if c.get('multicamRole')=='masterAudio']
            assert len(video)==2 and len(master)==1 and all(not c['audioLinked'] for c in video)
            assert timeline.historyIndex==index+1
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==original
            assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==applied
            assert projects.openProject(pid);multicam.refresh()
            assert suite.get_project(pid)['clips']==applied and not multicam.cuts
            assert not json.loads(draft.read_bytes())['sessions'][source_id]['cuts']
            checks.append({'liveClock':'decoded source PTS','queue':queue,'cameraChangeBoundary':boundary,
                'recordStartStopButtons':True,'pendingEdit':True,'draftRecovered':True,
                'oneHistoryEntry':True,'undoRedo':True,'reopen':True})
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
                expected_blue=np.array([any(c['assetId']==ids[1] and c['timelineStart']-1e-6<=i/30<c['timelineStart']+c['sourceEnd']-c['sourceStart']-1e-6 for c in video) for i in range(90)])
                assert len(rgb)==90 and np.all(blue[expected_blue]) and np.all(red[~expected_blue]),(label,rgb.tolist(),expected_blue.tolist())
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                mstart=master[0]['timelineStart'];mend=mstart+master[0]['sourceEnd']-master[0]['sourceStart']
                middle=pcm[round((mstart+.1)*48000):round((mend-.1)*48000)];freq=np.fft.rfftfreq(len(middle),1/48000);spectrum=abs(np.fft.rfft(middle))
                hz=float(freq[np.argmax(spectrum)]);ratio=float(np.sqrt(np.mean(middle**2)))/reference_rms
                leakage=float(max(spectrum[abs(freq-440)<3]))/float(max(spectrum[abs(freq-660)<3]))
                assert abs(hz-660)<2 and abs(ratio-1)<.05 and leakage<.02,(label,hz,ratio,leakage)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':digest(file),'frames':90,'duration':3,'redFrames':int(red.sum()),'blueFrames':int(blue.sum()),'audioHz':hz,'gain':ratio,'cameraAudioLeakage':leakage,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            result.update(liveRecorded=True,draftRecovered=True,queueEdited=True,ok=True,checks=checks,files=files,qmlWarnings=warnings,historyVerified=True,settingsPersisted=True,masterAudioHz=660,physicalApproved=False)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,qmlWarnings=warnings)
        finally:
            multicam.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
