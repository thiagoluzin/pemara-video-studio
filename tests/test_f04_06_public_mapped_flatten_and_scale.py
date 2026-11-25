"""F04.06: Achatar mapped publico pelo controller/core, contextos amplos e desempenho em timeline longa."""
from __future__ import annotations

import time
import numpy as np
import pytest

from copilot.task_groups import get_history
from desktop.controllers.timeline_controller import TimelineController
from editor_core.composition_views import project_composition_members
from editor_core.group_composition import COMPOSED_SOURCE_CLOCK, prepare_flatten_groups, sequence_source_clock
from editor_suite import (
    ClipCreate, ClipPatch, ProjectCreate, SequenceCreate, SequenceFlatten,
    SequenceNest, SequenceOpen, TrackCreate,
)
from tests.test_group_composition import inspect, media_suite, pcm, seed, worker_files  # noqa: F401
from tests.test_sequences import suite as shared_suite

suite = shared_suite


def _assert_same_av(actual_files, expected_files):
    for kind in ('export', 'preview'):
        v_act, frames_act = inspect(actual_files[kind])
        v_exp, frames_exp = inspect(expected_files[kind])
        assert len(frames_act) == len(frames_exp), (kind, len(frames_act), len(frames_exp))
        assert float(v_act['duration']) == pytest.approx(float(v_exp['duration']), abs=1e-4)
        rgb_diff = float(np.abs(frames_act.astype(float) - frames_exp.astype(float)).mean())
        assert rgb_diff < 1.0, (kind, rgb_diff)
        a, b = pcm(actual_files[kind]), pcm(expected_files[kind])
        assert len(a) == len(b)
        rms = float(np.sqrt(np.mean((a - b) ** 2)))
        assert rms < 1e-4, (kind, rms)


def test_public_mapped_flatten_via_controller_preserves_render_edits_undo_and_reopen(media_suite, tmp_path):  # noqa: F811
    editor, source = media_suite
    pid, _ = seed(editor, source, 'Public mapped flatten')
    p = editor.get_project(pid)
    p = editor.add_clip(pid, ClipCreate(
        expectedRevision=p['revision'], track='video', assetId=p['clips'][0]['assetId'],
        sourceStart=0, sourceEnd=2, timelineStart=2,
        transitionIn={'type': 'fade', 'duration': .5},
    ))
    p = editor.add_clip(pid, ClipCreate(
        expectedRevision=p['revision'], track='music', assetId=p['clips'][0]['assetId'],
        mediaComponent='audio', sourceStart=0, sourceEnd=2, timelineStart=.5, volume=.5,
    ))
    p = editor.nest_clips(pid, SequenceNest(expectedRevision=p['revision'], clipIds=[c['clipId'] for c in p['clips']]))
    nested_id = p['clips'][0]['clipId']
    editor.patch_clip(pid, nested_id, ClipPatch(
        expectedRevision=editor.get_project(pid)['revision'],
        sourceStart=.5, sourceEnd=2.5,
        speedRamp=[{'t': 0, 'speed': 1}, {'t': .5, 'speed': 2}],
        effects=[{'type': 'brightness', 'value': .2}],
    ))

    before_render = worker_files(editor, pid, tmp_path, 'before_flatten')
    nested_before = editor._load_project(pid)

    timeline = TimelineController(editor)
    errs = []
    timeline.errorOccurred.connect(errs.append)
    try:
        timeline.setProjectId(pid)
        timeline.selectClip(nested_id)
        assert timeline.flattenSelected()
        assert len(timeline.compositionOwners) == 1
        gid = timeline.compositionOwners[0]['groupId']
        flattened = editor._load_project(pid)
        assert flattened['compositionGroups'][0]['windowMode'] == 'mapped'
        assert not any(c.get('sequenceId') for c in flattened['clips'])

        after_render = worker_files(editor, pid, tmp_path, 'after_flatten')
        _assert_same_av(after_render, before_render)

        timeline.refresh()
        visible = [c for t in timeline.displayTracks for c in t['clips'] if c.get('track') == 'video']
        assert len(visible) >= 2
        row = visible[0]
        assert timeline.splitCompositionView(row['clipId'], row['compositionViewId'],
                                             round((row['timelineStart'] + row['timelineEnd']) / 2, 3),
                                             row['compositionViewToken']), f'splitCompositionView failed: {errs}'
        split_state = editor._load_project(pid)
        assert len([c for c in split_state['clips'] if c.get('track') == 'video']) == 3

        reloaded = editor.get_project(pid)
        assert reloaded['compositionGroups'][0]['groupId'] == gid
        assert get_history(editor).states(pid)['index'] == 2

        assert timeline.undoLast().get('ok')
        assert len([c for c in editor._load_project(pid)['clips'] if c.get('track') == 'video']) == 2
        assert timeline.undoLast().get('ok')
        undone = editor._load_project(pid)
        assert undone.get('clips') == nested_before.get('clips')
        assert not undone.get('compositionGroups')
        assert undone.get('activeSequenceId') == nested_before.get('activeSequenceId')
        assert [s['sequenceId'] for s in undone.get('sequences') or []] == [
            s['sequenceId'] for s in nested_before.get('sequences') or []
        ]
        assert timeline.redoLast().get('ok')
        assert editor._load_project(pid)['compositionGroups'][0]['windowMode'] == 'mapped'
    finally:
        timeline.deleteLater()


