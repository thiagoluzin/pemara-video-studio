"""Real composed J/K/L transport with captured frames and silent audio output."""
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
        print(json.dumps({'ok':False,'mode':'transport-check','error':str(exc)}))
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
    result={'ok':False,'mode':'transport-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    # Preserve actual mute/unmute semantics while making every private output
    # silent. This guard exists only in this explicit QA process.
    def silent_volume(output,_value):
        original_volume(output,0)
    QAudioOutput.setVolume=silent_volume

    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def ready(suite,engine,app):
        window=engine.rootObjects()[0]
        ctx=engine.rootContext()
        player=ctx.contextProperty('playerController')
        timeline=ctx.contextProperty('timelineController')
        projects=ctx.contextProperty('projectController')
        warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        frames=[]
        phase='setup'
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expression.evaluate()
            assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def pump():
            QCoreApplication.processEvents()
            time.sleep(.004)
        def until(predicate,seconds=35):
            deadline=min(started+180,time.monotonic()+seconds)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError({'phase':phase,'time':player.sequenceTime,'preview':player.preview.state,'lastFrames':frames[-4:]})
        def observe(frame):
            if not frame.isValid():return
            image=frame.toImage()
            if image.isNull():return
            color=image.pixelColor(image.width()//2,image.height()//2)
            rgb=[color.red(),color.green(),color.blue()]
            kind='red' if rgb[0]>100 and rgb[2]<40 else 'blue' if rgb[2]>100 and rgb[0]<40 else 'black' if max(rgb)<35 else 'other'
            frames.append({'phase':phase,'ptsUs':frame.startTime(),'timeline':player.sequenceTime,'rgb':rgb,'color':kind,'wall':time.monotonic()-started})
        def cue(point,color):
            before=len(frames)
            player.pauseSequence()
            evaluate(f'irParaTempo({point})')
            until(lambda:len(frames)>before and frames[-1]['color']==color and not player._preroll)
            assert player._audio.volume()==0
        def action(name):
            evaluate('executeCommand('+json.dumps(name)+')')
        try:
            evaluate('setupWizard.close(); abaMonitor=0')
            pid=suite.create_project(ProjectCreate(name='Transporte real',width=320,height=240,fps=24))['projectId']
            for number,(color,hz,at) in enumerate([('red',440,0),('blue',880,1.5)]):
                source=root/f'{number}-{color}.mp4'
                command([ff,'-v','error','-f','lavfi','-i',f'color={color}:s=320x240:r=24:d=1',
                         '-f','lavfi','-i',f'sine=frequency={hz}:sample_rate=48000:duration=1',
                         '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(source)])
                asset=suite.add_local_file(pid,source)
                suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',
                    assetId=asset['assetId'],sourceStart=0,sourceEnd=1,timelineStart=at))
            assert projects.openProject(pid)
            timeline.refresh()
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            player.videoSink.videoFrameChanged.connect(observe)
            until(lambda:player.preview.state=='ready' and player.composedActive)
            original=suite.get_project(pid)['clips']
            history=timeline.historyIndex
            indicator=window.findChild(QObject,'transportSpeedIndicator')
            assert indicator is not None
            rates=[]
            for direction in (-1,1):
                for rate,presses in [(1,1),(2,2),(4,3)]:
                    phase='cue'
                    cue(2.4 if direction<0 else .1,'blue' if direction<0 else 'red')
                    phase=f'rate-{direction}-{rate}'
                    name='playback.jkl_reverse' if direction<0 else 'playback.jkl_forward'
                    for _ in range(presses):action(name)
                    label=('−' if direction<0 else '')+str(rate)+'×'+(' · sem áudio' if direction<0 else '')
                    assert player.transportLabel==label and indicator.property('text')==label
                    if direction<0:assert player._audio.isMuted()
                    before=player.sequenceTime
                    clock=time.monotonic()
                    while time.monotonic()-clock<.32:pump()
                    elapsed=time.monotonic()-clock
                    after=player.sequenceTime
                    deviation=abs(after-(before+direction*rate*elapsed))
                    assert deviation<1/24+.1*rate, (phase,before,after,elapsed,deviation)
                    rates.append({'direction':direction,'rate':rate,'label':label,'start':before,'end':after,
                                  'elapsed':elapsed,'deviation':deviation,'backendRate':player._player.playbackRate()})
                    action('playback.pause')
                    assert not player.sequencePlaying and player.transportLabel==''
                    assert player._player.playbackRate()==1 and player._audio.volume()==0
            phase='cue'
            cue(0,'red')
            phase='forward'
            action('playback.jkl_forward')
            until(lambda:not player.sequencePlaying and player.sequenceTime>=2.49,8)
            assert {r['color'] for r in frames if r['phase']=='forward'} >= {'red','black','blue'}
            phase='reverse'
            action('playback.jkl_reverse')
            assert player._audio.isMuted()
            until(lambda:not player.sequencePlaying and player.sequenceTime==0,8)
            assert {r['color'] for r in frames if r['phase']=='reverse'} >= {'red','black','blue'}
            assert player.transportLabel=='' and player._player.playbackRate()==1
            assert suite.get_project(pid)['clips']==original and timeline.historyIndex==history
            preview=root/'preview-retained.mp4'
            shutil.copy2(player.preview._path,preview)
            phase='export'
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'))
            files={}
            for label,path in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(path)]))
                video=next(item for item in info['streams'] if item['codec_type']=='video')
                assert int(video['nb_frames'])==60 and abs(float(video['duration'])-2.5)<.01
                raw=command([ff,'-v','error','-i',str(path),'-an','-vf','scale=1:1','-pix_fmt','rgb24','-f','rawvideo','-'])
                pixels=[tuple(raw[i:i+3]) for i in range(0,len(raw),3)]
                assert len(pixels)==60
                assert all(r>100 and b<40 for r,g,b in pixels[:24])
                assert all(max(pixel)<35 for pixel in pixels[24:36])
                assert all(b>100 and r<40 for r,g,b in pixels[36:])
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'frames':60,'red':24,'black':12,'blue':24,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            result.update(ok=True,projectId=pid,rates=rates,frames=frames,files=files,
                          historyUnchanged=True,outputVolume=player._audio.volume(),qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),phase=phase,frames=frames,qmlWarnings=warnings)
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
