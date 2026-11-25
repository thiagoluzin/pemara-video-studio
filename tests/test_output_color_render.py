"""Preview/export reais: matriz explícita, pixels e composição sobre cores."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

TREE = Path(os.environ.get('PVS_COLOR_TREE', Path(__file__).resolve().parents[1])).resolve()
sys.path[:0] = [str(TREE), str(TREE/'backend')]
from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_suite import ClipCreate, GradePatch, PreviewCreate, ProjectCreate, RenderCreate, TrackCreate
import editor_core.render as render_module
assert Path(render_module.__file__).resolve() == TREE/'backend/editor_core/render.py'


def run(args):
    result = subprocess.run(args, capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert not result.stderr.strip(), result.stderr[-2000:]
    return result.stdout


def wait_job(suite, job):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        value = suite.get_job(job['jobId'])
        if value['status'] in ('completed', 'failed', 'canceled'):
            assert value['status'] == 'completed', value
            return value
        time.sleep(.02)
    raise AssertionError(suite.get_job(job['jobId']))


@pytest.mark.parametrize('source_matrix,graph,width,height,managed_output', [
    ('unknown', 'plain', 320, 240, None),
    ('unknown', 'plain', 1080, 1080, None),
    ('bt709', 'plain', 1280, 720, None),
    ('smpte170m', 'plain', 1280, 720, None),
    ('bt709', 'layers', 1280, 720, None),
    ('smpte170m', 'transition', 1280, 720, None),
    ('bt709', 'plain', 320, 240, 'bt2020'),
    ('bt709', 'plain', 320, 240, 'bt601-6-625'),
])
def test_output_matrix_and_palette_survive_preview_export(tmp_path, source_matrix, graph, width, height, managed_output):
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    palette = [(0, 0, 255), (255, 0, 0), (0, 255, 0), (255, 255, 0), (255, 0, 255), (0, 255, 255)]
    ppm = tmp_path/'palette.ppm'
    ppm.write_bytes(b'P6\n192 128\n255\n' + b''.join(bytes(palette[(y//64)*3+x//64]) for y in range(128) for x in range(192)))
    source = tmp_path/'palette.mkv'
    matrix = 'bt601' if source_matrix in ('unknown', 'smpte170m') else source_matrix
    args = [ff, '-v', 'error', '-loop', '1', '-i', str(ppm), '-f', 'lavfi', '-i',
        'sine=frequency=440:sample_rate=48000:duration=0.4', '-t', '0.4', '-r', '20',
        '-vf', ('format=yuv420p' if source_matrix == 'unknown' else
                f'scale=out_color_matrix={matrix}:out_range=tv,format=yuv420p'), '-c:v', 'ffv1', '-c:a', 'pcm_s16le']
    if source_matrix != 'unknown':
        args += ['-colorspace', source_matrix, '-color_range', 'tv']
    run(args + [str(source)])
    suite = create_suite(tmp_path/'suite')
    records = []
    try:
        pid = suite.create_project(ProjectCreate(name='Paleta', width=width, height=height, fps=20))['projectId']
        asset = suite.add_local_file(pid, source)['assetId']
        project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track='video', assetId=asset, sourceStart=0, sourceEnd=.4))
        if graph == 'layers':
            project = suite.add_track(pid, TrackCreate(expectedRevision=project['revision'], kind='video'))
            track_id = [t['trackId'] for t in project['tracks'] if t['kind'] == 'video'][-1]
            project = suite.add_clip(pid, ClipCreate(expectedRevision=project['revision'], track='video',
                trackId=track_id, assetId=asset, sourceStart=0, sourceEnd=.4, timelineStart=0))
        elif graph == 'transition':
            project = suite.add_clip(pid, ClipCreate(expectedRevision=project['revision'], track='video',
                assetId=asset, sourceStart=0, sourceEnd=.4, timelineStart=.4,
                transitionIn={'type':'fade', 'duration':.1}))
        if managed_output:
            project = suite.set_grade(pid, GradePatch(expectedRevision=project['revision'],
                enabled=True, colorManagement={'enabled':True, 'input':'bt709',
                    'working':managed_output, 'output':managed_output}))
        expected_space = {'bt2020':'bt2020nc', 'bt601-6-625':'bt470bg'}.get(managed_output, 'bt709')
        for kind in ('preview', 'export'):
            if kind == 'preview':
                result = wait_job(suite, suite.start_preview(pid, PreviewCreate(expectedRevision=project['revision'],
                    sourceKey='b'*32, resolutionDivisor=1, segmentCache=False)))
                path = suite._preview_dir(pid)/result['result']['preview']['filename']
            else:
                wait_job(suite, suite.start_render(pid, RenderCreate(expectedRevision=project['revision'],
                    encoder='cpu', outputDir=str(tmp_path/'export'))))
                path = next((tmp_path/'export').glob('*.mp4'))
            stream = json.loads(run([probe, '-v', 'error', '-select_streams', 'v:0', '-show_streams', '-of', 'json', str(path)]))['streams'][0]
            assert stream.get('color_space') == expected_space, stream
            assert stream.get('color_range') == 'tv', stream
            raw = run([ff, '-v', 'error', '-i', str(path), '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'])
            actual = []
            ratio = min(width/192, height/128)
            xoff, yoff = (width-192*ratio)/2, (height-128*ratio)/2
            for i, color in enumerate(palette):
                x, y = round(xoff+(32+(i%3)*64)*ratio), round(yoff+(32+(i//3)*64)*ratio)
                offset = (y*width+x)*3
                sample = list(raw[offset:offset+3])
                assert len(sample) == 3
                if not managed_output:
                    assert max(abs(a-b) for a,b in zip(sample, color, strict=True)) <= 8, (kind, i, sample, color)
                actual.append(sample)
            records.append({'kind':kind, 'path':str(path), 'color_space':stream['color_space'], 'samples':actual})
        assert max(abs(a-b) for p,q in zip(records[0]['samples'],records[1]['samples'],strict=True)
            for a,b in zip(p,q,strict=True)) <= 8, records
        target = os.environ.get('PVS_COLOR_EVIDENCE')
        if target:
            name = f'{source_matrix}-{graph}-{width}-{height}-{managed_output}'
            out = Path(target)/name
            out.mkdir(parents=True, exist_ok=True)
            import shutil
            for record in records:
                shutil.copy2(record['path'], out/(record['kind']+'.mp4'))
            (out/'proof.json').write_text(json.dumps({'records':records, 'tree':str(TREE)},indent=2),encoding='utf-8')
    finally:
        shutdown_suite(suite)