def test_public_mapped_flatten_multitrack_freeze_reverse_and_nested_groups(media_suite, tmp_path):  # noqa: F811
    editor, source = media_suite
    pid = editor.create_project(ProjectCreate(name='Nested + multi-track mapped', width=320, height=240, fps=20))['projectId']
    aid = editor.add_local_file(pid, source)['assetId']
    root_project = editor.get_project(pid)
    root_sid = root_project['activeSequenceId']
    p = editor.create_sequence(pid, SequenceCreate(expectedRevision=root_project['revision'], name='Filha complexa'))
    child_sid = next(s['sequenceId'] for s in p['sequences'] if s['name'] == 'Filha complexa')
    p = editor.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child_sid))
    p = editor.add_track(pid, TrackCreate(expectedRevision=p['revision'], kind='video', name='V2'))
    v1 = next(t['trackId'] for t in p['tracks'] if t['kind'] == 'video')
    v2 = [t['trackId'] for t in p['tracks'] if t['kind'] == 'video'][-1]

    p = editor.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video', trackId=v1,
                                        assetId=aid, sourceStart=0, sourceEnd=2, timelineStart=0))
    c1 = p['clips'][-1]['clipId']
    p = editor.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video', trackId=v1,
                                        assetId=aid, sourceStart=0, sourceEnd=2, timelineStart=2,
                                        transitionIn={'type': 'fade', 'duration': .5}))
    c2 = p['clips'][-1]['clipId']
    p = editor.nest_clips(pid, SequenceNest(expectedRevision=p['revision'], clipIds=[c1, c2]))
    inner_id = p['clips'][0]['clipId']
    p = editor.flatten_sequence(pid, SequenceFlatten(expectedRevision=p['revision'], clipId=inner_id))
    assert p['compositionGroups']  # filha agora possui compositionGroup interno

    p = editor.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video', trackId=v2,
                                        assetId=aid, sourceStart=0, sourceEnd=1.5, timelineStart=1.0))
    p = editor.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='overlay',
                                        assetId=aid, sourceStart=0, sourceEnd=1.0, timelineStart=.5))
    p = editor.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=root_sid))
    p = editor.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video', sequenceId=child_sid,
                                        timelineStart=0, sourceStart=.2, sourceEnd=2.2,
                                        reverse=True, effects=[{'type': 'saturation', 'value': 1.25}]))
    outer_id = p['clips'][0]['clipId']
    # Ajustar sequenceSourceClock para o relogio composto da filha antes do Achatar.
    raw = editor._load_project(pid)
    raw['clips'][0]['sequenceSourceClock'] = COMPOSED_SOURCE_CLOCK
    editor._save_project(raw)

    flattened = editor.flatten_sequence(pid, SequenceFlatten(
        expectedRevision=editor.get_project(pid)['revision'], clipId=outer_id,
    ))
    outer_group = flattened['compositionGroups'][-1]
    assert outer_group['windowMode'] == 'mapped'
    prepared = prepare_flatten_groups(flattened)
    assert any(s['sequenceId'] == 'flatten_' + outer_group['groupId'] for s in prepared['sequences'])
    projection = project_composition_members(flattened, outer_group['groupId'])
    assert projection.views
    rendered = worker_files(editor, pid, tmp_path, 'multitrack_nested_mapped')
    assert len(rendered) == 2
    for path in rendered.values():
        video, frames = inspect(path)
        assert len(frames) == 40 and float(video['duration']) == pytest.approx(2.0, abs=1e-4)


