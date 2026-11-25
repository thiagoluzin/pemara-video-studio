"""Relation-aware Sync Lock deletion, history and real silent media journey."""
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
        print(json.dumps({'ok':False,'mode':'sync-scope-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication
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
    result={'ok':False,'mode':'sync-scope-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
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
        from editor_core.common import SourceAVAssembly, ClipPatch
        window=engine.rootObjects()[0]
        ctx=engine.rootContext()
        player=ctx.contextProperty('playerController')
        timeline=ctx.contextProperty('timelineController')
        projects=ctx.contextProperty('projectController')
        warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        def pump():
            QCoreApplication.processEvents()
            time.sleep(.004)
        def until(predicate):
            deadline=min(started+150,time.monotonic()+40)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError('Private Sync Lock journey did not complete')
        try:
            expr=QQmlExpression(QQmlEngine.contextForObject(window),window,'setupWizard.close(); abaMonitor=0')
            expr.evaluate()
            assert not expr.hasError(),expr.error().toString()
            pid=suite.create_project(ProjectCreate(name='Sync Lock: membros independentes',width=854,height=480,fps=30))['projectId']
            source=root/'red-portuguese.mp4'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2',
                '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-metadata:s:a:0','language=por','-shortest',str(source)])
            asset=suite.add_local_file(pid,source)
            def add(track,at):
                old={c['clipId'] for c in suite.get_project(pid)['clips']}
                project=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track=track,
                    mediaComponent='audio' if track=='voice' else None,assetId=asset['assetId'],sourceStart=0,sourceEnd=1,timelineStart=at))
                return next(c['clipId'] for c in project['clips'] if c['clipId'] not in old)
            head=add('video',0)
            old={c['clipId'] for c in suite.get_project(pid)['clips']}
            project=suite.assemble_source_av(pid,SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
                assetId=asset['assetId'],audioTrackId='voice',sourceStart=0,sourceEnd=1,atSeconds=2))
            pair={c['clipId'] for c in project['clips'] if c['clipId'] not in old}
            unrelated=add('voice',4)
            suite.patch_clip(pid,unrelated,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],locked=True))
            before=suite.get_project(pid)['clips']
            assert projects.openProject(pid)
            timeline.refresh()
            history=timeline.historyIndex
            timeline.selectClip(head)
            assert timeline.rippleDeleteSelected()
            after=suite.get_project(pid)['clips']
            assert timeline.historyIndex==history+1
            assert {c['timelineStart'] for c in after if c['clipId'] in pair}=={1}
            assert next(c for c in after if c['clipId']==unrelated)==next(c for c in before if c['clipId']==unrelated)
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==before
            assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==after
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            assert player._audio.volume()==0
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
                audio=[item for item in info['streams'] if item['codec_type']=='audio']
                assert int(video['nb_frames'])==150 and abs(float(video['duration'])-5)<.01
                assert len(audio)==1 and audio[0]['codec_name']=='aac'
                if label=='export':assert (video['width'],video['height'])==(854,480)
                raw=command([ff,'-v','error','-i',str(path),'-an','-vf','scale=1:1','-pix_fmt','rgb24','-f','rawvideo','-'])
                pixels=np.frombuffer(raw,np.uint8).reshape(-1,3)
                assert len(pixels)==150 and np.all(pixels[30:60,0]>100) and np.all(pixels[30:60,1:]<40)
                assert np.all(pixels[:30]<35) and np.all(pixels[60:]<35)
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(path),'-vn','-ar','16000','-ac','1','-f','f32le','-']),dtype='<f4')
                measurements=[]
                for point,tone in [(.5,False),(1.5,True),(2.5,False),(4.5,True)]:
                    chunk=pcm[int((point-.1)*16000):int((point+.1)*16000)]
                    assert len(chunk)==3200
                    rms=float(np.sqrt(np.mean(chunk**2)))
                    hz=float(np.abs(np.fft.rfft(chunk)).argmax()*16000/len(chunk))
                    assert (rms>.05 and abs(hz-660)<5) if tone else rms<.001,(point,rms,hz)
                    measurements.append({'time':point,'rms':rms,'peakHz':hz})
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'frames':150,'redFrames':30,'blackFrames':120,'measurements':measurements,'ffprobe':info,'fullDecode':True}
            assert not warnings,warnings
            result.update(ok=True,projectId=pid,files=files,historyAtomic=True,undoRedo=True,
                pairStart=1,independentLockedAudioStart=4,qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings)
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
