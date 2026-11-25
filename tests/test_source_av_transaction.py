"""Private core transaction; this does not certify linked editing or Source UI."""
import json
import subprocess

import numpy as np
import pytest
from PySide6.QtGui import QImage, QColor

from copilot.task_groups import get_history
from editor_core.common import ClipCreate, ClipPatch, EditorSuiteError, TrackPatch
from editor_core.edit_commands import EditCommandManager

from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_source_audio_selection import peak

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


def spec(suite, pid, asset, **updates):
    from editor_core.common import SourceAVAssembly
    return SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], audioStream=1, audioTrackId='voice',
        sourceStart=.3, sourceEnd=1.5, atSeconds=.2, **updates)


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
def test_source_av_transaction_is_one_revision_and_history_action(bilingual, mode):
    from editor_core.edit_commands import SourceAVAssemblyCommand
    suite, pid, asset, source = bilingual
    source_before = source.read_bytes()
    before = suite.get_project(pid)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, SourceAVAssemblyCommand(asset_id=asset['assetId'], audio_stream=1,
        source_start=.3, source_end=1.5, at_seconds=.2, mode=mode))
    project = suite.get_project(pid)
    assert project['revision'] == before['revision'] + 1
    assert len(project['clips']) == 2 and len(manager.describe_stack(pid)) == 1
    visual, audio = project['clips']
    assert visual['track'] == 'video' and audio['track'] == 'voice'
    assert not visual['audioLinked'] and audio['mediaComponent'] == 'audio'
    assert visual['avLinkId'] == audio['avLinkId']
    assert (visual['avLinkRole'], audio['avLinkRole']) == ('video', 'audio')
    for key in ('assetId', 'audioStream', 'sourceStart', 'sourceEnd', 'timelineStart', 'duration', 'speed'):
        assert visual[key] == audio[key]
    assert visual['audioStream'] == 1
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == project['clips']
    assert len(suite.get_project(pid)['assets']) == 1 and source.read_bytes() == source_before


@pytest.mark.parametrize('video_track,audio_track,code', [
    ('voice', 'voice', 'INVALID_VIDEO_DESTINATION'),
    ('video', 'video', 'INVALID_AUDIO_DESTINATION'),
    ('missing', 'voice', 'TRACK_NOT_FOUND'),
    ('video', 'missing', 'TRACK_NOT_FOUND'),
])
def test_invalid_second_destination_never_saves_half_a_pair(bilingual, video_track, audio_track, code):
    suite, pid, asset, _ = bilingual
    request = spec(suite, pid, asset).model_copy(update={'trackId': video_track, 'audioTrackId': audio_track})
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.assemble_source_av(pid, request)
    assert error.value.code == code and suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
@pytest.mark.parametrize('track', ['video', 'voice'])
def test_locked_either_destination_prevents_both_members(bilingual, mode, track):
    suite, pid, asset, _ = bilingual
    suite.patch_track(pid, track, TrackPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.assemble_source_av(pid, spec(suite, pid, asset, mode=mode))
    assert error.value.code == 'TRACK_LOCKED' and suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
def test_collision_with_locked_audio_neighbor_does_not_save_visual_changes(bilingual, mode):
    suite, pid, asset, _ = bilingual
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='voice', mediaComponent='audio', assetId=asset['assetId'], sourceEnd=2))
    neighbor = project['clips'][0]
    suite.patch_clip(pid, neighbor['clipId'], ClipPatch(expectedRevision=project['revision'], locked=True))
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.assemble_source_av(pid, spec(suite, pid, asset, mode=mode))
    assert error.value.code == 'CLIP_LOCKED' and suite._project_path(pid).read_bytes() == before


def test_union_sync_lock_shifts_accompanying_track_only_once(bilingual):
    suite, pid, asset, _ = bilingual
    suite.patch_track(pid, 'music', TrackPatch(expectedRevision=suite.get_project(pid)['revision'], syncLock=True))
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='music', mediaComponent='audio', assetId=asset['assetId'], sourceEnd=.5, timelineStart=2))
    neighbor_id = project['clips'][0]['clipId']
    result = suite.assemble_source_av(pid, spec(suite, pid, asset, useSyncLock=True))
    neighbor = next(c for c in result['clips'] if c['clipId'] == neighbor_id)
    assert neighbor['timelineStart'] == pytest.approx(3.2)
    assert len(result['clips']) == 3