def test_long_timeline_nested_and_mapped_performance_certification(suite, tmp_path):
    """120 clipes em múltiplas faixas + 3 níveis aninhados + mapped flatten + _render_command <= 5s."""
    pid = suite.create_project(ProjectCreate(name='Long 120 clips', width=320, height=240, fps=30))['projectId']
    raw = suite._load_project(pid)
    media_dir = suite._project_dir(pid) / 'media'
    media_dir.mkdir(parents=True, exist_ok=True)
    vid_file = media_dir / 'fake.mp4'
    from app.bootstrap import resolve_ffmpeg
    import subprocess
    subprocess.run([
        resolve_ffmpeg(), '-v', 'error', '-y',
        '-f', 'lavfi', '-i', 'color=c=black:s=64x64:r=30:d=0.2',
        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=0.2',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', str(vid_file),
    ], check=True)
    raw['assets'] = [
        {'assetId': 'videoasset1', 'name': 'fake.mp4', 'kind': 'video', 'duration': 20.0,
         'hasAudio': True, 'audioStreams': [{'index': 0}], 'relativePath': 'media/fake.mp4',
         'width': 320, 'height': 240, 'fps': 30, 'sourcePath': str(vid_file)},
    ]
    v1 = next(t['trackId'] for t in raw['tracks'] if t['kind'] == 'video')
    a1 = next(t['trackId'] for t in raw['tracks'] if t['kind'] == 'music')

    child2_clips = [
        {'clipId': f'g2v{i:03d}xx', 'assetId': 'videoasset1', 'track': 'video', 'trackId': v1,
         'timelineStart': round(i * 1.5, 6), 'sourceStart': 0.0, 'sourceEnd': 1.5, 'duration': 1.5,
         'speed': 1.0, 'volume': 1.0, 'audioLinked': True,
         'transitionIn': {'type': 'fade', 'duration': 0.25} if i % 4 == 1 else None}
        for i in range(10)
    ]
    raw['sequences'].append({
        'sequenceId': 'seqlevel2', 'name': 'Level 2',
        'clips': child2_clips, 'tracks': raw['tracks'], 'settings': raw['settings'],
        'compositionGroups': [],
    })
    child1_clips = [
        {'clipId': f'g1v{i:03d}xx', 'assetId': 'videoasset1', 'track': 'video', 'trackId': v1,
         'timelineStart': round(i * 1.0, 6), 'sourceStart': 0.0, 'sourceEnd': 1.0, 'duration': 1.0,
         'speed': 1.0, 'volume': 1.0, 'audioLinked': True}
        for i in range(20)
    ] + [
        {'clipId': 'g1nest01', 'sequenceId': 'seqlevel2', 'sequenceSourceClock': 'composed-v1',
         'assetId': None, 'track': 'video', 'trackId': v1, 'timelineStart': 20.0,
         'sourceStart': 0.0, 'sourceEnd': 6.0, 'duration': 6.0, 'speed': 1.0, 'volume': 1.0,
         'audioLinked': True, 'effects': [{'type': 'brightness', 'value': 0.1}]}
    ]
    raw['sequences'].append({
        'sequenceId': 'seqlevel1', 'name': 'Level 1',
        'clips': child1_clips, 'tracks': raw['tracks'], 'settings': raw['settings'],
        'compositionGroups': [],
    })

    root_clips = [
        {'clipId': f'rv{i:04d}xx', 'assetId': 'videoasset1', 'track': 'video', 'trackId': v1,
         'timelineStart': round(i * 1.2, 6), 'sourceStart': 0.0, 'sourceEnd': 1.2, 'duration': 1.2,
         'speed': 1.0, 'volume': 1.0, 'audioLinked': True,
         'transitionIn': {'type': 'fade', 'duration': 0.2} if i % 5 == 1 else None}
        for i in range(60)
    ] + [
        {'clipId': f'ra{i:04d}xx', 'assetId': 'videoasset1', 'track': 'music', 'trackId': a1,
         'timelineStart': round(i * 2.0, 6), 'sourceStart': 0.0, 'sourceEnd': 1.5, 'duration': 1.5,
         'speed': 1.0, 'volume': 0.4}
        for i in range(30)
    ] + [
        {'clipId': 'rootnest0', 'sequenceId': 'seqlevel1', 'sequenceSourceClock': 'composed-v1',
         'assetId': None, 'track': 'video', 'trackId': v1, 'timelineStart': 75.0,
         'sourceStart': 1.0, 'sourceEnd': 18.0, 'duration': 17.0,
         'speedRamp': [{'t': 0.0, 'speed': 1.0}, {'t': 2.0, 'speed': 2.0}],
         'effects': [{'type': 'contrast', 'value': 1.15}], 'volume': 1.0, 'audioLinked': True}
    ]
    raw['clips'] = root_clips
    assert sum(len(s['clips']) for s in raw['sequences']) + len(raw['clips']) >= 120
    suite._save_project(raw)

    t0 = time.perf_counter()
    flattened = suite.flatten_sequence(pid, SequenceFlatten(
        expectedRevision=suite.get_project(pid)['revision'], clipId='rootnest0',
    ))
    gid = flattened['compositionGroups'][0]['groupId']
    clock = sequence_source_clock(flattened)
    prepared = prepare_flatten_groups(flattened)
    projection = project_composition_members(flattened, gid)
    work = tmp_path / 'work_long'
    work.mkdir()
    cmd, total = suite._render_command(
        suite._load_project(pid), tmp_path / 'long_out.mp4',
        work_dir=work, profile='quality', encoder='cpu',
    )
    elapsed = time.perf_counter() - t0

    assert elapsed < 5.0, f'Demorou {elapsed:.3f}s (> 5.0s) para timeline de 120+ clipes'
    assert total == pytest.approx(clock.duration, abs=1e-4) and total > 70.0
    assert prepared and projection.views
    assert '-filter_complex_script' in cmd
    script_file = work / cmd[cmd.index('-filter_complex_script') + 1]
    assert len(str(script_file)) < 250 and script_file.is_file()
