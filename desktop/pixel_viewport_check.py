"""Private pixel-geometry journey in the actual desktop window; no screenshots."""
from __future__ import annotations
import hashlib,json,os,subprocess,time,traceback
from pathlib import Path


def run(args):
    os.environ.update(QT_QPA_PLATFORM='offscreen',QT_QUICK_CONTROLS_STYLE='Fusion')
    from app.bootstrap import ensure_backend_on_path,resolve_ffmpeg
    ensure_backend_on_path()
    import config
    from PySide6.QtCore import QCoreApplication,QObject,QMetaObject,Q_ARG
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression,QQmlEngine
    from desktop.window import run_desktop
    root=Path(args.data_dir).resolve()
    if root.exists() and any(root.iterdir()):raise ValueError('Use um perfil privado novo.')
    root.mkdir(parents=True);config.CONFIG_PATH=root/'private-config.json';config.CONFIG_PATH.write_text(json.dumps({'ai':{'mode':'none'}}))
    started=time.monotonic();result=dict(ok=False,screenInputsUsed=False,physicalDpiApproved=False,microphoneOpened=False,audioAudible=False)
    def command(argv):
        return subprocess.run(argv,check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    ff=str(resolve_ffmpeg());normal=root/'pixels.mp4';rotated=root/'rotated.mp4';sar=root/'sar.mp4'
    command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=960x540:r=30:d=2','-an','-c:v','libx264','-pix_fmt','yuv420p',str(normal)])
    command([ff,'-v','error','-display_rotation:v:0','90','-i',str(normal),'-c','copy',str(rotated)])
    command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=80x44:r=30:d=2','-vf','setsar=44/45','-an','-c:v','libx264','-pix_fmt','yuv420p',str(sar)])
    originals={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (normal,rotated,sar)}
    original_volume=QAudioOutput.setVolume
    def silent(output,_):original_volume(output,0);output.setMuted(True)
    QAudioOutput.setVolume=silent
    def ready(suite,engine,app):
        win=engine.rootObjects()[0];ctx=engine.rootContext();player=ctx.contextProperty('playerController');projects=ctx.contextProperty('projectController');warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(x.toString() for x in rows))
        def pump():QCoreApplication.processEvents();time.sleep(.002)
        def until(check):
            end=min(started+100,time.monotonic()+15)
            while time.monotonic()<end:
                if check():return
                pump()
            assert check(),'Condição de pixels não chegou no prazo.'
        def evaluate(owner,code):
            expr=QQmlExpression(QQmlEngine.contextForObject(owner),owner,code);value=expr.evaluate();assert not expr.hasError(),expr.error().toString()
            value=value[0] if isinstance(value,tuple) else value
            return value.toVariant() if hasattr(value,'toVariant') else value
        def zoom(index):
            box=win.findChild(QObject,'programZoomMode');box.setProperty('currentIndex',index)
            assert QMetaObject.invokeMethod(box,'activated',Q_ARG(int,index))
            for _ in range(10):pump()
        try:
            evaluate(win,'setupWizard.close()')
            for name in ('sourceMediaPlayer','multicamMediaPlayer'):
                audio=win.findChild(QObject,name).property('audioOutput');audio.setVolume(0);audio.setMuted(True)
            win.setWidth(1360);win.setHeight(880)
            pid=projects.createProject('Pixels do Programa');assert projects.openProject(pid)
            pane=win.findChild(QObject,'programPixelViewport');video=win.findChild(QObject,'programVideoOutput');sink=video.property('videoSink');monitor=win.findChild(QObject,'programMonitor')
            until(lambda:pane.property('width')>150 and pane.property('height')>100);result['initialViewport']=[pane.property('width'),pane.property('height')]
            project_path=suite._project_path(pid);before=hashlib.sha256(project_path.read_bytes()).hexdigest();rows=[]
            for path,w,h in [(normal,960,540),(rotated,540,960),(sar,80,45)]:
                assert player.playFile(str(path));until(lambda w=w,h=h:sink.videoFrame().isValid() and pane.property('imageWidth')==w and pane.property('imageHeight')==h)
                player._player.pause();until(lambda:not player.playing)
                # Capture the paused native frame and audio/decoder objects.
                frame=sink.videoFrame();pixels=frame.toImage();pts=frame.startTime();decoder=player._player;audio=player._audio
                dpr=pane.property('deviceScale');assert dpr>0
                for index,factor in [(1,1),(2,2)]:
                    zoom(index)
                    assert monitor.property('zoomMode')==('100%' if index==1 else '200%')
                    assert abs(pane.property('displayWidth')*dpr-w*factor)<.01
                    assert abs(pane.property('displayHeight')*dpr-h*factor)<.01
                    assert sink.videoFrame().startTime()==pts and sink.videoFrame().toImage()==pixels
                    assert player._player is decoder and player._audio is audio
                    mid=evaluate(pane,'pixelAt(width/2,height/2)')
                    assert abs(mid['x']-w/2)<=1 and abs(mid['y']-h/2)<=1
                if path==normal:
                    evaluate(pane,'panTo(40,20)');a=evaluate(pane,'pixelAt(width/2,height/2)');zoom(1);b=evaluate(pane,'pixelAt(width/2,height/2)')
                    # When the image fits an axis, clamping centers that axis.
                    for axis,dim,visible in [('x',w,pane.property('width')),('y',h,pane.property('height'))]:
                        target=a[axis] if dim/dpr>visible else dim/2
                        target=max(visible*dpr/2,min(dim-visible*dpr/2,target)) if dim/dpr>visible else dim/2
                        assert abs(b[axis]-target)<=1
                    zoom(2);evaluate(pane,'panTo(1e8,1e8)');assert pane.property('offsetX')<=max(0,pane.property('displayWidth')-pane.property('width'))+.01
                    evaluate(pane,'panTo(-20,-20)');assert pane.property('offsetX')==pane.property('offsetY')==0
                    evaluate(pane,'centerImage()');pump()
                zoom(0);assert pane.property('displayWidth')<=pane.property('width')+.01 and pane.property('displayHeight')<=pane.property('height')+.01
                assert evaluate(pane,'pixelAt(-1,0)')=={}
                rows.append(dict(path=str(path),imageWidth=w,imageHeight=h,dpr=dpr,ptsUs=pts,frameSize=[frame.width(),frame.height()],nativeFrameUnchangedByZoom=True))
            assert hashlib.sha256(project_path.read_bytes()).hexdigest()==before
            assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==v for p,v in originals.items())
            assert not warnings,warnings
            result.update(ok=True,cases=rows,projectSha256=before,originals=originals,qmlWarnings=warnings,deviceScale=pane.property('deviceScale'),zoomAndBoundsVerified=True,sourceGeometryRotationSarVerified=True,projectAndPausedFrameUnchanged=True)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
        finally:
            player._player.pause();ctx.contextProperty('mediaController').shutdown();ctx.contextProperty('multicamController').shutdown();win.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
