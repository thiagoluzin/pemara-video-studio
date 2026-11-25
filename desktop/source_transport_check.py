"""Independent Source transport and actual Source-to-preview/export journey."""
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
        print(json.dumps({'ok':False,'mode':'source-transport-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, Qt, QEvent
    from PySide6.QtGui import QKeyEvent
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
    result={'ok':False,'mode':'source-transport-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    def silent(output,_value):original_volume(output,0)
    QAudioOutput.setVolume=silent
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        player=ctx.contextProperty('playerController');timeline=ctx.contextProperty('timelineController')
        projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        transport=media.sourceTransport;checks=[];frames=[];warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expression.evaluate();assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def pump():QCoreApplication.processEvents();time.sleep(.004)
        def until(predicate):
            deadline=min(started+180,time.monotonic()+25)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError({'source':transport.position,'busy':transport.busy,'message':transport.message,'checks':checks,'frames':frames[-3:]})
        def press(key,modifier=Qt.NoModifier):
            window.requestActivate();until(lambda:app.focusWindow()==window)
            evaluate('contentItem.forceActiveFocus()')
            for kind in [QEvent.KeyPress,QEvent.KeyRelease]:QCoreApplication.sendEvent(window,QKeyEvent(kind,key,modifier))
            deadline=time.monotonic()+.03
            while time.monotonic()<deadline:pump()
        def seek(point):
            assert evaluate(f'sourceMonitor.irPara({point})') is not False
            until(lambda:transport.frameReady and abs(transport.position-point)<.000001)
        def step(count,target):
            old=len(frames);assert transport.step(count)
            until(lambda:transport.frameReady and len(frames)>old and abs(transport.position-target)<.000001)
            assert abs(frames[-1]['ptsUs']/1e6-target)<.000001
        try:
            evaluate('setupWizard.close(); abaMonitor=1')
            source=window.findChild(QObject,'sourceMediaPlayer')
            audio=source.property('audioOutput')
            audio.setProperty('volume',0.0);audio.setProperty('muted',False)
            assert audio.property('volume')==0
            transport.frameConfirmed.connect(frames.append)
            pid=suite.create_project(ProjectCreate(name='Fonte independente',width=854,height=480,fps=30))['projectId']
            path=root/'Source # São Paulo.mkv'
            command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=10:d=4',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4',
                '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=4',
                '-map','0:v','-map','1:a','-map','2:a','-c:v','ffv1','-c:a','pcm_s16le',str(path)])
            asset=suite.add_local_file(pid,path);assert projects.openProject(pid)
            media.refresh();evaluate('abaMonitor=1; sourceMonitor.openAsset('+json.dumps(asset['assetId'])+')')
            until(lambda:evaluate('sourceMonitor.canTransport'))
            until(lambda:not media._backfill_pending)
            before=suite._project_path(pid).read_bytes();cursor=timeline.playhead
            seek(1)
            for direction,key in [(1,Qt.Key_L),(-1,Qt.Key_J)]:
                seek(1)
                for rate in [1,2,4]:
                    press(key)
                    assert transport.label.startswith(('−' if direction<0 else '')+str(rate)+'×')
                    if direction<0:assert audio.property('muted')
                    else:assert source.property('playbackRate')==rate
                until(lambda direction=direction:transport.position<.95 if direction<0 else transport.position>1.05)
                press(Qt.Key_K);until(lambda:not transport.busy)
                assert not transport.playing and source.property('playbackRate')==1 and not audio.property('muted')
                checks.append({'direction':direction,'rates':[1,2,4],'pauseRestoresRateAndMute':True})
            seek(1);step(1,1.1);assert evaluate('sourceMonitor.marcarIn()')
            step(10,2.1);assert evaluate('sourceMonitor.marcarOut()')
            step(-1,2);step(-10,1)
            press(Qt.Key_J,Qt.ShiftModifier);assert transport.label.startswith('−2×')
            until(lambda:transport.position<.95)
            evaluate('abaMonitor=0');until(lambda:not transport.busy and not transport.playing)
            point=transport.position
            evaluate('abaMonitor=1');deadline=time.monotonic()+.15
            while time.monotonic()<deadline:pump()
            assert abs(transport.position-point)<.000001
            assert evaluate('sourceMonitor.sourceIn')==1.1 and evaluate('sourceMonitor.sourceOut')==2.1
            assert timeline.playhead==cursor and suite._project_path(pid).read_bytes()==before, {'cursor':cursor,'actual':timeline.playhead,'before':before.decode('utf-8'),'after':suite._project_path(pid).read_text(encoding='utf-8')}
            checks.append({'marks':[1.1,2.1],'hiddenTimelineUnchanged':True,'projectUnchangedBeforeAssembly':True,'switchPaused':True})
            assert evaluate('sourceMonitor.selectAudio(1)')
            until(lambda:source.property('activeAudioTrack')==1)
            evaluate('sourceMonitor.inserir(false)')
            clips=suite.get_project(pid)['clips'];assert len(clips)==1
            clip=clips[0];assert (clip['sourceStart'],clip['sourceEnd'],clip['audioStream'])==(1.1,2.1,1)
            assert timeline.undoLast()['ok'] and not suite.get_project(pid)['clips']
            assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==clips
            checks.append({'assembly':'insert','historyVerified':True,'selectedAudioStream':1})
            evaluate('abaMonitor=0');player.preview._debounce.setInterval(20);player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'));files={}
            import numpy as np
            for label,file in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(file)]))
                video=next(s for s in info['streams'] if s['codec_type']=='video')
                assert video['codec_name']=='h264' and int(video['nb_frames'])==30 and abs(float(video['duration'])-1)<.01
                if label=='export':assert (video['width'],video['height'])==(854,480)
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                assert len(pcm)>=47000
                hz=float(np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(abs(np.fft.rfft(pcm)))])
                assert abs(hz-660)<3,(label,hz)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'frames':30,'duration':1,'audioHz':hz,'fullDecode':True,'ffprobe':info}
            assert audio.property('volume')==0 and player._audio.volume()==0
            assert not warnings,warnings
            result.update(ok=True,checks=checks,frames=frames,files=files,sourceOutputVolume=audio.property('volume'),programOutputVolume=player._audio.volume(),qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,frames=frames,qmlWarnings=warnings)
        finally:
            transport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
