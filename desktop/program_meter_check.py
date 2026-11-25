"""Short silent own-window PCM meter journey with independent FFmpeg samples."""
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
        print(json.dumps(dict(ok=False, error=str(exc))))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE'] = 'Fusion'
    root = Path(data_dir).resolve()
    assert not root.exists() or not any(root.iterdir())
    root.mkdir(parents=True, exist_ok=True)
    os.environ['PEMARA_EDITOR_CONFIG'] = str(root/'config.json')
    (root/'config.json').write_text(json.dumps(dict(initialized=True,ai=dict(mode='none'))),encoding='utf-8')
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from PySide6.QtCore import QCoreApplication, QObject, QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate
    import numpy as np
    original = QAudioOutput.setVolume
    QAudioOutput.setVolume = lambda output, _value: original(output,0)
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    started = time.monotonic()
    result = dict(ok=False,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False)
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    def ready(suite,engine,app):
        window = engine.rootObjects()[0];ctx=engine.rootContext()
        player=ctx.contextProperty('playerController');media=ctx.contextProperty('mediaController')
        projects=ctx.contextProperty('projectController');timeline=ctx.contextProperty('timelineController')
        warnings=[];engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
        records=[]
        def until(predicate, seconds=35):
            end=min(started+180,time.monotonic()+seconds)
            while time.monotonic()<end:
                if predicate():return
                QCoreApplication.processEvents();time.sleep(.004)
            assert predicate(),'Condition timed out'
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            expression.evaluate();assert not expression.hasError(),expression.error().toString()
        def collect():
            value=player.audioLevels
            if value['active']:records.append(value)
        player.audioLevelsChanged.connect(collect)
        try:
            from desktop.controllers import decoder_acceleration
            for output_player in decoder_acceleration._PLAYERS.values():
                audio=output_player.audioOutput()
                if audio is not None:audio.setVolume(0);audio.setMuted(True)
            evaluate('setupWizard.close();abaMonitor=0;abaFerramentas=0')
            meter=window.findChild(QObject,'programAudioMeter');assert meter is not None
            source=root/'Estéreo á.mkv'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=30:d=3',
                     '-f','lavfi','-i',"aevalsrc=exprs='0.4*sin(2*PI*440*t)|0.2*sin(2*PI*880*t)':s=48000:d=3",
                     '-c:v','ffv1','-c:a','pcm_f32le',str(source)])
            pid=suite.create_project(ProjectCreate(name='Medidor real',width=854,height=480,fps=30))['projectId']
            aid=suite.add_local_file(pid,source)['assetId']
            project=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=3))
            cid=project['clips'][0]['clipId']
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            timeline.refresh();timeline.selectClip(cid)
            assert timeline.setClipVolume(cid,.5)
            preview=player.preview;preview._debounce.setInterval(20)
            player.refreshPreview();until(lambda:preview.state in ('ready','error'))
            assert preview.state=='ready',preview.message
            until(lambda:player.composedActive and not player._preroll)
            retained=root/'preview.mp4';shutil.copy2(preview._path,retained)
            raw=[]
            def observe(buffer):
                raw.append(dict(startUs=buffer.startTime(),durationUs=buffer.duration(),valid=buffer.isValid(),position=player._player.position(),state=str(player._player.playbackState())))
            player._audio_meter._output.audioBufferReceived.connect(observe)
            player.seekSequence(.25);until(lambda:not player._preroll)
            assert not player.audioLevels['active']
            player.setMuted(True)
            player.playSequence();until(lambda:len(records)>=12)
            player.pauseSequence()
            assert not player.audioLevels['active'] and player._audio.isMuted() and player._audio.volume()==0
            rows=list(records);records.clear()
            assert all(len(r['channels'])==2 for r in rows)
            expected=np.frombuffer(command([ff,'-v','error','-i',str(retained),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
            comparisons=[]
            for row in rows:
                first=round(row['startUs']*48000/1000000);count=row['frames']
                segment=expected[first:first+count]
                assert len(segment)==count and row['sampleRate']==48000
                measured=np.array([[c['peak'],c['rms']] for c in row['channels']])
                reference=np.stack([np.max(abs(segment),axis=0),np.sqrt(np.mean(segment.astype(float)**2,axis=0))],axis=1)
                error=float(np.max(abs(measured-reference)))
                assert error<.003,(error,measured.tolist(),reference.tolist(),row['startUs'])
                comparisons.append(dict(startUs=row['startUs'],frames=count,maximumAbsoluteError=error))
            mean_rms=np.mean([[c['rms'] for c in r['channels']] for r in rows],axis=0)
            assert abs(mean_rms[0]-.2/np.sqrt(2))<.005 and abs(mean_rms[1]-.1/np.sqrt(2))<.005,mean_rms.tolist()
            # Paused seeks and another decoder cannot populate Program levels.
            player.seekSequence(2);until(lambda:not player._preroll)
            other=QMediaPlayer();silent=QAudioOutput();silent.setVolume(0);silent.setMuted(True);other.setAudioOutput(silent)
            other.setSource(QUrl.fromLocalFile(str(source)));other.play()
            until(lambda:other.position()>300)
            assert not player.audioLevels['active'] and not records
            other.stop();other.setSource(QUrl());other.deleteLater();silent.deleteLater()
            player.playSequence();until(lambda:len(records)>4)
            player.stopSequence();assert not player.audioLevels['active']
            player.seekSequence(2.5);until(lambda:not player._preroll)
            player.playSequence();until(lambda:player._player.mediaStatus()==QMediaPlayer.EndOfMedia)
            assert not player.audioLevels['active']
            player._player.setSource(QUrl());assert not player.audioLevels['active']
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/'export')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
            exported=next((root/'export').glob('*.mp4'));files={}
            for name,path in [('source',source),('preview',retained),('export',exported)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(path)]))
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[name]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True)
            actual=np.frombuffer(command([ff,'-v','error','-i',str(exported),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
            assert len(actual)==len(expected)
            delta=float(np.sqrt(np.mean((actual.astype(float)-expected)**2)))
            assert delta<.003,delta
            assert not warnings,warnings
            result.update(ok=True,pcmCompared=True,channelSeparationVerified=True,preListeningGainVerified=True,
                transportResetVerified=True,otherPlayerIgnored=True,meterUiPresent=True,
                bufferComparisons=comparisons,meanRms=mean_rms.tolist(),previewExportRmsError=delta,
                meterScope=rows[0]['scope'],files=files,projectId=pid,qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,
                          rawBuffers=locals().get('raw',[]),meterRecords=records,
                          finalPlayerState=str(player._player.playbackState()),finalPosition=player._player.position())
        finally:
            player.audioLevelsChanged.disconnect(collect)
            media.shutdown();ctx.contextProperty('multicamController').shutdown()
            player.pauseSequence();window.close();app.quit()
    try:
        code=run_desktop(root/'data',on_ready=ready)
    finally:
        QAudioOutput.setVolume=original
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result));return 0 if result['ok'] else 1
