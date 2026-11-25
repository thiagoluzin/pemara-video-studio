"""Silent own-EXE journey: regional file cache, global transport and media."""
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
    os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_CONTROLS_STYLE='Fusion')
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from editor_suite import ClipCreate, ProjectCreate, RegionPatch, RenderCreate
    root = Path(data_dir).resolve()
    if root.exists() and any(root.iterdir()):
        raise ValueError('Use um perfil privado novo.')
    root.mkdir(parents=True)
    os.environ['PEMARA_EDITOR_CONFIG'] = str(root/'config.json')
    (root/'config.json').write_text(json.dumps({'initialized':True,'ai':{'mode':'none'}}),encoding='utf-8')
    from desktop.window import run_desktop
    import numpy as np
    started = time.monotonic()
    ff, probe = str(resolve_ffmpeg()), str(resolve_ffprobe())
    result = dict(ok=False, screenInputsUsed=False, microphoneUsed=False, audioPlayed=False,
                  physicalUiApproved=False, regionalSegmentReuse=False)
    volume = QAudioOutput.setVolume
    QAudioOutput.setVolume = lambda output, value: volume(output,0)
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()

    def command(argv):
        p = subprocess.run(argv,capture_output=True,timeout=45,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        assert not p.returncode and not p.stderr.strip(),p.stderr.decode(errors='replace')[-2000:]
        return p.stdout

    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        timeline=ctx.contextProperty('timelineController');player=ctx.contextProperty('playerController')
        warnings=[];engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        def evaluate(code):
            expr=QQmlExpression(QQmlEngine.contextForObject(window),window,code);value=expr.evaluate()
            assert not expr.hasError(),expr.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def until(check):
            end=min(started+240,time.monotonic()+35)
            while time.monotonic()<end:
                if check():return
                QCoreApplication.processEvents();time.sleep(.005)
            assert check(),'Prazo excedido na prévia regional.'
        def toggle(enabled):
            control=window.findChild(QObject,'regionPreviewOnly');assert control is not None
            control.setProperty('checked',enabled)
            assert QMetaObject.invokeMethod(control,'toggled')
        def preview_ready():
            player.refreshPreview();until(lambda:player.preview.state in ('ready','error'))
            assert player.preview.state=='ready',player.preview.message
            assert player._composed_meta['sourceKey']==player.preview._identity
        def cue(point):
            player.seekSequence(point)
            until(lambda:player.composedActive and not player._preroll and player._player.videoSink().videoFrame().isValid()
                  and abs(player._player.videoSink().videoFrame().startTime()-player._paused_preview_target(point)[1])<100)
            return dict(timeline=player.sequenceTime,localPtsUs=player._player.videoSink().videoFrame().startTime())
        def retain(label):
            path=root/(label+'.mp4');shutil.copy2(player.preview._path,path)
            command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
            info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(path)]))
            frames=np.frombuffer(command([ff,'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,240,320,3)
            return path,frames,dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,metadata=dict(player._composed_meta))
        try:
            evaluate('setupWizard.close();abaMonitor=0')
            source=root/'source.mkv'
            command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=30:d=4',
                '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=4',
                '-c:v','ffv1','-c:a','pcm_s16le',str(source)])
            original=sha(source)
            pid=suite.create_project(ProjectCreate(name='Prévia regional',width=320,height=240,fps=30))['projectId']
            asset=suite.add_local_file(pid,source)
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
            p=suite.set_region(pid,RegionPatch(expectedRevision=p['revision'],regionIn=1.015,regionOut=2.985))
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            player.preview._debounce.setInterval(20);player.setMuted(True)
            preview_ready();cue(.5)
            full_path,full,full_record=retain('full')
            assert len(full)==120
            p=suite.get_project(pid);revision=p['revision'];model_sha=sha(suite._project_dir(pid)/'project.json')
            toggle(True);preview_ready();assert player.preview.regionOnly
            first=cue(1.5)
            regional_path,regional,regional_record=retain('region')
            metadata=regional_record['metadata']
            assert metadata['outputStart']==31/30 and metadata['outputEnd']==3
            assert len(regional)==59 and 'segmentCache' not in metadata
            errors=np.abs(regional.astype('int16')-full[31:90].astype('int16')).mean(axis=(1,2,3))
            assert errors.max()<6,errors.max()
            assert first['timeline']==1.5 and abs(first['localPtsUs']-466667)<100
            player.seekSequence(.5);assert not player.composedActive and player._player.source().isEmpty()
            assert not player.programOutput._last_frame.isValid()
            player.playSequence();assert abs(player.sequenceTime-31/30)<1e-6
            until(lambda:player.sequenceTime>1.2);player.pauseSequence()
            cue(2.9);player.playSequence();until(lambda:not player.sequencePlaying)
            assert player.sequenceTime==3 and player.sequenceDuration==4
            player.seekSequence(3.5);assert not player.composedActive and player._player.source().isEmpty()
            assert player.jklReverse();assert 2.9<player.sequenceTime<3
            player._advance_reverse(3);assert not player.sequencePlaying and abs(player.sequenceTime-31/30)<1e-6
            toggle(False);preview_ready();assert player.preview.compositionCacheHit
            assert sha(player.preview._path)==sha(full_path)
            toggle(True);preview_ready();assert player.preview.compositionCacheHit
            assert sha(player.preview._path)==sha(regional_path)
            assert sha(suite._project_dir(pid)/'project.json')==model_sha
            assert not (suite._preview_dir(pid)/'segments').exists()
            cue(2)
            # Changing marks creates a distinct window, never aliases the old one.
            p=suite.set_region(pid,RegionPatch(expectedRevision=suite.get_project(pid)['revision'],regionIn=2,regionOut=3))
            timeline.refresh();preview_ready();cue(2.5)
            _,changed,changed_record=retain('region-changed')
            assert len(changed)==30 and changed_record['metadata']['outputStart']==2
            errors_changed=np.abs(changed.astype('int16')-full[60:90].astype('int16')).mean(axis=(1,2,3))
            assert errors_changed.max()<6
            # Region selection is preview-only; ordinary export remains the full timeline.
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],resolution='480p',outputDir=str(root/'export')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
            exported=next((root/'export').glob('*.mp4'))
            command([ff,'-v','error','-xerror','-i',str(exported),'-f','null','-'])
            info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(exported)]))
            assert next(s for s in info['streams'] if s['codec_type']=='video')['nb_frames']=='120'
            frequencies=[]
            for path in (regional_path,root/'region-changed.mp4',exported):
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')[4800:40000]
                frequency=float(np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(abs(np.fft.rfft(pcm)))])
                assert abs(frequency-660)<2 and .08<float(np.sqrt(np.mean(pcm**2)))<.10
                frequencies.append(frequency)
            # A real crossfade shortens output time. Its clock and region
            # must remain distinct from the chronological sequence ruler.
            second=suite.create_project(ProjectCreate(name='Região com transição',width=320,height=240,fps=30))
            pid2=second['projectId'];a=suite.add_local_file(pid2,source)
            p=suite.add_clip(pid2,ClipCreate(expectedRevision=suite.get_project(pid2)['revision'],track='video',assetId=a['assetId'],sourceEnd=2))
            p=suite.add_clip(pid2,ClipCreate(expectedRevision=p['revision'],track='video',assetId=a['assetId'],sourceStart=2,sourceEnd=4,timelineStart=2,transitionIn={'type':'fade','duration':.5}))
            suite.set_region(pid2,RegionPatch(expectedRevision=p['revision'],regionIn=1.615,regionOut=3.485))
            assert projects.openProject(pid2)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            toggle(False);preview_ready();cue(.5)
            _,transition_full,transition_full_record=retain('transition-full')
            assert len(transition_full)==105
            toggle(True);preview_ready()
            transition_cue=cue(2.5)
            _,transition_region,transition_region_record=retain('transition-region')
            assert len(transition_region)==41
            assert transition_region_record['metadata']['outputStart']==49/30
            assert transition_region_record['metadata']['outputEnd']==3
            assert abs(transition_cue['localPtsUs']-366667)<100
            transition_errors=np.abs(transition_region.astype('int16')-transition_full[49:90].astype('int16')).mean(axis=(1,2,3))
            assert transition_errors.max()<6,transition_errors.max()
            player.seekSequence(3.5);player.jklReverse();player._advance_reverse(5)
            # In the overlap, inverse timeMap uses the later clip, as the
            # full preview does: chronological 2.1333 -> output 1.6333.
            assert not player.sequencePlaying and abs(player.sequenceTime-64/30)<1e-6
            assert abs(player._preview_output_time(player.sequenceTime))<1e-6
            assert player.composedActive
            assert sha(source)==original and not warnings,warnings
            result.update(ok=True,files=[full_record,regional_record,changed_record,transition_full_record,transition_region_record,
                dict(path=str(exported),sha256=sha(exported),ffprobe=info,fullDecode=True)],
                initialProjectRevision=revision,initialProjectSha256=model_sha,originals={str(source):original},
                qmlToggleVerified=True,globalClockVerified=True,outsideRegionCleared=True,
                playAndReverseBoundsVerified=True,wholeFileCacheReuseVerified=True,changedMarksVerified=True,
                fullExportUnaffected=True,crossfadeRegionVerified=True,maximumRgbError=float(max(errors.max(),errors_changed.max(),transition_errors.max())),
                frequencies=frequencies,pausedCue=first,qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,
                previewState=player.preview.state,previewMessage=player.preview.message)
        finally:
            media.shutdown();ctx.contextProperty('multicamController').shutdown()
            player.pauseSequence();window.close();app.quit()
    try:
        code=run_desktop(root/'data',on_ready=ready)
    finally:
        QAudioOutput.setVolume=volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
