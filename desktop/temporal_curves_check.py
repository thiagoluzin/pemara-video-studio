"""One private, silent journey through the nested temporal edits, curves and render."""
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
        print(json.dumps({'ok': False, 'mode': 'temporal-curves-check', 'error': str(exc)}))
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
    from editor_suite import ProjectCreate, RenderCreate, ClipCreate, ClipPatch, SequenceNest
    from editor_core.keyframes import value_at
    root = Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    result = dict(ok=False, mode='temporal-curves-check', screenInputsUsed=False,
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
            video=root/'Cores com transição e curva.mkv'
            graph=';'.join('color='+color+':s=320x240:r=30:d=2['+str(i)+']' for i,color in enumerate(['red','green','blue','yellow']))
            graph+=';[0][1][2][3]concat=n=4:v=1:a=0'
            command([ff,'-v','error','-f','lavfi','-i',graph,'-f','lavfi','-i',
                'sine=frequency=440:sample_rate=48000:duration=8','-c:v','ffv1','-c:a','pcm_s16le',str(video)])
            originals={str(video):digest(video)}
            pid=suite.create_project(ProjectCreate(name='Tempo composto e curvas',width=854,height=480,fps=30))['projectId']
            aid=suite.add_local_file(pid,video)['assetId']
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',
                assetId=aid,sourceStart=0,sourceEnd=4,timelineStart=0))
            p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='video',assetId=aid,
                sourceStart=4,sourceEnd=8,timelineStart=4,transitionIn={'type':'fade','duration':.5}))
            p=suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[c['clipId'] for c in p['clips']]))
            first=p['clips'][0]['clipId'];child=p['clips'][0]['sequenceId']
            curves={'volume':[{'t':0,'v':.2,'type':'linear'},{'t':2,'v':.8,'type':'linear'}]}
            p=suite.patch_clip(pid,first,ClipPatch(expectedRevision=p['revision'],sourceStart=3,sourceEnd=5,keyframes=curves))
            p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='video',sequenceId=child,
                sourceStart=3,sourceEnd=5,timelineStart=2))
            second=next(c['clipId'] for c in p['clips'] if c['clipId']!=first)
            p=suite.patch_clip(pid,second,ClipPatch(expectedRevision=p['revision'],keyframes=curves))
            child_before=json.dumps(next(q for q in suite._load_project(pid)['sequences'] if q['sequenceId']==child),sort_keys=True)
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            steps=[]
            def temporal(mode,value,edge='end'):
                assert evaluate('executeCommand('+json.dumps('timeline.'+mode)+')')
                dialog=window.findChild(QObject,'temporalDialog')
                window.findChild(QObject,'temporalValueField').setProperty('text',str(value).replace('.',','))
                if mode=='extend':window.findChild(QObject,'temporalEdgeChoice').setProperty('currentIndex',1 if edge=='start' else 0)
                until(lambda:dialog.property('canApply'))
                assert QMetaObject.invokeMethod(window.findChild(QObject,'applyTemporalEdit'),'clicked')
                until(lambda:not dialog.property('visible'))
            def step(name,action,reset=False):
                before=suite.get_project(pid);index=timeline.historyIndex
                action();after=suite.get_project(pid)
                assert after['revision']==before['revision']+1 and timeline.historyIndex==index+1,(name,evaluate('lastError'))
                assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==before['clips']
                assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==after['clips']
                if reset:assert timeline.undoLast()['ok']
                steps.append(dict(name=name,before=before['clips'],after=after['clips'],oneHistoryEntry=True,undoRedo=True))
            timeline.selectClip(first)
            step('nested_roll',lambda:temporal('roll',.25))
            right=next(c for c in suite.get_project(pid)['clips'] if c['clipId']==second)
            assert right['sourceStart']==3.25 and abs(value_at(right['keyframes']['volume'],0)-.275)<1e-6
            timeline.selectClip(second)
            step('nested_slip',lambda:timeline.slipSelected(.1),reset=True)
            step('nested_extend',lambda:temporal('extend',2,'start'),reset=True)
            step('nested_rate_stretch',lambda:temporal('rate_stretch',3.5))
            right=next(c for c in suite.get_project(pid)['clips'] if c['clipId']==second)
            assert abs(value_at(right['keyframes']['volume'],2)-.575)<1e-6 and right['speed']==.5
            timeline.selectClip(first)
            step('delete_neighbor',lambda:timeline.deleteSelected())
            timeline.selectClip(second)
            step('position_parent',lambda:timeline.moveClip(second,0))
            final_clips=suite.get_project(pid)['clips']
            assert len(final_clips)==1 and abs(timeline.duration-3.5)<.001
            assert projects.openProject(pid) and suite.get_project(pid)['clips']==final_clips
            child_after=json.dumps(next(q for q in suite._load_project(pid)['sequences'] if q['sequenceId']==child),sort_keys=True)
            (root/'child-before.json').write_text(child_before,encoding='utf-8')
            (root/'child-after.json').write_text(child_after,encoding='utf-8')
            def canonical_child(raw):
                child_data=json.loads(raw)
                child_data['tracks']=[suite._normalize_track(t) for t in child_data.get('tracks',[])]
                return child_data
            assert canonical_child(child_after)==canonical_child(child_before)
            reference=root/'reference-independent.mkv'
            filters=('[0:v]split=2[va][vb];[va]trim=0:4,setpts=PTS-STARTPTS[a];'
                '[vb]trim=4:8,setpts=PTS-STARTPTS[b];[a][b]xfade=transition=fade:duration=0.5:offset=3.5,'
                'trim=3.25:5,setpts=2*(PTS-STARTPTS),fps=30,'
                'tpad=stop_mode=clone:stop_duration=0.1,trim=duration=3.5[v];'
                '[0:a]asplit=2[aa][ab];[aa]atrim=0:4,asetpts=PTS-STARTPTS[c];'
                '[ab]atrim=4:8,asetpts=PTS-STARTPTS[d];[c][d]acrossfade=d=0.5:c1=tri:c2=tri,'
                'atrim=3.25:5,asetpts=PTS-STARTPTS,atempo=0.5,volume=0.275+0.15*t:eval=frame[au]')
            command([ff,'-v','error','-i',str(video),'-filter_complex',filters,'-map','[v]','-map','[au]',
                '-c:v','ffv1','-c:a','pcm_s16le',str(reference)])
            originals[str(reference)]=digest(reference)
            evaluate('abaMonitor=0;irParaTempo(2)')
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            until(lambda: player.preview.state == 'ready' and player.composedActive and player.preview._revision==suite.get_project(pid)['revision'])
            sink=item('programVideoOutput').property('videoSink')
            assert player._player.videoSink()==sink
            def blue_frame():
                frame=sink.videoFrame();picture=frame.toImage()
                if picture.isNull():return False
                pixel=picture.pixelColor(picture.width()//2,picture.height()//2)
                return pixel.blue()>200 and pixel.red()<30 and abs(frame.startTime()/1e6-2)<.04
            until(blue_frame)
            preview = root / 'preview-retained.mp4'
            shutil.copy2(player.preview._path, preview)
            job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                encoder='cpu', resolution='480p', outputDir=str(root / 'out')))
            until(lambda: suite.get_job(job['jobId'])['status'] in ('completed', 'failed', 'canceled'))
            assert suite.get_job(job['jobId'])['status'] == 'completed'
            output = next((root / 'out').glob('*.mp4'))
            crop='crop=iw/2:ih/2:iw/4:ih/4,scale=1:1:flags=area,format=rgb24'
            expected_rgb=np.frombuffer(command([ff,'-v','error','-i',str(reference),'-vf',crop,'-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
            expected_pcm=np.frombuffer(command([ff,'-v','error','-i',str(reference),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
            assert len(expected_rgb)==105
            files = {}
            for label, path in [('preview', preview), ('export', output)]:
                info = json.loads(command([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
                v = next(s for s in info['streams'] if s['codec_type'] == 'video')
                a = next(s for s in info['streams'] if s['codec_type'] == 'audio')
                assert v['codec_name'] == 'h264' and a['codec_name'] == 'aac'
                assert int(v['nb_frames']) == 105 and abs(float(v['duration']) - 3.5) < .01
                if label == 'export':
                    assert (v['width'], v['height']) == (854, 480)
                rgb = np.frombuffer(command([ff, '-v', 'error', '-i', str(path), '-vf',
                    'crop=iw/2:ih/2:iw/4:ih/4,scale=1:1:flags=area,format=rgb24',
                    '-f', 'rawvideo', '-']), dtype=np.uint8).reshape(-1, 3)
                error=np.abs(rgb.astype(float)-expected_rgb.astype(float))
                assert len(rgb)==105 and float(error.max())<=5,(label,float(error.max()),np.argmax(error))
                pcm = np.frombuffer(command([ff, '-v', 'error', '-i', str(path), '-vn', '-ac', '1',
                    '-ar', '48000', '-f', 'f32le', '-']), dtype='<f4')
                gains=[];frequencies=[]
                for start,end in [(.2,.4),(.9,1.1),(1.9,2.1),(3.1,3.3)]:
                    left,right=round(start*48000),round(end*48000)
                    sample=pcm[left:right];expected_sample=expected_pcm[left:right]
                    hz=float(np.fft.rfftfreq(len(sample),1/48000)[np.argmax(abs(np.fft.rfft(sample)))])
                    ratio=float(np.sqrt(np.mean(sample**2))/np.sqrt(np.mean(expected_sample**2)))
                    assert abs(hz-440)<4 and abs(ratio-1)<.04,(label,hz,ratio,start)
                    gains.append(ratio);frequencies.append(hz)
                command([ff, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
                files[label] = dict(path=str(path), sha256=digest(path), frames=105, duration=3.5,
                    referenceMaxRgbError=float(error.max()), audioHz=frequencies, referenceRmsRatios=gains, fullDecode=True, ffprobe=info)
            assert not warnings, warnings
            assert all(digest(Path(p)) == value for p, value in originals.items())
            result.update(ok=True,files=files,nestedCurvesVerified=True,independentReferenceVerified=True,
                childUnchanged=True,effectiveSinkPts=sink.videoFrame().startTime()/1e6,steps=steps,
                qmlWarnings=warnings,sourceOriginalsUnchanged=originals)
        except Exception as exc:
            result.update(error=str(exc), traceback=traceback.format_exc(), qmlWarnings=warnings, appError=evaluate('lastError'))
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
