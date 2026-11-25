"""Real-media isolated controller benchmark. Run after upscale and cleanup finish."""
import hashlib
import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/validation/20260926_4k'
sys.path[:0] = [str(ROOT), str(ROOT / 'backend'), str(ROOT / 'build/cache_visual_20260924/diagnostics')]
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['PEMARA_EDITOR_CONFIG'] = str(OUT / 'profile/config.json')
(OUT / 'profile').mkdir(exist_ok=True)
shutil.copy2(ROOT / 'build/cache_completo_20260926/profile/config.json', OUT / 'profile/config.json')
import psutil
from PySide6.QtGui import QGuiApplication
from app.bootstrap import create_suite, shutdown_suite
from desktop.controllers.timeline_controller import TimelineController
from editor_suite import ProjectCreate, ClipCreate, PreviewCreate, RenderCreate

assert json.loads((OUT/'upscale.json').read_text())['ok']
app = QGuiApplication.instance() or QGuiApplication([])
suite = create_suite(OUT / 'profile/editor_suite')
source = ROOT / 'artifacts/media/FF8 Intro - 4K60 ampliado de 1440p.mp4'
report = {'source': str(source), 'native4k': False, 'cases': []}
process = psutil.Process()

def save():
    (OUT / 'benchmark.json').write_text(json.dumps(report, indent=2), encoding='utf8')

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def wait(job, name, start):
    peak_rss = 0
    cpu = {}
    peak_processes = 0
    next_sample = 0
    while time.perf_counter() - start < 2400:
        state = suite.get_job(job['jobId'])
        if state['status'] in ('completed', 'failed', 'canceled'):
            break
        if time.monotonic() > next_sample:
            children = [process] + process.children(recursive=True)
            rss = 0
            for child in children:
                try:
                    rss += child.memory_info().rss
                    c = child.cpu_times()
                    cpu[child.pid] = c.user + c.system
                except psutil.Error:
                    pass
            peak_rss = max(peak_rss, rss)
            peak_processes = max(peak_processes, len(children))
            next_sample = time.monotonic() + .25
        app.processEvents()
        time.sleep(.025)
    result = {'name': name, 'seconds': round(time.perf_counter()-start, 3), 'peak_rss_bytes': peak_rss,
              'peak_process_count': peak_processes, 'status': state['status'], 'jobId': job['jobId']}
    report['cases'].append(result)
    save()
    assert state['status'] == 'completed', state
    return state, result

def preview(name, divisor=1, preserve=False):
    start = time.perf_counter()
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],
        resolutionDivisor=divisor, segmentCache=True, sourceKey=os.urandom(16).hex()))
    state, result = wait(job, name, start)
    meta = state['result']['preview']
    path = suite._preview_dir(pid) / meta['filename']
    result.update(meta=meta, sha256=digest(path))
    if preserve:
        dest = OUT / (name + '.mp4')
        shutil.copy2(path, dest)
        result['path'] = str(dest)
    save()
    print(name, result['seconds'], round(result['peak_rss_bytes']/1024**2), meta.get('segmentCache'), flush=True)
    return result

try:
    pid = suite.create_project(ProjectCreate(name='FF8 4K60 - ampliado de 1440p - QA', width=3840, height=2160, fps=60))['projectId']
    report['projectId'] = pid
    start = time.perf_counter()
    asset = suite.add_local_file(pid, source)
    report['import'] = {'seconds': round(time.perf_counter()-start, 3), 'asset': asset}
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'], track='video',
        assetId=asset['assetId'], sourceEnd=150.25, timelineStart=0))
    ctl = TimelineController(suite)
    ctl.setProjectId(pid)
    first = suite.get_project(pid)['clips'][0]
    assert ctl.splitClip(first['clipId'], 72)
    middle = next(c for c in suite.get_project(pid)['clips'] if c['timelineStart'] == 72)
    assert ctl.splitClip(middle['clipId'], 76)
    report['editedClipId'] = middle['clipId']
    save()
    cold = preview('cold_4k', preserve=True)
    assert ctl.addEffect(middle['clipId'], 'brightness', .15)
    edited = preview('edit_4k', preserve=True)
    assert ctl.undoLast()
    undo = preview('undo_4k')
    assert undo['sha256'] == cold['sha256']
    assert ctl.redoLast()
    redo = preview('redo_4k')
    assert redo['sha256'] == edited['sha256']
    for divisor in (2, 4, 8):
        preview('reduced_' + str(divisor), divisor, preserve=True)
    start = time.perf_counter()
    job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
        encoder='nvenc', resolution='source', outputDir=str(OUT/'exports')))
    state, result = wait(job, 'export_4k_nvenc', start)
    result['result'] = state['result']
    report['ok'] = True
    save()
    print('PASS import, split, effect, undo/redo, four resolutions, export', flush=True)
except BaseException:
    report['error'] = traceback.format_exc()
    save()
    raise
finally:
    shutdown_suite(suite)
