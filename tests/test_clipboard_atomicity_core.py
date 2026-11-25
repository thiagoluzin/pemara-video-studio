"""Clipboard failures, immutable snapshots, history and actual rendered media."""
import json
from pathlib import Path
import subprocess

import numpy as np
import pytest
from PySide6.QtGui import QGuiApplication

from editor_core.common import ClipCreate, ClipPatch, ProjectCreate
from desktop.controllers.timeline_controller import TimelineController
from tests.test_timeline_edicao import ctl as shared_ctl, _video
from tests.test_generated_proxy_audio import bilingual as shared_bilingual

ctl = shared_ctl
bilingual = shared_bilingual


def select(ctl):
    suite, controller, pid = ctl
    first = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='text', text='Um', timelineStart=0, duration=1))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=first['revision'],
        track='caption', text='Dois', timelineStart=.5, duration=1))
    controller.refresh()
    controller.selectClip(p['clips'][0]['clipId'])
    controller.toggleClipSelection(p['clips'][1]['clipId'])
    assert controller.copySelected()
    return suite, controller, pid


@pytest.mark.parametrize('operation', ['paste', 'duplicate'])
def test_clipboard_commits_once_and_undo_redo_restore_all(ctl, monkeypatch, operation):
    suite, controller, pid = select(ctl)
    before = suite.get_project(pid)
    index = controller.historyIndex
    save = suite._save_project
    calls = []

    def counted(project, **kwargs):
        calls.append(project['projectId'])
        return save(project, **kwargs)

    monkeypatch.setattr(suite, '_save_project', counted)
    assert (controller.pasteAt(2) if operation == 'paste' else controller.duplicateSelected())
    after = suite.get_project(pid)
    assert calls == [pid] and after['revision'] == before['revision'] + 1
    assert controller.historyIndex == index + 1
    assert controller.undoLast().get('ok')
    assert suite.get_project(pid)['clips'] == before['clips']
    assert controller.redoLast().get('ok')
    assert suite.get_project(pid)['clips'] == after['clips']


@pytest.mark.parametrize('operation', ['paste', 'duplicate'])
def test_failed_durable_replace_preserves_bytes_selection_and_redo(ctl, monkeypatch, operation):
    import editor_core.storage as storage

    suite, controller, pid = select(ctl)
    first_id = controller.selectedClipIds[0]
    assert controller.setClipVolume(first_id, .4)
    assert controller.undoLast().get('ok') and controller.canRedo()
    before = suite._project_path(pid).read_bytes()
    index = controller.historyIndex
    selection = list(controller.selectedClipIds)
    playhead = controller._playhead.time
    destination = suite._project_path(pid).resolve()
    original = storage.os.replace

    def refuse(source, target):
        if Path(target).resolve() == destination:
            raise OSError('clipboard destination write failed')
        return original(source, target)

    with monkeypatch.context() as m:
        m.setattr(storage.os, 'replace', refuse)
        assert (controller.pasteAt(2) if operation == 'paste' else controller.duplicateSelected()) is False
    assert suite._project_path(pid).read_bytes() == before
    assert controller.historyIndex == index and controller.canRedo()
    assert list(controller.selectedClipIds) == selection and controller._playhead.time == playhead
    assert controller.redoLast().get('ok')
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == first_id)['volume'] == .4


@pytest.mark.parametrize('invalid', ['missing_asset', 'missing_lane', 'capacity'])
def test_later_invalid_snapshot_refuses_batch_before_any_write(ctl, monkeypatch, invalid):
    suite, controller, pid = select(ctl)
    if invalid == 'missing_asset':
        controller._clipboard[1].update(track='video', trackId='video', assetId='missing_asset_1234')
    elif invalid == 'missing_lane':
        controller._clipboard[1]['trackId'] = 'missing_lane_1234'
    else:
        monkeypatch.setattr('editor_core.av_links.MAX_CLIPS', 3)
    before = suite._project_path(pid).read_bytes()
    index = controller.historyIndex
    selection = list(controller.selectedClipIds)
    assert controller.pasteAt(2) is False
    assert suite._project_path(pid).read_bytes() == before
    assert controller.historyIndex == index and list(controller.selectedClipIds) == selection


