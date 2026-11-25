"""Independent media checks for narration and captions after the last video."""
import json
import subprocess
import time

import numpy as np
import pytest

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_suite import ClipCreate, ClipPatch, PreviewCreate, ProjectCreate, RenderCreate


def run(command):
    return subprocess.run(command, check=True, capture_output=True, timeout=60).stdout


def wait(suite, job):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        state = suite.get_job(job['jobId'])
        if state['status'] in ('completed', 'failed', 'canceled'):
            assert state['status'] == 'completed', state
            return state
        time.sleep(.02)
    raise AssertionError('Render did not finish within 60 seconds')


@pytest.mark.ffmpeg
@pytest.mark.parametrize('transition', [False, True])
def test_narration_and_caption_tail_export_preview_and_region(tmp_path, transition):
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    source, voice = tmp_path/'video.mp4', tmp_path/'voice.wav'
    run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i',
         'color=red:s=320x240:r=20:d=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)])
    run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i',
         'sine=frequency=660:sample_rate=48000:duration=1.5', str(voice)])
    suite = create_suite(tmp_path/'suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Tail', width=320, height=240, fps=20))['projectId']
        video = suite.add_local_file(pid, source)['assetId']
        audio = suite.add_local_file(pid, voice)['assetId']
        def add(**fields):
            before = {c['clipId'] for c in suite.get_project(pid)['clips']}
            project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'], **fields))
            return next(c['clipId'] for c in project['clips'] if c['clipId'] not in before)
        add(track='video', assetId=video, sourceEnd=1, timelineStart=0)
        if transition:
            cid = add(track='video', assetId=video, sourceStart=1, sourceEnd=2, timelineStart=1)
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)['revision'],
                transitionIn={'type': 'fade', 'duration': .2}))
        add(track='voice', assetId=audio, sourceEnd=1.5, speed=.5, timelineStart=.5)
        add(track='caption', text='Final da legenda', timelineStart=0, duration=4)
        expected = 3.8 if transition else 4.0
        project = suite.get_project(pid)
        assert project['duration'] == pytest.approx(expected)
        exported = suite.start_render(pid, RenderCreate(expectedRevision=project['revision'],
            encoder='cpu', outputDir=str(tmp_path/'exports')))
        wait(suite, exported)
        export_path = next((tmp_path/'exports').glob('*.mp4'))
        preview_job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],
            resolutionDivisor=1, segmentCache=True, sourceKey='ca1234'))
        preview = wait(suite, preview_job)['result']['preview']
        preview_path = suite._preview_dir(pid)/preview['filename']
        for path in (export_path, preview_path):
            info = json.loads(run([probe, '-v', 'error', '-count_frames', '-show_streams',
                '-show_format', '-of', 'json', str(path)]))
            stream = next(s for s in info['streams'] if s['codec_type'] == 'video')
            assert abs(float(info['format']['duration'])-expected) < .055
            assert int(stream['nb_read_frames']) == round(expected*20)
            run([ff, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
            pixels = np.frombuffer(run([ff, '-v', 'error', '-ss', '2.5', '-i', str(path),
                '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1']), np.uint8).reshape(240,320,3)
            assert pixels[:100].max() < 10  # Black canvas after video ends.
            assert pixels[160:].max() > 180  # Caption still visible on the tail.
            pcm = np.frombuffer(run([ff, '-v', 'error', '-ss', '2.5', '-i', str(path),
                '-t', '0.3', '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', 'pipe:1']), '<f4')
            assert np.sqrt(np.mean(pcm**2)) > .02
            assert abs(np.argmax(abs(np.fft.rfft(pcm)))*48000/len(pcm)-660) < 5
        # A region entirely after the last video must remain exportable.
        project = suite.get_project(pid)
        project['region'] = {'in': 2.5, 'out': 3.0}
        with suite.lock:
            suite._save_project(project)
        region = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
            encoder='cpu', regionOnly=True, outputDir=str(tmp_path/'region')))
        wait(suite, region)
        info = json.loads(run([probe, '-v', 'error', '-show_format', '-of', 'json',
                              str(next((tmp_path/'region').glob('*.mp4')))]))
        assert abs(float(info['format']['duration'])-.5) < .055
    finally:
        shutdown_suite(suite)


@pytest.mark.ffmpeg
def test_caption_only_tail_preserves_clean_cache_canvas(tmp_path):
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    source = tmp_path/'video.mp4'
    run([ff, '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=320x240:r=24:d=8',
         '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)])
    suite = create_suite(tmp_path/'suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Caption tail', width=320, height=240, fps=24))['projectId']
        aid = suite.add_local_file(pid, source)['assetId']
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
                                      track='video', assetId=aid, sourceEnd=8))
        project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
                                      track='caption', text='FINAL', timelineStart=7.5, duration=1))
        cid = next(c['clipId'] for c in project['clips'] if c['track']=='caption')
        def render(cached):
            job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],
                resolutionDivisor=1, segmentCache=cached, sourceKey='ca8765'))
            meta = wait(suite, job)['result']['preview']
            path = suite._preview_dir(pid)/meta['filename']
            info = json.loads(run([probe, '-v', 'error', '-count_frames', '-show_streams',
                                  '-of', 'json', str(path)]))
            assert int(info['streams'][0]['nb_read_frames'])==204
            raw = run([ff,'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
            frames = np.frombuffer(raw,np.uint8).reshape(-1,240,320,3)
            assert frames[192:,:100].max()<10
            assert frames[196,160:].max()>180
            return frames,meta
        _,cold = render(True)
        assert cold['segmentCache']['total']==3
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],text='NOVO FINAL'))
        updated,meta = render(True)
        assert meta['segmentCache']['reused']==1
        assert meta['segmentCache']['textFromCache']==2
        direct,_ = render(False)
        assert np.abs(updated.astype(float)-direct.astype(float)).mean()<2
        # Forced rebuild must recreate the full canvas without text as well.
        job = suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],
            resolutionDivisor=1,segmentCache=True,rebuildCache=True,sourceKey='ca8766'))
        assert wait(suite,job)['result']['preview']['duration']==pytest.approx(8.5)
    finally:
        shutdown_suite(suite)
