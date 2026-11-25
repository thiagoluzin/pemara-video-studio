"""Focused controls own their keys; detached focus and real rendered gain."""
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
        print(json.dumps({'ok':False,'mode':'control-check','error':str(exc)}))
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
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate

    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError('Use --data-dir com pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic()
    ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'control-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    # Preserve actual mute/unmute semantics while making every private output
    # silent. This guard exists only in this explicit QA process.
    def silent_volume(output,_value):
        original_volume(output,0)
    QAudioOutput.setVolume=silent_volume

    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def ready(suite,engine,app):
        import numpy as np
        from PySide6.QtCore import Qt, QEvent
        from PySide6.QtGui import QKeyEvent
        window=engine.rootObjects()[0]
        ctx=engine.rootContext()
        player=ctx.contextProperty('playerController')
        timeline=ctx.contextProperty('timelineController')
        projects=ctx.contextProperty('projectController')
        workspace=projects.workspace
        warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        frames=[];checks=[]
        def evaluate(code):
            expr=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expr.evaluate()
            assert not expr.hasError(),expr.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def pump():
            QCoreApplication.processEvents();time.sleep(.004)
        def until(predicate):
            deadline=min(started+170,time.monotonic()+35)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError({'time':player.sequenceTime,'preview':player.preview.state,'checks':checks,'frames':frames[-3:]})
        def press(key,modifiers=Qt.NoModifier,target=None):
            target=target or window
            target.requestActivate()
            until(lambda:target.isActive() and app.focusWindow()==target)
            for kind in [QEvent.KeyPress,QEvent.KeyRelease]:
                QCoreApplication.sendEvent(target,QKeyEvent(kind,key,modifiers))
            deadline=time.monotonic()+.05
            while time.monotonic()<deadline:pump()
        def observe(frame):
            if frame.isValid() and not frame.toImage().isNull():frames.append({'ptsUs':frame.startTime(),'time':player.sequenceTime})
        def pcm(path):
            return np.frombuffer(command([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
        def rms(samples):
            chunk=samples[12000:84000]
            assert len(chunk)==72000
            return float(np.sqrt(np.mean(chunk**2)))
        try:
            evaluate('setupWizard.close(); abaMonitor=0')
            pid=suite.create_project(ProjectCreate(name='Foco dos controles',width=854,height=480,fps=30))['projectId']
            source=root/'red-tone.mp4'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2',
                '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(source)])
            asset=suite.add_local_file(pid,source)
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',
                assetId=asset['assetId'],sourceStart=0,sourceEnd=2))
            assert projects.openProject(pid)
            timeline.refresh()
            clip=suite.get_project(pid)['clips'][0]['clipId']
            timeline.selectClip(clip)
            player.videoSink.videoFrameChanged.connect(observe)
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            evaluate('irParaTempo(.5)')
            until(lambda:frames and abs(frames[-1]['ptsUs']-500000)<1000 and not player._preroll)
            volume=window.findChild(QObject,'timelineSelectionVolume')
            volume.forceActiveFocus()
            history=timeline.historyIndex
            press(Qt.Key_Right)
            assert abs(volume.property('value')-1.05)<.001
            assert abs(timeline.playhead-.5)<1e-6 and abs(player.sequenceTime-.5)<1e-6
            assert timeline.historyIndex==history+1 and not player.sequencePlaying
            for key in [Qt.Key_Home,Qt.Key_End]:press(key)
            assert abs(volume.property('value')-1.05)<.001 and abs(timeline.playhead-.5)<1e-6
            press(Qt.Key_Z,Qt.ControlModifier)
            assert abs(volume.property('value')-1)<.001
            press(Qt.Key_Z,Qt.ControlModifier|Qt.ShiftModifier)
            assert abs(volume.property('value')-1.05)<.001
            checks.append({'control':'slider','rightGain':1.05,'homeEndMovePlayhead':False,'undoRedo':True})
            button=window.findChild(QObject,'btnMenu')
            for key in [Qt.Key_Space,Qt.Key_Return,Qt.Key_Enter]:
                button.forceActiveFocus()
                press(key)
                assert window.findChild(QObject,'commandMenu').property('visible')
                assert not player.sequencePlaying
                press(Qt.Key_Escape)
                until(lambda:not evaluate('dialogoAberto'))
                checks.append({'control':'button','key':int(key),'activated':True,'playbackStarted':False})
            assert workspace.setDetached('timeline',True)
            until(lambda:volume.window()!=window)
            floating=volume.window()
            floating.requestActivate()
            until(lambda:floating.isActive() and app.focusWindow()==floating)
            volume.forceActiveFocus()
            until(lambda:volume.hasActiveFocus())
            press(Qt.Key_Left,target=floating)
            assert abs(volume.property('value')-1)<.001 and abs(timeline.playhead-.5)<1e-6, (volume.property('value'),timeline.playhead,volume.hasActiveFocus())
            press(Qt.Key_Right,target=floating)
            assert abs(volume.property('value')-1.05)<.001
            checks.append({'control':'detached-slider','gain':1.05,'playheadUnchanged':True})
            floating.close();until(lambda:volume.window()==window)
            window.requestActivate()
            until(lambda:window.isActive() and app.focusWindow()==window)
            evaluate('contentItem.forceActiveFocus()')
            until(lambda:not volume.hasActiveFocus())
            before=len(frames)
            context={'focus':str(window.activeFocusItem()),'appFocus':str(app.focusObject()),
                'text':bool(evaluate('campoDeTextoAtivo')),'modal':bool(evaluate('dialogoAberto')),
                'reason':evaluate('commandReason("playback.next_frame")'),'playing':player.sequencePlaying,
                'time':timeline.playhead,'gain':volume.property('value'),'outputFocused':player.programOutput.focused}
            press(Qt.Key_Right)
            checks.append({'control':'focus-return-context','before':context,'after':{
                'focus':str(window.activeFocusItem()),'appFocus':str(app.focusObject()),
                'text':bool(evaluate('campoDeTextoAtivo')),'modal':bool(evaluate('dialogoAberto')),
                'time':timeline.playhead,'gain':volume.property('value')}})
            assert abs(timeline.playhead-16/30)<1e-6, checks[-1]
            until(lambda:len(frames)>before and abs(frames[-1]['ptsUs']-16*1000000/30)<1000 and not player._preroll)
            assert abs(timeline.playhead-16/30)<1e-6
            checks.append({'control':'timeline','frameShortcutRestored':True,'targetFrame':16,'sink':frames[-1]})
            assert not player.sequencePlaying and player._audio.volume()==0
            actual=next(c for c in suite.get_project(pid)['clips'] if c['clipId']==clip)
            assert abs(actual['volume']-1.05)<.001
            player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',
                resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'))
            source_rms=rms(pcm(source));files={}
            for label,path in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(path)]))
                video=next(v for v in info['streams'] if v['codec_type']=='video')
                assert int(video['nb_frames'])==60 and abs(float(video['duration'])-2)<.01
                if label=='export':assert (video['width'],video['height'])==(854,480)
                measured=rms(pcm(path))/source_rms
                assert abs(measured-1.05)<.02,(label,measured)
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'frames':60,'duration':2,'measuredGain':measured,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            result.update(ok=True,projectId=pid,checks=checks,files=files,frames=frames,modelGain=1.05,
                outputVolume=player._audio.volume(),qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,frames=frames,qmlWarnings=warnings)
        finally:
            player.pauseSequence();window.close();app.quit()
    try:
        code=run_desktop(root/'data',on_ready=ready)
    finally:
        QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
