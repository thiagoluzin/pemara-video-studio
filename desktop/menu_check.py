"""Real command-menu clicks, edit history, keyboard protection and media."""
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
        print(json.dumps({'ok':False,'mode':'menu-check','error':str(exc)}))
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
    result={'ok':False,'mode':'menu-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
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
        def press(key,modifiers=Qt.NoModifier):
            for event in [QEvent.KeyPress,QEvent.KeyRelease]:
                QCoreApplication.sendEvent(window,QKeyEvent(event,key,modifiers))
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
            from PySide6.QtCore import QPointF
            from PySide6.QtGui import QMouseEvent
            def click(name):
                # Direct synthetic events do not provide the OS activation of
                # a real mouse click, notably after a separate file picker.
                window.requestActivate()
                until(lambda:window.isActive())
                item=window.findChild(QObject,name)
                assert item is not None,name
                until(lambda:item.isVisible() and item.isEnabled() and item.width()>5)
                point=item.mapToScene(QPointF(item.width()/2,item.height()/2))
                assert 0<point.x()<window.width() and 0<point.y()<window.height(),(name,point)
                for event,buttons in [(QEvent.MouseButtonPress,Qt.LeftButton),(QEvent.MouseButtonRelease,Qt.NoButton)]:
                    QCoreApplication.sendEvent(window,QMouseEvent(event,point,point,Qt.LeftButton,buttons,Qt.NoModifier))
                    pump()
                deadline=time.monotonic()+.16
                while time.monotonic()<deadline:pump()
            def menu_action(category,action,modal=False):
                click('btnMenu')
                assert evaluate('dialogoAberto')
                click('commandMenuCategoryItem_'+category)
                click('commandMenuItem_'+action)
                assert bool(evaluate('dialogoAberto'))==modal
                checks.append({'route':'menu','action':action})
            for row in projects.commands.actions:
                item=window.findChild(QObject,'commandMenuItem_'+row['action'])
                assert item is not None,row['action']
            cue(.5,15)
            first=original[0]['clipId']
            timeline.selectClip(first)
            menu_action('Timeline','timeline.split_selected')
            split=suite.get_project(pid)['clips']
            assert len(split)==2 and timeline.historyIndex==history+1
            menu_action('Histórico','edit.undo')
            assert suite.get_project(pid)['clips']==original
            menu_action('Histórico','edit.redo')
            assert suite.get_project(pid)['clips']==split
            # Restore original model; the final preview/export must match it.
            menu_action('Histórico','edit.undo')
            cue(20.8/30,20)
            before=len(frames)
            menu_action('Reprodução','playback.next_frame')
            wait_frame(21,before)
            assert abs(timeline.playhead-21/30)<1e-6
            checks[-1].update(targetFrame=21,sink=frames[-1])
            click('btnMenu')
            current=suite.get_project(pid)['clips']
            press(Qt.Key_Delete)
            deadline=time.monotonic()+.08
            while time.monotonic()<deadline:pump()
            assert suite.get_project(pid)['clips']==current
            press(Qt.Key_Escape)
            until(lambda:not evaluate('dialogoAberto'))
            assert window.activeFocusItem()==window.findChild(QObject,'btnMenu')
            before=len(frames)
            press(Qt.Key_Right)
            wait_frame(22,before)
            assert abs(timeline.playhead-22/30)<1e-6
            checks.append({'route':'keyboard-after-menu','targetFrame':22,'sink':frames[-1]})
            # Newly cataloged toolbar tools use the same controllers/history.
            snap=timeline.snapEnabled
            ripple=timeline.rippleTrimEnabled
            pane=window.findChild(QObject,'timeline')
            zoom=pane.property('pxPerSecond')
            for action in ['toggle_snap','toggle_ripple_trim','zoom_in','zoom_out']:
                menu_action('Timeline','timeline.'+action)
            assert timeline.snapEnabled!=snap and timeline.rippleTrimEnabled!=ripple
            assert abs(pane.property('pxPerSecond')-zoom)<.001
            assert window.findChild(QObject,'commandMenuItem_timeline.toggle_snap').property('checked')==timeline.snapEnabled
            for action in ['toggle_snap','toggle_ripple_trim']:
                menu_action('Timeline','timeline.'+action)
            assert timeline.snapEnabled==snap and timeline.rippleTrimEnabled==ripple
            cue(1,30)
            menu_action('Timeline','timeline.add_text')
            added=suite.get_project(pid)['clips']
            assert len(added)==2
            timeline.selectClip(added[0]['clipId'])
            timeline.toggleClipSelection(added[1]['clipId'])
            menu_action('Timeline','timeline.nest')
            nested=suite.get_project(pid)['clips']
            assert len(nested)==1 and nested[0]['sequenceId']
            menu_action('Timeline','timeline.flatten')
            assert len(suite.get_project(pid)['clips'])==2
            for _ in range(3):menu_action('Histórico','edit.undo')
            assert suite.get_project(pid)['clips']==original
            assert timeline.addTextClip('Anterior',0,2)
            assert timeline.addTextClip('Vazio',3,1)
            evaluate('irParaTempo(2.5)')
            menu_action('Timeline','timeline.close_gap')
            assert next(c for c in suite.get_project(pid)['clips'] if c['track']=='text' and c.get('text')=='Vazio')['timelineStart']==2
            for _ in range(3):menu_action('Histórico','edit.undo')
            assert suite.get_project(pid)['clips']==original
            from PySide6.QtCore import QMetaObject, QUrl
            assert timeline.addMarkerAt(1)
            dialog=window.findChild(QObject,'markersSaveCsvDialog')
            expr=QQmlExpression(QQmlEngine.contextForObject(dialog),dialog,'options = FileDialog.DontUseNativeDialog')
            expr.evaluate()
            assert not expr.hasError(),expr.error().toString()
            menu_action('Timeline','timeline.export_marker_csv',modal=True)
            assert dialog.property('visible')
            before=suite._project_path(pid).read_bytes()
            press(Qt.Key_Delete)
            assert suite._project_path(pid).read_bytes()==before
            csv=root/'markers.csv'
            dialog.setProperty('selectedFile',QUrl.fromLocalFile(str(csv)))
            QMetaObject.invokeMethod(dialog,'accepted',Qt.DirectConnection)
            QMetaObject.invokeMethod(dialog,'close',Qt.DirectConnection)
            until(lambda:not evaluate('dialogoAberto'))
            assert csv.is_file() and suite._project_path(pid).read_bytes()==before
            menu_action('Histórico','edit.undo')
            assert not timeline.markers
            for _ in range(2):
                snap_before=timeline.snapEnabled
                checks.append({'route':'palette-context','textInput':bool(evaluate('campoDeTextoAtivo')),'modal':bool(evaluate('dialogoAberto')),'activeWindow':window.isActive()})
                press(Qt.Key_P,Qt.ControlModifier|Qt.ShiftModifier)
                until(lambda:evaluate('commandPalette.visible'))
                window.findChild(QObject,'commandSearch').setProperty('text','Ativar/desativar ímã')
                until(lambda:evaluate('commandPalette.matches.length')==1)
                press(Qt.Key_Return)
                until(lambda:not evaluate('commandPalette.visible'))
                assert timeline.snapEnabled!=snap_before
                checks.append({'route':'palette','action':'timeline.toggle_snap'})
            player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            cue(.5,15)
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
            result.update(ok=True,projectId=pid,checks=checks,frames=frames,files=files,toolActions=sorted({c['action'] for c in checks if c.get('action','').startswith('timeline.')}),markerCsv={'path':str(csv),'sha256':hashlib.sha256(csv.read_bytes()).hexdigest()},historyUnchanged=True,outputVolume=player._audio.volume(),qmlWarnings=warnings)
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
