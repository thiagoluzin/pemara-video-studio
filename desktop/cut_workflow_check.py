"""One private, silent journey through the actual drop indication and render."""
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
        print(json.dumps({'ok': False, 'mode': 'cut-workflow-check', 'error': str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE'] = 'Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, RenderCreate, SourceAVAssembly, ClipPatch
    from editor_core.av_links import validate_project
    root = Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    result = dict(ok=False, mode='cut-workflow-check', screenInputsUsed=False,
                  microphoneUsed=False, audioPlayed=False, physicalDragApproved=False)
    original_volume = QAudioOutput.setVolume

    def silent(output, _value):
        original_volume(output, 0)
    QAudioOutput.setVolume = silent

    def command(args):
        return subprocess.run(args, check=True, capture_output=True, timeout=40,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def ready(suite, engine, app):
        import numpy as np
        window = engine.rootObjects()[0]
        ctx = engine.rootContext()
        projects = ctx.contextProperty('projectController')
        media = ctx.contextProperty('mediaController')
        timeline = ctx.contextProperty('timelineController')
        player = ctx.contextProperty('playerController')
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))

        def evaluate(code):
            expression = QQmlExpression(QQmlEngine.contextForObject(window), window, code)
            value = expression.evaluate()
            assert not expression.hasError(), expression.error().toString()
            return value[0] if isinstance(value, tuple) else value

        def until(predicate):
            deadline = min(started + 180, time.monotonic() + 30)
            while time.monotonic() < deadline:
                if predicate():
                    return
                QCoreApplication.processEvents()
                time.sleep(.004)
            assert predicate(), 'Condição não chegou no prazo'

        def item(name):
            def walk(node):
                if node.objectName() == name:
                    return node
                for child in getattr(node, 'childItems', lambda: [])():
                    found = walk(child)
                    if found is not None:
                        return found
                return None
            found = walk(window.contentItem())
            assert found is not None, name
            return found

        def digest(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        try:
            evaluate('setupWizard.close();abaMonitor=0')
            for name in ['sourceMediaPlayer', 'multicamMediaPlayer']:
                audio = window.findChild(QObject, name).property('audioOutput')
                audio.setProperty('volume', 0.0)
                audio.setProperty('muted', True)
                assert audio.property('volume') == 0
            video=root/'Cores e áudio Português #.mkv'
            colors=['red','green','blue','yellow']
            graph=';'.join('color='+color+':s=320x240:r=30:d=2['+str(i)+']' for i,color in enumerate(colors))
            graph+=';[0][1][2][3]concat=n=4:v=1:a=0'
            command([ff,'-v','error','-f','lavfi','-i',graph,'-f','lavfi','-i',
                'sine=frequency=440:sample_rate=48000:duration=8','-f','lavfi','-i',
                'aevalsrc=0.08*sin(2*PI*(660+220*floor(t/2))*t):s=48000:d=8',
                '-map','0:v','-map','1:a','-map','2:a','-metadata:s:a:0','language=eng',
                '-metadata:s:a:1','language=por','-c:v','ffv1','-c:a','pcm_s16le',str(video)])
            originals={str(video):digest(video)}
            pid=suite.create_project(ProjectCreate(name='Cortes vinculados',width=854,height=480,fps=30))['projectId']
            aid=suite.add_local_file(pid,video)['assetId']
            targets={}
            for name,at,source in [('A',0,.5),('B',2,2.5),('C',4,4.5)]:
                previous={c['clipId'] for c in suite.get_project(pid)['clips']}
                p=suite.assemble_source_av(pid,SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
                    assetId=aid,audioStream=1,audioTrackId='voice',sourceStart=source,sourceEnd=source+2,atSeconds=at))
                members=[c for c in p['clips'] if c['clipId'] not in previous]
                targets[name]=next(c['clipId'] for c in members if c['avLinkRole']=='video')
                audio=next(c for c in members if c['avLinkRole']=='audio')
                suite.patch_clip(pid,audio['clipId'],ClipPatch(expectedRevision=p['revision'],volume=.25))
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            steps=[]
            def selected(name):timeline.selectClip(targets[name])
            def temporal(mode,value):
                assert evaluate('executeCommand('+json.dumps('timeline.'+mode)+')')
                dialog=window.findChild(QObject,'temporalDialog')
                field=window.findChild(QObject,'temporalValueField')
                assert dialog.property('visible')
                field.setProperty('text',str(value).replace('.',','))
                until(lambda:dialog.property('canApply'))
                assert QMetaObject.invokeMethod(window.findChild(QObject,'applyTemporalEdit'),'clicked')
                until(lambda:not dialog.property('visible'))
            def slip():
                assert evaluate('executeCommand("timeline.slip")')
                dialog=window.findChild(QObject,'slipDialog')
                window.findChild(QObject,'slipDeltaField').setProperty('text','0,3')
                until(lambda:dialog.property('canApply'))
                assert QMetaObject.invokeMethod(window.findChild(QObject,'applySlip'),'clicked')
                until(lambda:not dialog.property('visible'))
            def step(name,action,check,keep=False):
                before=suite.get_project(pid);index=timeline.historyIndex
                action()
                after=suite.get_project(pid)
                assert after['revision']==before['revision']+1 and timeline.historyIndex==index+1,(name,evaluate('lastError'))
                validate_project(after);check(after)
                assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==before['clips'],name
                assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==after['clips'],name
                if not keep:assert timeline.undoLast()['ok']
                steps.append(dict(name=name,before=before['clips'],after=after['clips'],oneHistoryEntry=True,undoRedo=True))
            def count(expected):
                def check(p):assert len(p['clips'])==expected
                return check
            def duration(expected):
                def check(p):assert abs(p['duration']-expected)<.001,(p['duration'],expected)
                return check
            selected('A');evaluate('irParaTempo(1)')
            step('split',lambda:evaluate('executeCommand("timeline.split_selected")'),count(8))
            selected('A')
            step('trim_end',lambda:timeline.commitTrim(targets['A'],'end',1.8),duration(6))
            step('trim_start',lambda:timeline.commitTrim(targets['A'],'start',.2),duration(6))
            timeline.rippleTrimEnabled=True
            step('ripple_trim',lambda:timeline.commitTrim(targets['A'],'end',1.8),duration(5.8))
            timeline.rippleTrimEnabled=False
            selected('A');step('roll',lambda:temporal('roll',.2),duration(6))
            selected('B');step('slip',slip,duration(6),keep=True)
            step('slide',lambda:temporal('slide',.2),duration(6),keep=True)
            selected('B');step('delete',lambda:evaluate('executeCommand("timeline.delete")'),count(4))
            selected('B');step('ripple_delete',lambda:evaluate('executeCommand("timeline.ripple_delete")'),duration(4),keep=True)
            assert len(suite.get_project(pid)['clips'])==4
            assert all(c['audioStream']==1 and c['volume']==.25 for c in suite.get_project(pid)['clips'] if c.get('avLinkRole')=='audio')
            final_clips=suite.get_project(pid)['clips']
            assert projects.openProject(pid) and suite.get_project(pid)['clips']==final_clips
            evaluate('abaMonitor=0;irParaTempo(2.6)')
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            until(lambda: player.preview.state == 'ready' and player.composedActive and player.preview._revision==suite.get_project(pid)['revision'])
            sink=item('programVideoOutput').property('videoSink')
            assert player._player.videoSink()==sink
            def sink_ready():
                frame=sink.videoFrame();image=frame.toImage()
                if image.isNull():return False
                pixel=image.pixelColor(image.width()//2,image.height()//2)
                return abs(frame.startTime()/1e6-2.6)<.04 and pixel.blue()>200 and pixel.red()<30
            until(sink_ready)
            preview = root / 'preview-retained.mp4'
            shutil.copy2(player.preview._path, preview)
            job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                encoder='cpu', resolution='480p', outputDir=str(root / 'out')))
            until(lambda: suite.get_job(job['jobId'])['status'] in ('completed', 'failed', 'canceled'))
            assert suite.get_job(job['jobId'])['status'] == 'completed'
            output = next((root / 'out').glob('*.mp4'))
            reference = np.frombuffer(command([ff, '-v', 'error', '-i', str(video), '-map', '0:a:1', '-vn', '-ac', '1',
                '-ar', '48000', '-f', 'f32le', '-']), dtype='<f4')[12000:60000]
            reference_rms = float(np.sqrt(np.mean(reference**2)))
            files = {}
            for label, path in [('preview', preview), ('export', output)]:
                info = json.loads(command([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
                v = next(s for s in info['streams'] if s['codec_type'] == 'video')
                a = next(s for s in info['streams'] if s['codec_type'] == 'audio')
                assert v['codec_name'] == 'h264' and a['codec_name'] == 'aac'
                assert int(v['nb_frames']) == 120 and abs(float(v['duration']) - 4) < .01
                if label == 'export':
                    assert (v['width'], v['height']) == (854, 480)
                rgb = np.frombuffer(command([ff, '-v', 'error', '-i', str(path), '-vf',
                    'crop=iw/2:ih/2:iw/4:ih/4,scale=1:1:flags=area,format=rgb24',
                    '-f', 'rawvideo', '-']), dtype=np.uint8).reshape(-1, 3)
                assert len(rgb)==120
                red=(rgb[:,0]>200)&(rgb[:,1]<30)&(rgb[:,2]<30)
                green=(rgb[:,1]>70)&(rgb[:,0]<30)&(rgb[:,2]<30)
                blue=(rgb[:,2]>200)&(rgb[:,0]<30)
                yellow=(rgb[:,0]>200)&(rgb[:,1]>200)&(rgb[:,2]<30)
                assert np.all(red[:45]) and np.all(green[45:66]) and np.all(blue[66:105]) and np.all(yellow[105:])
                pcm = np.frombuffer(command([ff, '-v', 'error', '-i', str(path), '-vn', '-ac', '1',
                    '-ar', '48000', '-f', 'f32le', '-']), dtype='<f4')
                gains = []
                for start,end,expected in [(.25,.65,660),(1.6,2,880),(2.4,2.8,1100),(3.6,3.9,1320)]:
                    sample = pcm[round(start*48000):round(end*48000)]
                    frequencies = np.fft.rfftfreq(len(sample), 1 / 48000)
                    hz = float(frequencies[np.argmax(abs(np.fft.rfft(sample)))])
                    gain = float(np.sqrt(np.mean(sample**2))) / reference_rms
                    assert abs(hz - expected) < 4 and abs(gain - .25) < .03
                    gains.append(gain)
                command([ff, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
                files[label] = dict(path=str(path), sha256=digest(path), frames=120, duration=4,
                    redFrames=45, greenFrames=21, blueFrames=39, yellowFrames=15, audioHz=[660,880,1100,1320], gains=gains, fullDecode=True, ffprobe=info)
            assert not warnings, warnings
            assert all(digest(Path(p)) == value for p, value in originals.items())
            result.update(ok=True,files=files,cutWorkflowVerified=True,linkedAudioVerified=True,
                effectiveSinkVerified=True,effectiveSinkPts=sink.videoFrame().startTime()/1e6,
                operationSteps=steps,qmlWarnings=warnings,sourceOriginalsUnchanged=originals)
        except Exception as exc:
            result.update(error=str(exc), traceback=traceback.format_exc(), qmlWarnings=warnings)
        finally:
            media.shutdown()
            ctx.contextProperty('multicamController').shutdown()
            player.pauseSequence()
            window.close()
            app.quit()
    try:
        code = run_desktop(root / 'data', on_ready=ready)
    finally:
        QAudioOutput.setVolume = original_volume
    result.update(exitCode=code, seconds=time.monotonic() - started)
    (root / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result['ok'] else 1
