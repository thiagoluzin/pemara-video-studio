"""Private real codec/decode attribution journey; no native input or audible audio."""
from __future__ import annotations
import hashlib,json,os,subprocess,time,traceback
from pathlib import Path

def run(data_dir):
    try:return _run(data_dir)
    except Exception as exc:
        traceback.print_exc();print(json.dumps(dict(ok=False,error=str(exc))));return 1

def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    root=Path(data_dir).resolve()
    assert not root.exists() or not any(root.iterdir())
    root.mkdir(parents=True,exist_ok=True)
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    (root/'config.json').write_text(json.dumps(dict(initialized=True,ai=dict(mode='none'))),encoding='utf-8')
    from app.bootstrap import resolve_ffmpeg,resolve_ffprobe
    from desktop.controllers import decoder_acceleration as monitor
    raw=[];handler=monitor._message_handler
    def capture(mode,context,message):
        if str(context.category or '')==monitor._CATEGORY:raw.append(message)
        return handler(mode,context,message)
    monitor._message_handler=capture
    from PySide6.QtCore import QCoreApplication,QObject,QUrl
    from PySide6.QtMultimedia import QAudioOutput
    from desktop.window import run_desktop
    original_volume=QAudioOutput.setVolume
    QAudioOutput.setVolume=lambda output,_value:original_volume(output,0)
    ff,probe=resolve_ffmpeg(),resolve_ffprobe();started=time.monotonic()
    result=dict(ok=False,mode='decoder-scope-check',screenInputsUsed=False,microphoneUsed=False,audioPlayed=False,forcedSoftware=os.environ.get('QT_FFMPEG_DECODING_HW_DEVICE_TYPES')==',')
    def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext();player=ctx.contextProperty('playerController');warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
        def until(predicate):
            end=min(started+200,time.monotonic()+20)
            while time.monotonic()<end:
                if predicate():return
                QCoreApplication.processEvents();time.sleep(.005)
            assert predicate(),'Condition timed out'
        def progress(stage):(root/'progress.json').write_text(json.dumps(dict(stage=stage,seconds=time.monotonic()-started)),encoding='utf-8')
        try:
            for media in monitor._PLAYERS.values():
                audio=media.audioOutput()
                if audio is not None:audio.setVolume(0);audio.setMuted(True)
            assert len(monitor._PLAYERS)==5,len(monitor._PLAYERS)
            sink=player._player.videoSink();observed=[];files={}
            base=root/'cores á.mkv'
            cmd([ff,'-v','error','-f','lavfi','-i','color=red:s=320x180:r=30:d=1','-f','lavfi','-i','color=green:s=320x180:r=30:d=1',
                '-f','lavfi','-i','color=blue:s=320x180:r=30:d=1','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=3',
                '-filter_complex','[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]','-map','[v]','-map','3:a','-c:v','ffv1','-c:a','pcm_s16le',str(base)])
            variants=[('h264.mp4',['-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac']),
                ('hevc10.mp4',['-c:v','libx265','-pix_fmt','yuv420p10le','-x265-params','log-level=error:pools=1','-c:a','aac']),
                ('h264.mov',['-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac']),('cores á.mkv',None)]
            if result['forcedSoftware']:variants=variants[:1]
            for label,encoding in variants:
                progress(label);path=root/label
                if encoding:cmd([ff,'-v','error','-i',str(base),*encoding,str(path)])
                info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));video=next(r for r in info['streams'] if r['codec_type']=='video')
                cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True)
                marker=len(raw);assert player.playFile(str(path))
                until(lambda:sink.videoFrame().isValid() and player._player.position()>30 and player.decoderAccelerationState in ('hardware','software'))
                player.pause();seeks=[]
                for target in (1.5,2.5,.5):
                    player.seek(round(target*1000)+1)
                    until(lambda target=target:sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-target*1e6)<1000)
                    frame=sink.videoFrame();image=frame.toImage();assert not image.isNull()
                    color=image.pixelColor(image.width()//2,image.height()//2)
                    rgb=[color.red(),color.green(),color.blue()]
                    oracle=list(cmd([ff,'-v','error','-ss',str(target),'-i',str(path),'-frames:v','1','-vf','scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']))
                    error=max(abs(a-b) for a,b in zip(rgb,oracle,strict=True));assert error<=6,(label,target,rgb,oracle,error)
                    seeks.append(dict(requested=target,pts=frame.startTime()/1e6,rgb=rgb,referenceRgb=oracle,error=error))
                state=player.decoderAccelerationState;detail=player.decoderAccelerationDetail
                assert state in ('hardware','software') and 'independente' in detail
                if result['forcedSoftware'] or label.endswith('mkv'):assert state=='software',state
                observed.append(dict(file=label,codec=video['codec_name'],pixelFormat=video['pix_fmt'],state=state,detail=detail,seeks=seeks,qtDiagnostics=raw[marker:]))
            if not result['forcedSoftware']:
                progress('concurrent-players');source=window.findChild(QObject,'sourceMediaPlayer')
                source.setSource(QUrl.fromLocalFile(str(root/'h264.mp4')));source.play()
                until(lambda:source.position()>50)
                assert len(monitor._active_players())==2
                assert player.decoderAccelerationState=='unknown' and 'vários players' in player.decoderAccelerationDetail
                ambiguous=player.decoderAccelerationDetail;source.pause();source.setSource(QUrl())
                assert player.playFile(str(root/'h264.mp4'))
                until(lambda:player.decoderAccelerationState in ('hardware','software') and player._player.position()>50)
                result.update(concurrentAttributionRefused=True,ambiguityDetail=ambiguous,recoveredSingleState=player.decoderAccelerationState)
            assert not warnings,warnings
            result.update(ok=True,codecSeekVerified=True,decodeStateVerified=True,softwareFallbackVerified=any(r['state']=='software' for r in observed),registeredPlayers=len(monitor._PLAYERS),observed=observed,files=files,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,rawDiagnostics=raw)
        finally:
            for media in tuple(monitor._PLAYERS.values()):media.stop();media.setSource(QUrl())
            ctx.contextProperty('mediaController').shutdown();ctx.contextProperty('multicamController').shutdown();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume;monitor._message_handler=handler
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result,ensure_ascii=True));return 0 if result['ok'] else 1
