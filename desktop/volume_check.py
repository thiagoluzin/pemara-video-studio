"""Bounded real editor journey for clip volume, with no desktop/audio use."""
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
        print(json.dumps({'ok': False, 'mode': 'volume-check', 'error': str(exc)}, ensure_ascii=True))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE'] = 'Fusion'
    from PySide6.QtCore import QCoreApplication, QObject
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import resolve_ffmpeg, resolve_ffprobe, ensure_backend_on_path
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import RenderCreate
    import numpy as np

    if not data_dir:
        print(json.dumps({'ok': False, 'error': 'Use --data-dir com pasta privada nova.'}))
        return 1
    root = Path(data_dir).resolve()
    if root.exists() and any(root.iterdir()):
        print(json.dumps({'ok': False, 'error': 'Pasta privada já contém arquivos.'}))
        return 1
    root.mkdir(parents=True, exist_ok=True)
    result = {'ok': False, 'screenUsed': False, 'microphoneUsed': False, 'audioPlayed': False}
    started = time.monotonic()
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    result.update(ffmpegPath=ff, ffprobePath=probe)

    def command(args, timeout=30):
        return subprocess.run(args, check=True, capture_output=True, timeout=timeout,
                              creationflags=subprocess.CREATE_NO_WINDOW)

    def ready(suite, engine, app):
        window = engine.rootObjects()[0]
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))
        ctx = engine.rootContext()
        timeline = ctx.contextProperty('timelineController')
        projects = ctx.contextProperty('projectController')
        player = ctx.contextProperty('playerController')

        def evaluate(code):
            expr = QQmlExpression(QQmlEngine.contextForObject(window), window, code)
            value = expr.evaluate()
            assert not expr.hasError(), expr.error().toString()
            return value[0] if isinstance(value, tuple) else value

        def until(predicate):
            while time.monotonic() < started + 240:
                if predicate():
                    return
                QCoreApplication.processEvents()
                time.sleep(.01)
            raise TimeoutError('Volume journey exceeded 240 seconds.')

        def settle_layout():
            deadline = time.monotonic() + .18
            while time.monotonic() < deadline:
                QCoreApplication.processEvents()
                time.sleep(.01)

        def levels(path):
            pcm = command([ff, '-v', 'error', '-i', str(path), '-map', '0:a:0', '-ac', '1',
                           '-ar', '48000', '-f', 'f32le', '-']).stdout
            data = np.frombuffer(pcm, dtype='<f4')
            values = []
            for start in (.2, 1.4):
                part = data[round(start*48000):round((start+.4)*48000)]
                assert len(part) == 19200
                values.append(float(np.sqrt(np.mean(part.astype(np.float64)**2))))
            return values

        try:
            evaluate('setupWizard.close(); abaFerramentas=4')
            player.setMuted(True)
            source = root / 'tone-video.mp4'
            command([ff, '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=320x240:r=30:d=3',
                     '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=3',
                     '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(source)])
            pid = projects.createProject('Volume real')
            assert pid and projects.openProject(pid)
            asset = suite.add_local_file(pid, source)
            timeline.refresh()
            assert timeline.addClipFromAsset('video', asset['assetId'], 0)
            media = ctx.contextProperty('mediaController')
            media.refresh()
            # Preview backfill commits its real metadata revision asynchronously.
            # Wait for that task before starting a synchronous synthetic gesture.
            until(lambda: not media.tasks.active)
            assert media.tasks.status == 'completed', media.tasks.message
            timeline.refresh()
            result['mediaPreparation'] = {'status': media.tasks.status,
                                          'revision': suite.get_project(pid)['revision']}
            original_size = (window.width(), window.height())
            window.resize(1000, 720)
            settle_layout()
            library = window.findChild(QObject, 'libraryPane')
            listing = window.findChild(QObject, 'mediaAssetList')
            assert library is not None and listing is not None
            assert listing.property('height') >= 80 and listing.property('width') > 100
            ctx.setContextProperty('__libraryPanel', library)
            bounds = {}
            for name in ('mediaSearch', 'mediaSort', 'mediaBinFilter', 'mediaNewBin', 'mediaDeleteBin'):
                control = window.findChild(QObject, name)
                assert control is not None and control.property('visible'), name
                ctx.setContextProperty('__libraryControl', control)
                point = json.loads(evaluate('JSON.stringify(__libraryControl.mapToItem(__libraryPanel,0,0))'))
                assert 0 <= point['x'] and point['x'] + control.property('width') <= library.property('width'), name
                assert 0 <= point['y'] and point['y'] + control.property('height') <= library.property('height'), name
                bounds[name] = {**point, 'width':control.property('width'), 'height':control.property('height')}
            result['minimumLibraryViewport'] = {'window':[1000,720], 'listHeight':listing.property('height'),
                                               'listWidth':listing.property('width'), 'controls':bounds}
            window.resize(*original_size)
            settle_layout()
            clips = suite.get_project(pid)['clips']
            clip = next((c['clipId'] for c in clips if c.get('mediaComponent') == 'audio'), clips[0]['clipId'])
            timeline.selectClip(clip)
            timeline.setSnapEnabled(False)
            evaluate('abaFerramentas=4')
            panel = window.findChild(QObject, 'editorDeCurvas')
            assert panel is not None
            area = panel.findChild(QObject, 'curvaMouse')
            until(lambda: area is not None and area.property('enabled') and area.property('width') > 20)
            result['graphDiagnostic'] = {'clip': next(c for c in timeline._clips_do_projeto() if c['clipId'] == clip),
                'graph': timeline.keyframeGraph, 'panelFound': panel is not None, 'areaFound': area is not None,
                'areaEnabled': bool(area.property('enabled')) if area else None,
                'panelData': panel.property('dados').toVariant() if panel and hasattr(panel.property('dados'), 'toVariant') else str(panel.property('dados')) if panel else None}
            assert panel and area and area.property('enabled'), result['graphDiagnostic']
            ctx.setContextProperty('__volumePanel', panel)
            width, height = area.property('width'), area.property('height')
            assert width > 20 and height > 20
            evaluate(f'__volumePanel.clicarEm(0,{height*(1-.25/4)})')
            evaluate(f'__volumePanel.clicarEm({width/2},{height*(1-.75/4)})')
            assert timeline.setKeyframeType(0, 'hold')
            def clip_state(target_suite=suite):
                return next(c for c in target_suite.get_project(pid)['clips'] if c['clipId'] == clip)
            before = clip_state()['keyframes']
            assert timeline.beginKeyframeGesture(1.5)
            assert timeline.moveKeyframe(1.5, 1.25, .75)
            assert timeline.moveKeyframe(1.5, 1, .75)
            timeline.endKeyframeGesture()
            after = clip_state()['keyframes']
            assert timeline.undoLast()['ok']
            assert clip_state()['keyframes'] == before
            assert timeline.redoLast()['ok']
            assert clip_state()['keyframes'] == after
            # New suite reads persisted project independently, no renderer cache.
            from app.bootstrap import create_suite, shutdown_suite
            reopened = create_suite(root / 'data')
            try:
                assert clip_state(reopened)['keyframes'] == after
            finally:
                shutdown_suite(reopened)
            job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                                     resolution='480p', encoder='cpu', outputDir=str(root / 'out')))
            until(lambda: suite.get_job(job['jobId'])['status'] in {'completed', 'failed', 'canceled'})
            final_job = suite.get_job(job['jobId'])
            assert final_job['status'] == 'completed', final_job
            player.refreshPreview()
            until(lambda: player.preview.state in {'ready', 'error', 'canceled'})
            assert player.preview.state == 'ready', player.preview.message
            preview = root / 'preview.mp4'
            shutil.copy2(player.preview._path, preview)
            output = next((root / 'out').glob('*.mp4'))
            info = json.loads(command([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(output)]).stdout)
            video = next(s for s in info['streams'] if s['codec_type'] == 'video')
            assert (video['width'], video['height'], int(video['nb_frames'])) == (854, 480, 90)
            source_levels = levels(source)
            measurements = {}
            for label, path in [('export', output), ('preview', preview)]:
                decoded = command([ff, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
                assert not decoded.stderr
                gains = [a / b for a, b in zip(levels(path), source_levels, strict=True)]
                assert abs(gains[0] - .25) < .04 and abs(gains[1] - .75) < .06, (label, gains)
                measurements[label] = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                       'gains': gains, 'fullDecode': True}
            assert not warnings, warnings
            result.update(ok=True, projectId=pid, clipId=clip, keyframes=after,
                          controlsUsed=True, sharedUndoRedo=True, reopened=True, measurements=measurements,
                          width=854, height=480, frames=90, seconds=3, qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc), traceback=traceback.format_exc(), qmlWarnings=warnings)
        finally:
            window.close()
            app.quit()

    code = run_desktop(root / 'data', on_ready=ready)
    result.update(exitCode=code, elapsedSeconds=round(time.monotonic()-started, 3))
    (root / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result['ok'] and code == 0 else 1