@pytest.mark.ffmpeg
def test_copy_holds_old_snapshot_and_preserves_edited_properties(bilingual):
    suite, pid, asset, _ = bilingual
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app is not None
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    asset_id = asset['assetId']
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset_id, track='video', sourceStart=.3, sourceEnd=1.5, speed=2, volume=.25,
        reverse=True, audioStream=1, fillFrame=True, label='Janela editada'))
    cid = p['clips'][0]['clipId']
    p = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'], muted=True,
        effects=[{'type': 'blur', 'value': .2}]))
    controller.refresh()
    controller.selectClip(cid)
    assert controller.copySelected()
    wanted = dict(p['clips'][0])
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'], label='Mudou depois', volume=.9))
    controller.refresh()
    assert controller.pasteAt(3)
    copy = next(c for c in suite.get_project(pid)['clips'] if c['clipId'] != cid)
    fields = ['assetId', 'sourceStart', 'sourceEnd', 'speed', 'volume', 'reverse', 'audioStream',
              'fillFrame', 'label', 'effects', 'muted']
    assert {k: copy.get(k) for k in fields} == {k: wanted.get(k) for k in fields}


def test_copied_clipboard_from_another_project_cannot_mutate_target_without_asset(ctl):
    suite, controller, pid = ctl
    asset_id = _video(suite, pid)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset_id, track='video'))
    controller.refresh()
    controller.selectClip(p['clips'][0]['clipId'])
    assert controller.copySelected()
    other = suite.create_project(ProjectCreate(name='Outro'))['projectId']
    controller.setProjectId(other)
    before = suite._project_path(other).read_bytes()
    assert controller.pasteAt(0) is False
    assert suite._project_path(other).read_bytes() == before


@pytest.mark.ffmpeg
@pytest.mark.parametrize('preview', [False, True])
def test_duplicate_trimmed_legacy_video_matches_real_picture_audio_and_duration(bilingual, tmp_path, preview, record_property):
    suite, pid, asset, _ = bilingual
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app is not None
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], track='video', sourceStart=.3, sourceEnd=1.5, speed=2,
        volume=.25, audioStream=1))
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    controller.selectClip(p['clips'][0]['clipId'])
    before = suite.get_project(pid)
    assert controller.duplicateSelected()
    after = suite.get_project(pid)
    assert controller.undoLast().get('ok') and suite.get_project(pid)['clips'] == before['clips']
    assert controller.redoLast().get('ok') and suite.get_project(pid)['clips'] == after['clips']
    output = tmp_path / ('clipboard-preview.mp4' if preview else 'clipboard-480p.mp4')
    command, _ = suite._render_command(after, output, profile='quality', encoder='cpu',
        work_dir=tmp_path, preview=preview,
        spec={'resolutionDivisor': 2} if preview else {'resolution': '480p', 'compatibilityPreset': 'tvbox480', 'fps': 10})
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams', '-show_format',
        '-of', 'json', str(output)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    assert video['height'] == (360 if preview else 480) and int(video['nb_read_frames']) == 12
    assert abs(float(probe['format']['duration']) - 1.2) <= .1
    assert len([s for s in probe['streams'] if s['codec_type'] == 'audio']) == 1
    samples = np.frombuffer(subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(output), '-map', '0:a:0',
        '-ar', '16000', '-ac', '1', '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout, dtype='<f4')
    for at in (.25, .85):
        chunk = samples[round((at-.1)*16000):round((at+.1)*16000)]
        assert .017 < np.sqrt(np.mean(chunk ** 2)) < .029
        spectrum = abs(np.fft.rfft(chunk * np.hanning(len(chunk))))
        frequencies = np.fft.rfftfreq(len(chunk), 1/16000)
        assert spectrum[np.argmin(abs(frequencies-660))] > spectrum.max() * .8
        assert spectrum[np.argmin(abs(frequencies-440))] < spectrum.max() * .05
        rgb = subprocess.run([suite.ffmpeg, '-v', 'error', '-ss', str(at), '-i', str(output), '-frames:v', '1',
            '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'],
            check=True, capture_output=True, timeout=30).stdout
        assert len(rgb) == 3 and rgb[0] > 180 and rgb[1] < 30 and rgb[2] < 30
    subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(output), '-f', 'null', '-'],
                   check=True, capture_output=True, timeout=30)
    record_property('clipboard_output', str(output))
    record_property('clipboard_ffprobe', json.dumps(probe))
