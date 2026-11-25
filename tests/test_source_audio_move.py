"""Cross-kind audio lane moves must survive save and retain original audio."""
import json
import subprocess

import numpy as np
import pytest
from PySide6.QtGui import QImage, QColor

from editor_core.common import ClipCreate, ClipMoveTrack, TrackPatch
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_source_audio_selection import peak

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


@pytest.mark.parametrize('origin,target', [('voice','music'), ('voice','sfx'),
    ('music','voice'), ('music','sfx'), ('sfx','voice'), ('sfx','music')])
def test_audio_component_move_to_other_audio_kind_is_persistent(bilingual, origin, target):
    suite, pid, asset, _ = bilingual
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track=origin, mediaComponent='audio', assetId=asset['assetId'], audioStream=1,
        sourceStart=.3, sourceEnd=1.5, timelineStart=0))
    before = project['clips'][0]
    result = suite.move_clip_to_track(pid, before['clipId'],
        ClipMoveTrack(expectedRevision=project['revision'], trackId=target, timelineStart=.5))
    after = result['clips'][0]
    assert (after['track'], after['trackId'], after['timelineStart']) == (target, target, .5)
    assert result['revision'] == project['revision'] + 1
    for key in ('assetId', 'audioStream', 'mediaComponent', 'sourceStart', 'sourceEnd', 'duration', 'clipId'):
        assert after[key] == before[key]
    assert suite.get_project(pid)['clips'] == result['clips']


def test_moved_original_audio_uses_destination_mixer_in_real_480p_export(bilingual, tmp_path, record_property):
    suite, pid, asset, _ = bilingual
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='voice', mediaComponent='audio', assetId=asset['assetId'], audioStream=1,
        sourceStart=.3, sourceEnd=1.5, timelineStart=0))
    suite.move_clip_to_track(pid, project['clips'][0]['clipId'],
        ClipMoveTrack(expectedRevision=project['revision'], trackId='music'))
    suite.patch_track(pid, 'music', TrackPatch(expectedRevision=suite.get_project(pid)['revision'], pan=-1))
    path = tmp_path / 'black.png'
    image = QImage(80, 60, QImage.Format_RGB32)
    image.fill(QColor('black'))
    assert image.save(str(path))
    background = suite.add_local_file(pid, path)
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=background['assetId'], duration=1.2, timelineStart=0))
    out = tmp_path / 'moved-480p.mp4'
    command, _ = suite._render_command(project, out, profile='quality', encoder='cpu', work_dir=tmp_path,
        spec={'resolution': '480p', 'compatibilityPreset': 'tvbox480', 'fps': 10})
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams',
        '-show_format', '-of', 'json', str(out)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in probe['streams'] if s['codec_type'] == 'audio')
    assert (video['height'], int(video['nb_read_frames']), audio['channels']) == (480, 12, 2)
    assert float(probe['format']['duration']) == pytest.approx(1.2, abs=.03)
    raw = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(out), '-map', '0:a:0', '-ar', '16000',
        '-ac', '2', '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    pcm = np.frombuffer(raw, dtype='<f4').reshape(-1, 2)
    left_rms, right_rms = np.sqrt(np.mean(pcm[4000:12000] ** 2, axis=0))
    assert left_rms > .03 and right_rms < .003, (left_rms, right_rms)
    assert abs(peak(pcm[:, 0], 16000) - 660) < 4
    subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(out), '-f', 'null', '-'],
        check=True, capture_output=True, timeout=30)
    record_property('moved_audio_output', str(out))
    record_property('moved_audio_ffprobe', json.dumps(probe))
    record_property('moved_audio_left_rms', float(left_rms))
    record_property('moved_audio_right_rms', float(right_rms))
