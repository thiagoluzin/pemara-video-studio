"""Real paused frame navigation, keyboard/palette and sink PTS."""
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
        print(json.dumps({'ok':False,'mode':'frame-check','error':str(exc)}))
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
    result={'ok':False,'mode':'frame-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    # Preserve actual mute/unmute semantics while making every private output
    # silent. This guard exists only in this explicit QA process.
    def silent_volume(output,_value):
        original_volume(output,0)
    QAudioOutput.setVolume=silent_volume

    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def ready(suite,engine,app):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        window=engine.rootObjects()[0]
        ctx=engine.rootContext()
        player=ctx.contextProperty('playerController')
        timeline=ctx.contextProperty('timelineController')
        projects=ctx.contextProperty('projectController')
        warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        frames=[]
        checks=[]
        def evaluate(code):
            expr=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expr.evaluate()
            assert not expr.hasError(),expr.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def pump():
            QCoreApplication.processEvents()
            time.sleep(.004)
        def until(predicate):
            deadline=min(started+170,time.monotonic()+35)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError({'time':player.sequenceTime,'frames':frames[-4:],'preview':player.preview.state})
        def observe(frame):
            if frame.isValid():
                image=frame.toImage()
                if not image.isNull():frames.append({'ptsUs':frame.startTime(),'width':image.width(),'height':image.height()})
        def wait_frame(index,before):
            until(lambda:len(frames)>before and abs(frames[-1]['ptsUs']-index*1000000/30)<1000 and not player._preroll)
            assert player._audio.volume()==0
        def cue(point,index):
            player.pauseSequence()
            before=len(frames)
            evaluate('irParaTempo('+str(point)+')')
            wait_frame(index,before)
        def press(key):
            for event in [QEvent.KeyPress,QEvent.KeyRelease]:
                QCoreApplication.sendEvent(window,QKeyEvent(event,key,Qt.NoModifier))
        try:
            evaluate('setupWizard.close(); abaMonitor=0')
            pid=suite.create_project(ProjectCreate(name='Navegação por quadros',width=854,height=480,fps=30))['projectId']
            source=root/'frames.mp4'
            command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=854x480:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2',
                '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(source)])
            asset=suite.add_local_file(pid,source)
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',
                assetId=asset['assetId'],sourceStart=0,sourceEnd=2))
            assert projects.openProject(pid)
            timeline.refresh()
            player.videoSink.videoFrameChanged.connect(observe)
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            original=suite.get_project(pid)['clips']
            history=timeline.historyIndex
            for direction in ['reverse','forward']:
                for action,count in [('next_frame',1),('previous_frame',-1),('next_ten',10),('previous_ten',-10)]:
                    cue(30.8/30,30)
                    assert evaluate('executeCommand("playback.jkl_'+direction+'")')
                    assert player.sequencePlaying
                    before=len(frames)
                    evaluate('executeCommand("playback.'+action+'")')
                    assert not player.sequencePlaying and player.transportLabel==''
                    assert abs(timeline.playhead-(30+count)/30)<1e-6
                    assert abs(player.sequenceTime-timeline.playhead)<1e-6
                    wait_frame(30+count,before)
                    point=timeline.playhead
                    started_wait=time.monotonic()
                    while time.monotonic()-started_wait<.07:pump()
                    assert timeline.playhead==point
                    checks.append({'route':'command','direction':direction,'action':action,'targetFrame':30+count,'sink':frames[-1]})
            cue(20.8/30,20)
            evaluate('contentItem.forceActiveFocus()')
            before=len(frames)
            press(Qt.Key_Right)
            wait_frame(21,before)
            assert abs(timeline.playhead-21/30)<1e-6
            checks.append({'route':'keyboard','targetFrame':21,'sink':frames[-1]})
            evaluate('executeCommand("view.command_palette")')
            window.findChild(QObject,'commandSearch').setProperty('text','Quadro anterior')
            # Evaluate the same palette dispatcher used by Enter/click.
            before=len(frames)
            evaluate('commandPalette.runCurrent()')
            wait_frame(20,before)
            assert abs(timeline.playhead-20/30)<1e-6
            checks.append({'route':'palette','targetFrame':20,'sink':frames[-1]})
            assert suite.get_project(pid)['clips']==original and timeline.historyIndex==history
            preview=root/'preview-retained.mp4'
            shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'))
            files={}
            for label,path in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(path)]))
                video=next(item for item in info['streams'] if item['codec_type']=='video')
                assert int(video['nb_frames'])==60 and abs(float(video['duration'])-2)<.01
                if label=='export':assert (video['width'],video['height'])==(854,480)
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'frames':60,'duration':2,'ffprobe':info,'fullDecode':True}
            assert not warnings,warnings
            result.update(ok=True,projectId=pid,checks=checks,frames=frames,files=files,historyUnchanged=True,outputVolume=player._audio.volume(),qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),frames=frames,checks=checks,qmlWarnings=warnings)
        finally:
            player.pauseSequence()
            window.close()
            app.quit()
    try:
        code=run_desktop(root/'data',on_ready=ready)
    finally:
        QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
