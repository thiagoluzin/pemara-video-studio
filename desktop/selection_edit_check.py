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
        print(json.dumps({'ok': False, 'mode': 'selection-edit-check', 'error': str(exc)}))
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
    from editor_suite import ProjectCreate, RenderCreate
    root = Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    result = dict(ok=False, mode='selection-edit-check', screenInputsUsed=False,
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
            video = root / 'Vídeo ação # 100% +.mkv'
            image = root / 'Imagem azul.png'
            command([ff, '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=320x240:r=30:d=2',
                     '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=2',
                     '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(video)])
            command([ff, '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=320x240',
                     '-frames:v', '1', '-threads', '1', str(image)])
            originals = {str(p): digest(p) for p in [video, image]}
            pid = suite.create_project(ProjectCreate(name='Inserção com destino', width=854,
                                                     height=480, fps=30))['projectId']
            aid = suite.add_local_file(pid, video)['assetId']
            still = suite.add_local_file(pid, image)['assetId']
            assert projects.openProject(pid)
            until(lambda: not media._backfill_pending and not media.tasks.active)
            assert timeline.addAssetToTrack(aid, 'video', 0)
            timeline.selectClip(suite.get_project(pid)['clips'][0]['clipId'])
            evaluate("root.irParaTempo(.5)")
            selected = timeline.selectedClipId
            row = item('timelineTrack_video')
            ctx.setContextProperty('qaTrack', row)
            drag = '{source:{assetId:' + json.dumps(aid) + '},x:qaTrack.pxPerSecond*.5}'
            before = suite._project_path(pid).read_bytes()
            evaluate('qaTrack.updateDrop(' + drag + ')')
            ghost = item('assetDropPreview_video')
            assert ghost.isVisible() and ghost.x() == 2 * row.property('pxPerSecond')
            assert ghost.width() == 2 * row.property('pxPerSecond')
            assert suite._project_path(pid).read_bytes() == before
            assert evaluate('qaTrack.dropAsset(' + drag + ')')
            clips = suite.get_project(pid)['clips']
            assert len(clips) == 2 and clips[1]['timelineStart'] == 2 and all(c['audioLinked'] for c in clips)
            assert timeline.selectedClipId == selected and timeline.playhead == .5, (timeline.selectedClipId, selected, timeline.playhead)
            timeline.undoLast()
            assert len(suite.get_project(pid)['clips']) == 1
            timeline.redoLast()
            assert suite.get_project(pid)['clips'] == clips
            spin = item('defaultStillImageDuration')
            spin.setProperty('value', 12)
            assert QMetaObject.invokeMethod(spin, 'valueModified')
            assert timeline.defaultImageDuration == 1.2
            evaluate('sourceMonitor.openAsset(' + json.dumps(still) + ')')
            assert evaluate('sourceMonitor.imageDurationSeconds') == 1.2
            plan = timeline.previewAssetDrop('video', still, 4)
            assert plan['valid'] and plan['duration'] == 1.2 and plan['timelineStart'] == 4
            assert timeline.commitAssetDrop(plan)
            clips = suite.get_project(pid)['clips']
            assert len(clips) == 3 and clips[-1]['duration'] == 1.2
            assert projects.openProject(pid)
            assert timeline.defaultImageDuration == 1.2 and suite.get_project(pid)['clips'] == clips
            # All standard selection/edit commands go through the live Main catalog.
            evaluate('timelinePane.adjustZoom(1.25)')
            evaluate('timelinePane.beginMarquee(0,0,5);timelinePane.updateMarquee(0,800,50);timelinePane.endMarquee()')
            assert len(timeline.selectedClipIds) == 3
            snapshot=suite._project_path(pid).read_bytes()
            scroll=window.findChild(QObject,'timelineScroll').property('contentItem')
            assert scroll.setProperty('contentX',100)
            pump_until_scroll=time.monotonic()+.05
            while time.monotonic()<pump_until_scroll:QCoreApplication.processEvents()
            assert abs(scroll.property('contentX')-100)<.01
            scroll.setProperty('contentX',0)
            assert suite._project_path(pid).read_bytes()==snapshot
            assert evaluate('executeCommand("timeline.group")')
            original_group=suite.get_project(pid)['clips'][0]['groupId']
            timeline.selectClip(clips[0]['clipId'])
            assert len(timeline.selectedClipIds)==3
            timeline.setSnapEnabled(False)
            index=timeline.historyIndex
            assert timeline.dragBegin(clips[0]['clipId'])
            assert timeline.dragTo(1)==1
            before=suite._project_path(pid).read_bytes()
            for c in clips:
                visual=item('clip_'+c['clipId'])
                assert abs(visual.x()/visual.property('pxPerSecond')-c['timelineStart']-1)<.001
            assert suite._project_path(pid).read_bytes()==before
            assert timeline.dragCommit() and timeline.historyIndex==index+1
            assert sorted(c['timelineStart'] for c in suite.get_project(pid)['clips'])==[1,3,5]
            assert timeline.undoLast()['ok']
            assert sorted(c['timelineStart'] for c in suite.get_project(pid)['clips'])==[0,2,4]
            assert evaluate('executeCommand("timeline.copy")')
            evaluate('irParaTempo(5.2)')
            assert evaluate('executeCommand("timeline.paste")')
            pasted=timeline.selectedClipIds
            assert len(pasted)==3 and not set(pasted)&{c['clipId'] for c in clips}
            anchor=min((c for c in suite.get_project(pid)['clips'] if c['clipId'] in pasted),key=lambda c:c['timelineStart'])['clipId']
            assert timeline.dragBegin(anchor) and timeline.dragTo(8)==8 and timeline.dragCommit()
            assert evaluate('executeCommand("timeline.duplicate")')
            duplicated=timeline.selectedClipIds
            assert len(duplicated)==3 and not set(duplicated)&set(pasted)
            final_clips=suite.get_project(pid)['clips']
            assert len(final_clips)==9 and len({c['groupId'] for c in final_clips})==3
            assert original_group in {c['groupId'] for c in final_clips}
            assert evaluate('executeCommand("timeline.ungroup")')
            assert all(not c.get('groupId') for c in suite.get_project(pid)['clips'] if c['clipId'] in duplicated)
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==final_clips
            assert projects.openProject(pid) and suite.get_project(pid)['clips']==final_clips
            assert abs(timeline.duration-18.4)<.001
            evaluate('abaMonitor=0;irParaTempo(8.5)')
            player.preview._debounce.setInterval(20)
            player.refreshPreview()
            until(lambda: player.preview.state == 'ready' and player.composedActive)
            preview = root / 'preview-retained.mp4'
            shutil.copy2(player.preview._path, preview)
            job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                encoder='cpu', resolution='480p', outputDir=str(root / 'out')))
            until(lambda: suite.get_job(job['jobId'])['status'] in ('completed', 'failed', 'canceled'))
            assert suite.get_job(job['jobId'])['status'] == 'completed'
            output = next((root / 'out').glob('*.mp4'))
            reference = np.frombuffer(command([ff, '-v', 'error', '-i', str(video), '-vn', '-ac', '1',
                '-ar', '48000', '-f', 'f32le', '-']), dtype='<f4')[12000:60000]
            reference_rms = float(np.sqrt(np.mean(reference**2)))
            files = {}
            for label, path in [('preview', preview), ('export', output)]:
                info = json.loads(command([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
                v = next(s for s in info['streams'] if s['codec_type'] == 'video')
                a = next(s for s in info['streams'] if s['codec_type'] == 'audio')
                assert v['codec_name'] == 'h264' and a['codec_name'] == 'aac'
                assert int(v['nb_frames']) == 552 and abs(float(v['duration']) - 18.4) < .01
                if label == 'export':
                    assert (v['width'], v['height']) == (854, 480)
                rgb = np.frombuffer(command([ff, '-v', 'error', '-i', str(path), '-vf',
                    'crop=iw/2:ih/2:iw/4:ih/4,scale=1:1:flags=area,format=rgb24',
                    '-f', 'rawvideo', '-']), dtype=np.uint8).reshape(-1, 3)
                assert len(rgb) == 552
                red=(rgb[:,0]>200)&(rgb[:,2]<30)
                blue=(rgb[:,2]>200)&(rgb[:,0]<30)
                black=np.all(rgb<15,axis=1)
                assert np.all(red[:120]) and np.all(blue[120:156]) and np.all(black[156:240])
                assert np.all(red[240:360]) and np.all(blue[360:396])
                assert np.all(red[396:516]) and np.all(blue[516:])
                pcm = np.frombuffer(command([ff, '-v', 'error', '-i', str(path), '-vn', '-ac', '1',
                    '-ar', '48000', '-f', 'f32le', '-']), dtype='<f4')
                gains = []
                for offset in [12000, 396000, 645600]:
                    sample = pcm[offset:offset + 48000]
                    frequencies = np.fft.rfftfreq(len(sample), 1 / 48000)
                    hz = float(frequencies[np.argmax(abs(np.fft.rfft(sample)))])
                    gain = float(np.sqrt(np.mean(sample**2))) / reference_rms
                    assert abs(hz - 440) < 2 and abs(gain - 1) < .04
                    gains.append(gain)
                command([ff, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
                files[label] = dict(path=str(path), sha256=digest(path), frames=552, duration=18.4,
                    redFrames=360, blueFrames=108, blackFrames=84, audioHz=440, gains=gains, fullDecode=True, ffprobe=info)
            assert not warnings, warnings
            assert all(digest(Path(p)) == value for p, value in originals.items())
            result.update(ok=True, files=files, selectionEditingVerified=True, groupMoveVerified=True, marqueeZoomScrollVerified=True, independentGroupCopies=True, placementVerified=True, readOnlyIndication=True,
                oneUndoRedo=True, linkedAudioVerified=True, stillDurationPersisted=True,
                selectionCursorPreserved=True, qmlWarnings=warnings, sourceOriginalsUnchanged=originals)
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
