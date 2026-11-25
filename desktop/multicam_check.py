"""Synchronized Multicam handoff, active monitor ownership and quiet decoded media."""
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
        print(json.dumps({'ok':False,'mode':'multicam-check','error':str(exc)}))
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
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate
    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'multicam-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    def silent(output,_value):original_volume(output,0)
    QAudioOutput.setVolume=silent
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        import numpy as np
        from PySide6.QtMultimedia import QAudioBufferOutput,QAudioFormat
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        player=ctx.contextProperty('playerController');timeline=ctx.contextProperty('timelineController')
        projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        multicam=ctx.contextProperty('multicamController');transport=multicam.transport
        frames=[];checks=[];warnings=[];buffers=[]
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
            raise TimeoutError({'position':transport.position,'mode':transport._mode,'busy':transport.busy,'loading':transport._loading,'seeking':transport._seeking,'nativeMessage':transport._native.message,'checks':checks})
        def press(key,modifier=Qt.NoModifier):
            window.requestActivate();until(lambda:app.focusWindow()==window)
            evaluate('contentItem.forceActiveFocus()')
            for kind in [QEvent.KeyPress,QEvent.KeyRelease]:QCoreApplication.sendEvent(window,QKeyEvent(kind,key,modifier))
            deadline=time.monotonic()+.03
            while time.monotonic()<deadline:pump()
        def seek(point):
            assert transport.seek(point)
            until(lambda:not transport.busy and abs(transport.position-point)<.002)
        def frequency():
            pcm=np.concatenate([row[0] for row in buffers]);rate=buffers[0][1]
            return float(np.fft.rfftfreq(len(pcm),1/rate)[np.argmax(abs(np.fft.rfft(pcm)))])
        def receive(buffer):
            if buffer.isValid():
                fmt=buffer.format()
                dtype={QAudioFormat.Int16:'<i2',QAudioFormat.Int32:'<i4',QAudioFormat.Float:'<f4',QAudioFormat.UInt8:'u1'}[fmt.sampleFormat()]
                samples=np.frombuffer(bytes(buffer.constData()),dtype=dtype).reshape(-1,fmt.channelCount())[:,0].copy()
                buffers.append((samples,fmt.sampleRate()))
        try:
            evaluate('setupWizard.close();abaMonitor=2')
            multi=window.findChild(QObject,'multicamMediaPlayer')
            audio=multi.property('audioOutput');audio.setProperty('volume',0.0);audio.setProperty('muted',False)
            raw_source=window.findChild(QObject,'sourceMediaPlayer').property('audioOutput')
            raw_source.setProperty('volume',0.0);raw_source.setProperty('muted',True)
            assert audio.property('volume')==raw_source.property('volume')==0
            transport.frameConfirmed.connect(frames.append)
            pid=suite.create_project(ProjectCreate(name='Multicam sincronizado',width=854,height=480,fps=30))['projectId']
            folder=root/'São Paulo # 100%';folder.mkdir();ids=[]
            for index,color,fps,hz in [(0,'red',10,440),(1,'blue',20,880)]:
                path=folder/f'Câmera {index+1}.mkv'
                command([ff,'-v','error','-f','lavfi','-i',f'color={color}:s=320x240:r={fps}:d=4',
                    '-f','lavfi','-i',f'sine=frequency={hz}:sample_rate=48000:duration=4',
                    '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=4',
                    '-map','0:v','-map','1:a','-map','2:a','-c:v','ffv1','-c:a','pcm_s16le',str(path)])
                ids.append(suite.add_local_file(pid,path)['assetId'])
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=ids[0],sourceStart=0,sourceEnd=2))
            assert projects.openProject(pid);media.refresh()
            until(lambda:not media._backfill_pending)
            assert multicam.createMulticam(ids,'Câmeras sincronizadas','marker',{ids[0]:1,ids[1]:0})
            evaluate('abaMonitor=2;irParaTempo(.5)')
            timeline.selectClip(suite.get_project(pid)['clips'][0]['clipId']);selected=timeline.selectedClipId
            until(lambda:transport.available and not transport.busy)
            before=suite._project_path(pid).read_bytes();cursor=timeline.playhead
            output=QAudioBufferOutput(multi);multi.setAudioBufferOutput(output);output.audioBufferReceived.connect(receive)
            assert evaluate('multicamMonitor.selectAudio(1)')
            until(lambda:not transport.busy and multi.property('activeAudioTrack')==1)
            press(Qt.Key_Space)
            until(lambda:buffers and sum(len(row[0]) for row in buffers)>=24000)
            press(Qt.Key_K)
            assert abs(frequency()-660)<5
            checks.append({'audioOrdinal':1,'decodedHz':frequency(),'volume':audio.property('volume')})
            seek(1.5);press(Qt.Key_L);until(lambda:transport.position>1.65)
            point=transport.position;buffers.clear();press(Qt.Key_2)
            until(lambda:multicam.activeAngleId==multicam.angles[1]['angleId'] and not transport.busy and multi.property('playing'))
            assert transport.position>=point-.06
            assert abs(transport.position-(multi.property('position')/1000+1))<.11
            image=multi.videoSink().videoFrame().toImage();assert not image.isNull()
            pixel=image.pixelColor(image.width()//2,image.height()//2)
            assert pixel.blue()>200 and pixel.red()<30
            until(lambda:buffers and sum(len(row[0]) for row in buffers)>=24000)
            assert abs(frequency()-880)<5
            checks.append({'liveAngle':2,'offset':1,'decodedHz':frequency(),'pixel':[pixel.red(),pixel.green(),pixel.blue()]})
            evaluate('abaMonitor=1');until(lambda:not transport.playing and not multi.property('playing'))
            point=transport.position;angle=multicam.activeAngleId
            evaluate('abaMonitor=0;abaMonitor=2')
            deadline=time.monotonic()+.1
            while time.monotonic()<deadline:pump()
            assert abs(transport.position-point)<.002 and multicam.activeAngleId==angle
            assert timeline.playhead==cursor and timeline.selectedClipId==selected
            seek(1.5);assert transport.step(1)
            until(lambda:not transport.busy and abs(transport.position-1.55)<.002)
            assert multi.videoSink().videoFrame().startTime()==550000
            multicam.refresh();until(lambda:not transport.busy)
            assert multicam.activeAngleId==angle
            checks.append({'monitorHandoff':True,'selectedClipId':selected,'hiddenCursor':cursor,'ptsUs':550000,'globalPosition':1.55,'refreshPreservedAngle':True})
            seek(.9);assert not transport.frameVisible
            press(Qt.Key_L);until(lambda:transport.frameVisible and transport.position>=1)
            press(Qt.Key_K);seek(4.8)
            multicam.activateAngleIndex(0);until(lambda:not transport.busy)
            assert not transport.frameVisible and abs(transport.position-4.8)<.002
            press(Qt.Key_L);until(lambda:not transport.playing)
            assert transport.position==5
            press(Qt.Key_J);until(lambda:transport.frameVisible and transport.position<4)
            press(Qt.Key_K);until(lambda:not transport.busy)
            assert multi.property('playbackRate')==1 and not audio.property('muted')
            checks.append({'leadingGap':True,'trailingGap':True,'end':5,'reverseBackIntoMedia':True,'rateAndMuteRestored':True})
            assert suite._project_path(pid).read_bytes()==before
            multi.setAudioBufferOutput(None)
            evaluate('abaMonitor=0');player.preview._debounce.setInterval(20);player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output_file=next((root/'out').glob('*.mp4'));files={}
            for name,file in [('preview',preview),('export',output_file)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(file)]))
                video=next(s for s in info['streams'] if s['codec_type']=='video')
                assert video['codec_name']=='h264' and int(video['nb_frames'])==60 and abs(float(video['duration'])-2)<.01
                if name=='export':assert (video['width'],video['height'])==(854,480)
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                hz=float(np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(abs(np.fft.rfft(pcm)))])
                assert abs(hz-440)<5
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[name]={'path':str(file),'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'frames':60,'duration':2,'audioHz':hz,'fullDecode':True,'ffprobe':info}
            assert audio.property('volume')==raw_source.property('volume')==player._audio.volume()==0
            assert not warnings,warnings
            result.update(ok=True,checks=checks,frames=frames,files=files,outputVolumes=[0,0,0],qmlWarnings=warnings,
                timelineUnchanged=True,monitorAudioHz=[660,880],exportScope='Unchanged seed timeline, not Multicam cut application or master-audio policy.')
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,frames=frames,qmlWarnings=warnings)
        finally:
            transport.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
