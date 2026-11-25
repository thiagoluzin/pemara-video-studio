"""Single durable commit, error rollback, relation identity and actual media."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from copilot.task_groups import get_history
from editor_core.av_links import validate_project
from editor_core.common import (ClipCreate, ClipSplit, EditorSuiteError, SourceAVAssembly,
                               TrackCreate, TrackPatch)
from editor_core.edit_commands import (DeleteClipsCommand, EditCommandManager,
                                      SetClipFieldsCommand, SplitClipsCommand)
from tests.test_generated_proxy_audio import bilingual as shared_bilingual

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


def two_pairs(bilingual, second_start=0):
    suite, pid, asset, _ = bilingual
    ids = {t['trackId'] for t in suite.get_project(pid)['tracks']}
    p = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'], kind='video'))
    video = next(t['trackId'] for t in p['tracks'] if t['trackId'] not in ids)
    ids = {t['trackId'] for t in p['tracks']}
    p = suite.add_track(pid, TrackCreate(expectedRevision=p['revision'], kind='voice'))
    audio = next(t['trackId'] for t in p['tracks'] if t['trackId'] not in ids)
    first = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=p['revision'],
        assetId=asset['assetId'], audioTrackId='voice', sourceStart=.3, sourceEnd=1.5, audioStream=1))
    original = {c['clipId'] for c in first['clips']}
    both = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=first['revision'],
        assetId=asset['assetId'], trackId=video, audioTrackId=audio,
        sourceStart=.3, sourceEnd=1.5, audioStream=0, atSeconds=second_start))
    second = [c for c in both['clips'] if c['clipId'] not in original]
    return suite, pid, first['clips'], second


def command(operation, ids):
    return DeleteClipsCommand(clip_ids=ids) if operation == 'delete' else SplitClipsCommand(clip_ids=ids, at_seconds=.6)


@pytest.mark.parametrize('operation', ['delete', 'split'])
@pytest.mark.parametrize('aliases', [False, True])
def test_one_save_revision_and_history_for_several_pairs_and_duplicate_members(bilingual, monkeypatch, operation, aliases):
    suite, pid, first, second = two_pairs(bilingual)
    before = suite.get_project(pid)
    ids = ([c['clipId'] for c in second + first] + [first[0]['clipId']] if aliases
           else [first[0]['clipId'], second[0]['clipId']])
    manager = EditCommandManager(suite, get_history(suite))
    calls = []
    original = suite._save_project

    def save(project):
        calls.append(project['projectId'])
        return original(project)

    monkeypatch.setattr(suite, '_save_project', save)
    manager.execute(pid, command(operation, ids))
    after = suite.get_project(pid)
    assert calls == [pid] and after['revision'] == before['revision'] + 1
    assert len(manager.describe_stack(pid)) == 1
    assert len(after['clips']) == (0 if operation == 'delete' else 8)
    validate_project(after)
    if operation == 'split':
        assert len({c['avLinkId'] for c in after['clips']}) == 4
        assert {c['audioStream'] for c in after['clips'] if c['avLinkRole'] == 'audio'} == {0, 1}
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == after['clips']


@pytest.mark.parametrize('failure', ['point', 'capacity'])
def test_later_split_failure_leaves_project_and_history_intact(bilingual, monkeypatch, failure):
    suite, pid, first, second = two_pairs(bilingual, second_start=.58 if failure == 'point' else 0)
    if failure == 'capacity':
        import editor_core.av_links as links
        import editor_core.timeline as timeline
        monkeypatch.setattr(links, 'MAX_CLIPS', 7)
        monkeypatch.setattr(timeline, 'MAX_CLIPS', 7)
    before = suite._project_path(pid).read_bytes()
    manager = EditCommandManager(suite, get_history(suite))
    with pytest.raises(EditorSuiteError) as error:
        manager.execute(pid, SplitClipsCommand(clip_ids=[first[0]['clipId'], second[0]['clipId']], at_seconds=.6))
    assert error.value.code == ('INVALID_SPLIT_POINT' if failure == 'point' else 'TOO_MANY_CLIPS')
    assert suite._project_path(pid).read_bytes() == before and not manager.can_undo(pid)


@pytest.mark.parametrize('operation', ['delete', 'split'])
@pytest.mark.parametrize('failure', ['missing', 'stale', 'damaged'])
def test_invalid_target_revision_or_relation_never_changes_earlier_pair(bilingual, operation, failure):
    suite, pid, first, second = two_pairs(bilingual)
    ids = [first[0]['clipId'], second[0]['clipId']]
    if failure == 'missing':
        ids[1] = 'f' * 32
    elif failure == 'damaged':
        raw = json.loads(suite._project_path(pid).read_bytes())
        audio = next(c['clipId'] for c in second if c['avLinkRole'] == 'audio')
        next(c for c in raw['clips'] if c['clipId'] == audio)['avLinkRole'] = 'video'
        suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    before = suite._project_path(pid).read_bytes()
    manager = EditCommandManager(suite, get_history(suite))
    revision = suite.get_project(pid)['revision'] - (failure == 'stale')
    with pytest.raises(EditorSuiteError):
        manager.execute(pid, command(operation, ids), revision=revision)
    assert suite._project_path(pid).read_bytes() == before and not manager.can_undo(pid)


@pytest.mark.parametrize('operation', ['delete', 'split'])
def test_atomic_disk_replace_failure_preserves_bytes_and_redo_stack(bilingual, monkeypatch, operation):
    import os
    suite, pid, first, second = two_pairs(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, SetClipFieldsCommand(clip_id=first[1]['clipId'], fields={'volume': .4}))
    manager.undo(pid)
    assert manager.can_redo(pid)
    project_path = suite._project_path(pid)
    before = project_path.read_bytes()
    original = os.replace

    def refuse_project_replace(src, dst):
        if Path(dst) == project_path:
            raise OSError('simulated disk failure at the durable project replacement')
        return original(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, 'replace', refuse_project_replace)
        with pytest.raises(OSError):
            manager.execute(pid, command(operation, [first[0]['clipId'], second[0]['clipId']]))
    assert project_path.read_bytes() == before
    assert not manager.can_undo(pid) and manager.can_redo(pid)
    manager.redo(pid)
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == first[1]['clipId'])['volume'] == .4


@pytest.mark.parametrize('operation', ['delete', 'split'])
def test_mixed_legacy_text_and_linked_pairs_and_legacy_track_lock(bilingual, operation):
    suite, pid, first, second = two_pairs(bilingual)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='text', text='Texto legado', timelineStart=.2, duration=1))
    text = next(c for c in p['clips'] if c['track'] == 'text')
    before = suite.get_project(pid)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, command(operation, [first[0]['clipId'], text['clipId'], second[0]['clipId']]))
    assert len(suite.get_project(pid)['clips']) == (0 if operation == 'delete' else 10)
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    suite.patch_track(pid, text['trackId'], TrackPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    locked = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        if operation == 'delete':
            suite.delete_clip(pid, text['clipId'], suite.get_project(pid)['revision'])
        else:
            suite.split_clip(pid, text['clipId'], ClipSplit(expectedRevision=suite.get_project(pid)['revision'], atSeconds=.6))
    assert error.value.code == 'TRACK_LOCKED' and suite._project_path(pid).read_bytes() == locked


@pytest.mark.parametrize('preview', [False, True])
def test_split_undo_redo_preserves_real_picture_and_two_tones_once(bilingual, tmp_path, preview, record_property):
    suite, pid, first, second = two_pairs(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, SplitClipsCommand(clip_ids=[first[0]['clipId'], second[1]['clipId']], at_seconds=.6))
    manager.undo(pid)
    manager.redo(pid)
    output = tmp_path / ('multi-preview.mp4' if preview else 'multi-480p.mp4')
    render, _ = suite._render_command(suite.get_project(pid), output, profile='quality', encoder='cpu',
        work_dir=tmp_path, preview=preview,
        spec={'resolutionDivisor': 2} if preview else {'resolution': '480p', 'compatibilityPreset': 'tvbox480', 'fps': 10})
    subprocess.run(render, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams', '-show_format',
        '-of', 'json', str(output)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    assert video['height'] == (360 if preview else 480) and int(video['nb_read_frames']) == 12
    assert abs(float(probe['format']['duration']) - 1.2) <= .1
    assert len([s for s in probe['streams'] if s['codec_type'] == 'audio']) == 1
    pcm = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(output), '-map', '0:a:0', '-ar', '16000', '-ac', '1',
        '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    samples = np.frombuffer(pcm, dtype='<f4')
    # Both original stream ordinals occur once; embedded video audio must not double them.
    for at in (.25, .85):
        chunk = samples[round((at-.15)*16000):round((at+.15)*16000)]
        assert .11 < np.sqrt(np.mean(chunk ** 2)) < .145
        spectrum = abs(np.fft.rfft(chunk * np.hanning(len(chunk))))
        frequencies = np.fft.rfftfreq(len(chunk), 1 / 16000)
        strongest = spectrum.max()
        for tone in (440, 660):
            assert spectrum[np.argmin(abs(frequencies - tone))] > strongest * .8
        rgb = subprocess.run([suite.ffmpeg, '-v', 'error', '-ss', str(at), '-i', str(output), '-frames:v', '1',
            '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
        assert len(rgb) == 3 and rgb[0] > 180 and rgb[1] < 30 and rgb[2] < 30
    subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(output), '-f', 'null', '-'],
        check=True, capture_output=True, timeout=30)
    record_property('multi_output', str(output))
    record_property('multi_ffprobe', json.dumps(probe))