@pytest.mark.parametrize('mode,expected', [
    ('insert', [(0, .2, 0, .2), (.2, 1.2, .3, 1.5), (1.4, 1.8, .2, 2)]),
    ('overwrite', [(0, .2, 0, .2), (.2, 1.2, .3, 1.5), (1.4, .6, 1.4, 2)]),
])
def test_pair_assembly_applies_collisions_to_both_destinations(bilingual, mode, expected):
    suite, pid, asset, _ = bilingual
    for track in ('video', 'voice'):
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track=track, mediaComponent='audio' if track == 'voice' else None,
            assetId=asset['assetId'], sourceEnd=2, timelineStart=0))
    before = suite.get_project(pid)['revision']
    result = suite.assemble_source_av(pid, spec(suite, pid, asset, mode=mode))
    assert result['revision'] == before + 1 and len(result['clips']) == 6
    for track in ('video', 'voice'):
        clips = sorted((c for c in result['clips'] if c['track'] == track), key=lambda c: c['timelineStart'])
        spans = [(c['timelineStart'], c['duration'], c['sourceStart'], c['sourceEnd']) for c in clips]
        assert np.asarray(spans) == pytest.approx(np.asarray(expected))
    assert len({c['avLinkId'] for c in result['clips'] if c.get('avLinkId')}) == 1


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
def test_pair_limit_counts_both_members_and_keeps_project(bilingual, monkeypatch, mode):
    import editor_core.source_av as source_av
    suite, pid, asset, _ = bilingual
    monkeypatch.setattr(source_av, 'MAX_CLIPS', 1)
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.assemble_source_av(pid, spec(suite, pid, asset, mode=mode))
    assert error.value.code == 'TOO_MANY_CLIPS' and suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
def test_write_failure_keeps_original_project_revision_and_history(bilingual, monkeypatch, mode):
    from editor_core.edit_commands import SourceAVAssemblyCommand
    import editor_core.storage as storage
    suite, pid, asset, _ = bilingual
    before = suite._project_path(pid).read_bytes()
    manager = EditCommandManager(suite, get_history(suite))
    def fail_write(*args, **kwargs):
        raise OSError('Controlled write failure before replace')
    monkeypatch.setattr(storage, '_atomic_json', fail_write)
    with pytest.raises(OSError, match='Controlled write failure'):
        manager.execute(pid, SourceAVAssemblyCommand(asset_id=asset['assetId'], audio_stream=1, mode=mode))
    assert suite._project_path(pid).read_bytes() == before
    assert not manager.can_undo(pid) and manager.describe_stack(pid) == []


def test_old_revision_and_bad_audio_ordinal_do_not_write(bilingual):
    suite, pid, asset, _ = bilingual
    base = spec(suite, pid, asset)
    for update, code in [({'expectedRevision': base.expectedRevision - 1}, 'REVISION_CONFLICT'),
                         ({'audioStream': 3}, 'INVALID_AUDIO_STREAM')]:
        before = suite._project_path(pid).read_bytes()
        with pytest.raises(EditorSuiteError) as error:
            suite.assemble_source_av(pid, base.model_copy(update=update))
        assert error.value.code == code and suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('kind', ['silent_video', 'image'])
def test_non_audio_video_sources_never_write_a_pair(bilingual, tmp_path, kind):
    suite, pid, _, _ = bilingual
    path = tmp_path / ('silent.mkv' if kind == 'silent_video' else 'image.png')
    if kind == 'silent_video':
        subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i',
            'color=c=red:s=80x60:r=10:d=2', '-an', '-c:v', 'ffv1', str(path)],
            check=True, capture_output=True, timeout=30)
    else:
        image = QImage(80, 60, QImage.Format_RGB32)
        image.fill(QColor('red'))
        assert image.save(str(path))
    asset = suite.add_local_file(pid, path)
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.assemble_source_av(pid, spec(suite, pid, asset))
    assert error.value.code == 'SOURCE_AV_REQUIRES_AUDIO_VIDEO'
    assert suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('mode,speed', [('insert', 1), ('overwrite', 1), ('insert', 2)])
def test_real_480p_pair_outputs_original_picture_and_portuguese_once(bilingual, tmp_path, mode, speed, record_property):
    suite, pid, asset, _ = bilingual
    project = suite.assemble_source_av(pid, spec(suite, pid, asset, mode=mode, speed=speed).model_copy(update={'atSeconds': 0}))
    out = tmp_path / f'pair-{mode}-480p.mp4'
    command, _ = suite._render_command(project, out, profile='quality', encoder='cpu', work_dir=tmp_path,
        spec={'resolution': '480p', 'compatibilityPreset': 'tvbox480', 'fps': 10})
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams',
        '-show_format', '-of', 'json', str(out)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    audio = [s for s in probe['streams'] if s['codec_type'] == 'audio']
    assert (video['width'], video['height'], video['codec_name'], int(video['nb_read_frames'])) == (854, 480, 'h264', int(12 / speed))
    assert len(audio) == 1 and audio[0]['codec_name'] == 'aac'
    assert float(probe['format']['duration']) == pytest.approx(1.2 / speed, abs=.03)
    raw = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(out), '-map', '0:a:0', '-ar', '16000',
        '-ac', '1', '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    samples = np.frombuffer(raw, dtype='<f4')
    assert abs(peak(samples, 16000) - 660) < 4
    # Source sine is about 0.088 RMS. A duplicate would be about 0.176.
    rms = float(np.sqrt(np.mean(samples[4000:12000] ** 2)))
    assert .075 < rms < .105, rms
    rgb = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(out), '-an', '-vf', 'scale=1:1',
        '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    frames = np.frombuffer(rgb, np.uint8).reshape(-1, 3)
    assert len(frames) == int(12 / speed) and np.all(frames[:, 0] > 180) and np.all(frames[:, 1:] < 40)
    subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(out), '-f', 'null', '-'],
        check=True, capture_output=True, timeout=30)
    record_property('pair_output', str(out))
    record_property('pair_ffprobe', json.dumps(probe))
    record_property('pair_rms', rms)
