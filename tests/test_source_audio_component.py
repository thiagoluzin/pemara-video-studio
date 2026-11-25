"""Explicit audio component keeps the video asset and its original audio ordinal."""
import hashlib
import json
import subprocess

import numpy as np
import pytest
from PySide6.QtGui import QImage, QColor

from editor_core.common import ClipCreate, ClipInsert, ClipOverwrite, ClipSplit, ClipEdgeTrim, EditorSuiteError
from editor_core.edit_commands import EditCommandManager, InsertClipCommand, OverwriteClipCommand
from copilot.task_groups import get_history
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_source_audio_selection import peak

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


@pytest.mark.parametrize('track', ['voice', 'music', 'sfx'])
def test_explicit_audio_component_of_video_preserves_asset_ordinal_range_and_reopen(bilingual, track):
    suite, pid, asset, source = bilingual
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track=track, assetId=asset['assetId'], mediaComponent='audio', audioStream=1,
        sourceStart=.3, sourceEnd=1.5, timelineStart=.2))
    clip = project['clips'][0]
    assert (clip['track'], clip['assetId'], clip['mediaComponent'], clip['audioStream']) == (
        track, asset['assetId'], 'audio', 1)
    assert (clip['sourceStart'], clip['sourceEnd'], clip['timelineStart'], clip['duration']) == (.3, 1.5, .2, 1.2)
    assert suite.get_project(pid)['clips'] == project['clips']
    assert suite._asset(suite.get_project(pid), asset['assetId'])['kind'] == 'video'
    assert len(suite.get_project(pid)['assets']) == 1
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


@pytest.mark.parametrize('method,model', [('insert_clip', ClipInsert), ('overwrite_clip', ClipOverwrite)])
def test_audio_component_insert_overwrite_commands_share_one_history_action(bilingual, method, model):
    suite, pid, asset, _ = bilingual
    manager = EditCommandManager(suite, get_history(suite))
    command = InsertClipCommand if method == 'insert_clip' else OverwriteClipCommand
    before = suite.get_project(pid)['clips']
    manager.execute(pid, command(track='voice', asset_id=asset['assetId'], media_component='audio',
                                audio_stream=1, source_start=.3, source_end=1.5, at_seconds=0))
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 1 and clips[0]['audioStream'] == 1 and clips[0]['mediaComponent'] == 'audio'
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == clips


@pytest.mark.parametrize('track,component,ordinal,code', [
    ('voice', None, 1, 'INVALID_ASSET_KIND'),
    ('video', 'audio', 1, 'INVALID_MEDIA_COMPONENT'),
    ('overlay', 'audio', 1, 'INVALID_MEDIA_COMPONENT'),
    ('voice', 'audio', 3, 'INVALID_AUDIO_STREAM'),
])
def test_invalid_components_never_mutate_project(bilingual, track, component, ordinal, code):
    suite, pid, asset, _ = bilingual
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track=track, assetId=asset['assetId'], mediaComponent=component, audioStream=ordinal))
    assert error.value.code == code
    assert suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('kind', ['silent_video', 'image'])
def test_audio_component_requires_a_real_audio_source(bilingual, tmp_path, kind):
    suite, pid, _, _ = bilingual
    source = tmp_path / ('silent.mkv' if kind == 'silent_video' else 'still.png')
    if kind == 'silent_video':
        subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i',
            'color=c=red:s=80x60:r=10:d=1', '-an', '-c:v', 'ffv1', str(source)],
            check=True, capture_output=True, timeout=30)
    else:
        image = QImage(80, 60, QImage.Format_RGB32)
        image.fill(QColor('red'))
        assert image.save(str(source))
    asset = suite.add_local_file(pid, source)
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track='voice', assetId=asset['assetId'], mediaComponent='audio'))
    assert error.value.code == 'INVALID_ASSET_KIND'
    assert suite._project_path(pid).read_bytes() == before


def test_audio_component_respects_revision_conflict(bilingual):
    suite, pid, asset, _ = bilingual
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'] - 1,
            track='voice', assetId=asset['assetId'], mediaComponent='audio', audioStream=1))
    assert error.value.code == 'REVISION_CONFLICT'
    assert suite._project_path(pid).read_bytes() == before


def test_audio_component_split_trim_reopen_and_real_480p_export(bilingual, tmp_path, record_property):
    suite, pid, asset, _ = bilingual
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='voice', assetId=asset['assetId'], mediaComponent='audio', audioStream=1,
        sourceStart=.3, sourceEnd=1.5, timelineStart=0))
    clip = project['clips'][0]
    project = suite.split_clip(pid, clip['clipId'], ClipSplit(expectedRevision=project['revision'], atSeconds=.6))
    assert len(project['clips']) == 2
    assert all(c['mediaComponent'] == 'audio' and c['audioStream'] == 1 for c in project['clips'])
    project = suite.trim_clip_edge(pid, project['clips'][0]['clipId'],
        ClipEdgeTrim(expectedRevision=project['revision'], edge='end', atSeconds=.5))
    assert project['clips'][0]['sourceEnd'] == pytest.approx(.8)
    assert all(c['mediaComponent'] == 'audio' and c['audioStream'] == 1 for c in project['clips'])
    assert suite.get_project(pid)['clips'] == project['clips']
    # Video export requires a picture track. A black still lets this test prove
    # that the audio-only clip does not contribute its original red picture.
    background = tmp_path / 'black.png'
    image = QImage(80, 60, QImage.Format_RGB32)
    image.fill(QColor('black'))
    assert image.save(str(background))
    background_asset = suite.add_local_file(pid, background)
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=background_asset['assetId'], duration=1.2, timelineStart=0))
    out = tmp_path / 'audio-component-480p.mp4'
    command, _ = suite._render_command(project, out, profile='quality', encoder='cpu', work_dir=tmp_path,
        preview=False, spec={'resolution':'480p', 'compatibilityPreset':'tvbox480', 'fps':10})
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams',
        '-show_format', '-of', 'json', str(out)], check=True, capture_output=True, timeout=30).stdout)
    audio = [s for s in probe['streams'] if s['codec_type'] == 'audio']
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    assert len(audio) == 1 and audio[0]['codec_name'] == 'aac'
    assert (video['width'],video['height'],video['codec_name'],video['pix_fmt'],int(video['nb_read_frames'])) == (854,480,'h264','yuv420p',12)
    assert float(probe['format']['duration']) == pytest.approx(1.2, abs=.05)
    raw = subprocess.run([suite.ffmpeg,'-v','error','-i',str(out),'-map','0:a:0','-ar','16000','-ac','1',
                          '-f','f32le','pipe:1'],check=True,capture_output=True,timeout=30).stdout
    actual = peak(np.frombuffer(raw,dtype='<f4'),16000)
    assert abs(actual-660)<4
    frames = subprocess.run([suite.ffmpeg,'-v','error','-i',str(out),'-an','-pix_fmt','rgb24',
                             '-f','rawvideo','pipe:1'],check=True,capture_output=True,timeout=30).stdout
    assert np.frombuffer(frames,np.uint8).max() < 8  # Original red video must not enter the audio lane.
    subprocess.run([suite.ffmpeg,'-v','error','-xerror','-i',str(out),'-f','null','-'],check=True,capture_output=True,timeout=30)
    record_property('audio_component_output',str(out))
    record_property('audio_component_audio_hz',float(actual))
    record_property('audio_component_ffprobe',json.dumps(probe))
