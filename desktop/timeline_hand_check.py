"""Private offscreen gesture journey through the packaged desktop window."""
from __future__ import annotations
import hashlib,json,os,time,traceback
from pathlib import Path


def run(args):
    os.environ.update(QT_QPA_PLATFORM='offscreen',QT_QUICK_CONTROLS_STYLE='Fusion')
    from app.bootstrap import ensure_backend_on_path
    ensure_backend_on_path()
    import config
    from PySide6.QtCore import QCoreApplication,QObject,QPoint,QPointF,QEvent,Qt,QMetaObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlEngine,QQmlExpression
    from PySide6.QtGui import QMouseEvent,QKeyEvent
    class QTest:
        buttons=Qt.NoButton
        @staticmethod
        def qWait(ms):
            end=time.monotonic()+ms/1000
            while time.monotonic()<end:
                QCoreApplication.processEvents();time.sleep(.001)
        @staticmethod
        def keyClick(win,key,mods):
            for kind in (QEvent.KeyPress,QEvent.KeyRelease):
                QCoreApplication.sendEvent(win,QKeyEvent(kind,key,mods))
        @staticmethod
        def mousePress(win,button,mods,pos):
            QTest.buttons=button
            point=QPointF(pos)
            QCoreApplication.sendEvent(win,QMouseEvent(QEvent.MouseButtonPress,point,win.mapToGlobal(point),button,button,mods))
        @staticmethod
        def mouseMove(win,pos,delay=0):
            point=QPointF(pos)
            QCoreApplication.sendEvent(win,QMouseEvent(QEvent.MouseMove,point,win.mapToGlobal(point),Qt.NoButton,QTest.buttons,Qt.NoModifier))
            QTest.qWait(delay)
        @staticmethod
        def mouseRelease(win,button,mods,pos):
            point=QPointF(pos);QTest.buttons=Qt.NoButton
            QCoreApplication.sendEvent(win,QMouseEvent(QEvent.MouseButtonRelease,point,win.mapToGlobal(point),button,Qt.NoButton,mods))
    from desktop.window import run_desktop
    root=Path(args.data_dir).resolve()
    if root.exists() and any(root.iterdir()):raise ValueError('Use um perfil privado novo.')
    root.mkdir(parents=True,exist_ok=True);config.CONFIG_PATH=root/'private-config.json';config.CONFIG_PATH.write_text(json.dumps({'ai':{'mode':'none'}}),encoding='utf-8')
    result=dict(ok=False,physicalUiApproved=False,physicalMouseApproved=False,audioAudible=False,microphoneOpened=False);started=time.monotonic();original_volume=QAudioOutput.setVolume
    def silent(output,value):original_volume(output,0);output.setMuted(True)
    QAudioOutput.setVolume=silent
    def ready(suite,engine,app):
        win=engine.rootObjects()[0];ctx=engine.rootContext();ctl=ctx.contextProperty('timelineController');projects=ctx.contextProperty('projectController');player=ctx.contextProperty('playerController');warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(x.toString() for x in rows))
        def evaluate(source):
            e=QQmlExpression(QQmlEngine.contextForObject(win),win,source);value=e.evaluate();assert not e.hasError(),e.error().toString();return value[0] if isinstance(value,tuple) else value
        def events():QCoreApplication.processEvents();QTest.qWait(20)
        def key(code,mods=Qt.NoModifier):QTest.keyClick(win,code,mods);events()
        def snap():
            return dict(projectSha256=hashlib.sha256(suite._project_path(pid).read_bytes()).hexdigest(),history=ctl.historyIndex,selection=list(ctl.selectedClipIds),primary=ctl.selectedClipId,playhead=ctl.playhead)
        gestures=[]
        try:
            evaluate('setupWizard.close()')
            for name in ['sourceMediaPlayer','multicamMediaPlayer']:
                owner=win.findChild(QObject,name)
                if owner:
                    audio=owner.property('audioOutput')
                    if audio:audio.setVolume(0);audio.setMuted(True)
            player.pauseSequence();win.setWidth(1360);win.setHeight(880)
            pid=projects.createProject('Hand navigation');assert projects.openProject(pid)
            assert ctl.addTextClip('Trecho selecionado',0,8) and ctl.addTextClip('Fim distante',150,5)
            cid=next(c['clipId'] for t in ctl.tracks for c in t['clips']);ctl.selectClip(cid);ctl.setPlayhead(2)
            pane=win.findChild(QObject,'timeline');pane.setProperty('pxPerSecond',120);surface=win.findChild(QObject,'timelinePanSurface');flick=win.findChild(QObject,'timelineScroll').property('contentItem');events()
            assert surface.width()>150 and surface.height()>45
            def position(x,y):return surface.mapToScene(QPoint(round(x),round(y))).toPoint()
            def drag(button,dx,dy,y=None):
                start=position(surface.width()*.65,surface.height()*.55 if y is None else y);end=start+QPoint(dx,dy)
                x0,y0=float(flick.property('contentX')),float(flick.property('contentY'))
                QTest.mousePress(win,button,Qt.NoModifier,start);QTest.mouseMove(win,end,20);QTest.mouseRelease(win,button,Qt.NoModifier,end);events()
                row=dict(button='middle' if button==Qt.MiddleButton else 'left',before=[x0,y0],after=[float(flick.property('contentX')),float(flick.property('contentY'))]);gestures.append(row);return row
            before=snap();row=drag(Qt.MiddleButton,-70,-25)
            assert abs(row['after'][0]-70)<1 and abs(row['after'][1]-25)<1 and not ctl.handTool and snap()==before
            hand=win.findChild(QObject,'timelineHandButton');assert QMetaObject.invokeMethod(hand,'clicked',Qt.DirectConnection);assert ctl.handTool and hand.property('checked')
            flick.setProperty('contentY',0);row=drag(Qt.LeftButton,-65,0,y=10);assert abs(row['after'][0]-row['before'][0]-65)<1 and snap()==before
            key(Qt.Key_Escape);assert not ctl.handTool and not hand.property('checked') and snap()==before
            # Actual menu and palette use the same registered/checkable command.
            menu=win.findChild(QObject,'commandMenuItem_timeline.hand');assert QMetaObject.invokeMethod(menu,'triggered',Qt.DirectConnection);assert ctl.handTool
            evaluate('contentItem.forceActiveFocus()');key(Qt.Key_H);assert not ctl.handTool
            key(Qt.Key_P,Qt.ControlModifier|Qt.ShiftModifier);assert evaluate('commandPalette.visible')
            win.findChild(QObject,'commandSearch').setProperty('text','ferramenta mao');events();key(Qt.Key_Return);assert ctl.handTool and not evaluate('commandPalette.visible')
            # Stop a live grab, leaving the selected clip intact.
            start=position(surface.width()*.6,12);QTest.mousePress(win,Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(win,start-QPoint(30,0),20);assert pane.property('panning')
            key(Qt.Key_Escape);frozen=float(flick.property('contentX'));assert not pane.property('panning') and not ctl.handTool
            QTest.mouseMove(win,start-QPoint(60,0),20);QTest.mouseRelease(win,Qt.LeftButton,Qt.NoModifier,start-QPoint(60,0));events();assert float(flick.property('contentX'))==frozen and snap()==before
            xmax=float(flick.property('contentWidth'))-flick.width();ymax=float(flick.property('contentHeight'))-flick.height()
            flick.setProperty('contentX',xmax-5);flick.setProperty('contentY',ymax-5);row=drag(Qt.MiddleButton,-50,-20);assert abs(row['after'][0]-xmax)<1 and abs(row['after'][1]-ymax)<1
            flick.setProperty('contentX',5);flick.setProperty('contentY',5);row=drag(Qt.MiddleButton,45,25);assert row['after']==[0.,0.] and snap()==before
            editor=win.findChild(QObject,'clipTextEditor');assert editor;editor.forceActiveFocus();events();key(Qt.Key_H);assert not ctl.handTool
            commands=win.property('commands');assert not commands.saveShortcut('timeline.hand','Ctrl+K');assert commands.saveShortcut('timeline.hand','Ctrl+Alt+H')
            evaluate('contentItem.forceActiveFocus()');key(Qt.Key_H,Qt.ControlModifier|Qt.AltModifier);assert ctl.handTool and snap()==before
            # State is local to navigation, not saved as an editing tool in project.
            ctl.clearSelection();ctl.setHandTool(True);key(Qt.Key_Escape);assert not ctl.handTool and ctl.selectionCount==0
            other=projects.createProject('Outro contexto');assert projects.openProject(other);assert not ctl.handTool and not pane.property('panning')
            assert float(flick.property('contentX'))==0 and float(flick.property('contentY'))==0
            assert hashlib.sha256(suite._project_path(pid).read_bytes()).hexdigest()==before['projectSha256'] and not warnings,warnings
            result.update(ok=True,projectId=pid,projectSha256=before['projectSha256'],gestures=gestures,viewportBoundsVerified=True,
                          selectionHistoryPlayheadUnchanged=True,escapeDuringGrabVerified=True,textFocusAndShortcutConflictVerified=True,
                          toolbarMenuPaletteKeyboardVerified=True,projectChangeResetsTool=True,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
        finally:
            ctx.contextProperty('mediaController').shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();win.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
