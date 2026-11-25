"""Replacing processed audio must preserve edits and shared timeline history."""
import json

import pytest
from PySide6.QtGui import QGuiApplication

from app.bootstrap import create_suite, shutdown_suite
from desktop.controllers.audio_controller import AudioController
from desktop.controllers.timeline_controller import TimelineController
from editor_suite import ClipCreate, ClipPatch, ProjectCreate, TrackPatch
from tests.test_tracks import _inject_asset


@pytest.fixture
def scene(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / 'suite')
    pid = suite.create_project(ProjectCreate(name='Variante segura'))['projectId']
    for aid in ('originalaudio', 'processedone'):
        _inject_asset(suite, pid, aid, 'audio', 10)
    path = suite.projects_root / pid / 'project.json'
    data = json.loads(path.read_bytes())
    data['assets'][-1].update(source='audio-process', sourceAssetId='originalaudio', hasAudio=True)
    path.write_text(json.dumps(data), encoding='utf-8')
    clip = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='music', assetId='originalaudio', timelineStart=3, sourceStart=2, sourceEnd=4,
        volume=.25, speed=2))['clips'][0]
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    timeline.selectClip(clip['clipId'])
    yield suite, pid, clip['clipId'], AudioController(suite), timeline
    shutdown_suite(suite)
    assert app is not None


def test_variant_preserves_identity_trim_gain_speed_and_one_history_entry(scene):
    suite, pid, cid, audio, timeline = scene
    before = suite.get_project(pid)
    old = before['clips'][0]
    assert audio.swapClipSource(pid, cid, 'processedone')
    after = suite.get_project(pid)
    assert after['revision'] == before['revision'] + 1
    expected = {**old, 'assetId': 'processedone'}
    assert after['clips'] == [expected]
    timeline.refresh()
    assert timeline.selectedClipId == cid
    assert timeline.undoLast()['ok']
    assert suite.get_project(pid)['clips'] == [old]
    assert timeline.redoLast()['ok']
    assert suite.get_project(pid)['clips'] == [expected]


@pytest.mark.parametrize('lock', ['clip', 'track'])
def test_locked_variant_refusal_preserves_project_and_history(scene, lock):
    suite, pid, cid, audio, timeline = scene
    if lock == 'clip':
        suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    else:
        suite.patch_track(pid, 'music', TrackPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    assert not audio.swapClipSource(pid, cid, 'processedone')
    assert path.read_bytes() == before
    assert not timeline.canUndo()


@pytest.mark.parametrize('bad', ['unrelated', 'too_short', 'not_audio', 'missing'])
def test_invalid_variant_preserves_file_and_no_history(scene, bad):
    suite, pid, cid, audio, timeline = scene
    path = suite.projects_root / pid / 'project.json'
    data = json.loads(path.read_bytes())
    target = data['assets'][-1]
    if bad == 'unrelated':
        target['sourceAssetId'] = 'anotheraudio'
    elif bad == 'too_short':
        target['duration'] = 3
    elif bad == 'not_audio':
        target['kind'] = 'video'
    path.write_text(json.dumps(data), encoding='utf-8')
    before = path.read_bytes()
    assert not audio.swapClipSource(pid, cid, 'absentasset' if bad == 'missing' else 'processedone')
    assert path.read_bytes() == before
    assert not timeline.canUndo()


def test_disk_failure_keeps_old_clip_and_history(scene, monkeypatch):
    suite, pid, cid, audio, timeline = scene
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    def refuse(_project):
        raise OSError('Disco cheio no ensaio')
    monkeypatch.setattr(suite, '_save_project', refuse)
    assert not audio.swapClipSource(pid, cid, 'processedone')
    assert path.read_bytes() == before
    assert not timeline.canUndo()


def test_stale_revision_cannot_overwrite_another_edit(scene):
    from editor_suite import EditorSuiteError
    suite, pid, cid, audio, timeline = scene
    stale = suite.get_project(pid)['revision']
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=stale, volume=.75))
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    with pytest.raises(EditorSuiteError):
        suite.replace_clip_audio_variant(pid, cid, 'processedone', stale)
    assert path.read_bytes() == before
    assert not timeline.canUndo()


def test_shared_history_does_not_erase_intervening_volume_edit(scene):
    suite, pid, cid, audio, timeline = scene
    old = suite.get_project(pid)['clips'][0]
    assert audio.swapClipSource(pid, cid, 'processedone')
    timeline.refresh()
    assert timeline.setClipVolume(cid, .75)
    assert timeline.undoLast()['ok']
    assert suite.get_project(pid)['clips'][0] == {**old, 'assetId':'processedone'}
    assert timeline.undoLast()['ok']
    assert suite.get_project(pid)['clips'][0] == old
    assert timeline.redoLast()['ok']
    assert timeline.redoLast()['ok']
    assert suite.get_project(pid)['clips'][0]['volume'] == .75


def test_linked_audio_refuses_without_removing_either_member(scene):
    from editor_core.common import SourceAVAssembly
    # A linked relation cannot point its video at a WAV. Explicit unlink is required.
    suite, pid, cid, audio, timeline = scene
    path = suite.projects_root / pid / 'project.json'
    _inject_asset(suite, pid, 'bilingualvideo', 'video', 10)
    data = json.loads(path.read_bytes())
    data['assets'][-1].update(hasAudio=True, audioStreams=[{'ordinal':0,'codec':'aac'}])
    path.write_text(json.dumps(data), encoding='utf-8')
    linked = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId='bilingualvideo', audioTrackId='voice', audioStream=0, sourceStart=1, sourceEnd=3))
    cid = next(c['clipId'] for c in linked['clips'] if c.get('avLinkRole') == 'audio')
    before = path.read_bytes()
    assert not audio.swapClipSource(pid, cid, 'processedone')
    assert path.read_bytes() == before
    assert not timeline.canUndo()
