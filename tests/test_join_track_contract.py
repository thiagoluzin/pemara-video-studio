"""Prepared R03 contracts; copy into a fresh private baseline after parent gates.

No result is claimed by this draft. Inputs use real generated/imported media.
"""
import copy
import hashlib
import json
from pathlib import Path
import subprocess

import pytest

from copilot.task_groups import get_history
from editor_core.common import ClipCreate, ClipJoin, ClipPatch, EditorSuiteError, TrackCreate, TrackPatch
from editor_core.edit_commands import AddMarkerCommand, EditCommandManager, JoinClipsCommand
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_commands_desktop import stage as shared_stage, evaluate

bilingual = shared_bilingual
stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def revision(suite, pid):
    return suite.get_project(pid)['revision']


def pair(suite, pid, asset, kind, different_track=False):
    clips = []
    for index in range(2):
        track_id = kind
        if index and different_track:
            prior = {track['trackId'] for track in suite.get_project(pid)['tracks']}
            project = suite.add_track(pid, TrackCreate(expectedRevision=revision(suite, pid), kind=kind, name='Outra faixa'))
            fresh = [track for track in project['tracks'] if track['trackId'] not in prior]
            assert len(fresh) == 1
            track_id = fresh[0]['trackId']
        before = {clip['clipId'] for clip in suite.get_project(pid)['clips']}
        fields = dict(expectedRevision=revision(suite, pid), track=kind, trackId=track_id, timelineStart=index * 0.6)
        if kind in ('text', 'caption'):
            fields.update(text=f'Parte {index + 1}', duration=0.6)
        else:
            fields.update(assetId=asset['assetId'], sourceStart=0.3 + index * 0.6,
                          sourceEnd=0.9 + index * 0.6, audioStream=1)
            if kind == 'voice':
                fields['mediaComponent'] = 'audio'
        project = suite.add_clip(pid, ClipCreate(**fields))
        fresh = [clip for clip in project['clips'] if clip['clipId'] not in before]
        assert len(fresh) == 1
        clips.append(fresh[0])
    assert clips[0]['track'] == clips[1]['track'] == kind
    assert (clips[0]['trackId'] != clips[1]['trackId']) == different_track
    return clips


@pytest.mark.parametrize('kind', ['video', 'voice', 'text', 'caption'])
@pytest.mark.parametrize('scenario', ['unlocked', 'clip_first', 'clip_second', 'track_locked', 'different_track', 'stale_revision'])
def test_join_concrete_track_and_lock_contract(bilingual, record_property, kind, scenario):
    suite, pid, asset, _ = bilingual
    clips = pair(suite, pid, asset, kind, scenario == 'different_track')
    expected = None
    if scenario.startswith('clip_'):
        index = 0 if scenario == 'clip_first' else 1
        suite.patch_clip(pid, clips[index]['clipId'], ClipPatch(expectedRevision=revision(suite, pid), locked=True))
        expected = 'CLIP_LOCKED'
    elif scenario == 'track_locked':
        suite.patch_track(pid, clips[0]['trackId'], TrackPatch(expectedRevision=revision(suite, pid), locked=True))
        expected = 'TRACK_LOCKED'
    elif scenario == 'different_track':
        expected = 'JOIN_TRACK_MISMATCH'
    elif scenario == 'stale_revision':
        expected = 'REVISION_CONFLICT'
    with suite.lock:
        before = suite.get_project(pid)
        old_bytes = suite._project_path(pid).read_bytes()
        observed = None
        try:
            suite.join_clips(pid, ClipJoin(expectedRevision=before['revision'] - (scenario == 'stale_revision'),
                                          clipIds=[clip['clipId'] for clip in clips]))
        except EditorSuiteError as exc:
            observed = exc.code
        after = suite.get_project(pid)
        new_bytes = suite._project_path(pid).read_bytes()
        record_property('join_track_observation', json.dumps({
            'kind': kind, 'scenario': scenario, 'expected_error': expected, 'observed_error': observed,
            'before_revision': before['revision'], 'after_revision': after['revision'],
            'before_sha256': hashlib.sha256(old_bytes).hexdigest(), 'after_sha256': hashlib.sha256(new_bytes).hexdigest(),
            'before_clips': before['clips'], 'after_clips': after['clips'],
        }, ensure_ascii=False))
        assert observed == expected
        if expected is not None:
            assert new_bytes == old_bytes
            assert after['revision'] == before['revision'] and after['clips'] == before['clips']
        else:
            assert after['revision'] == before['revision'] + 1 and len(after['clips']) == 1
            assert after['clips'][0]['clipId'] == clips[0]['clipId']
            assert after['clips'][0]['trackId'] == clips[0]['trackId']
            assert after['clips'][0]['duration'] == pytest.approx(1.2)
            if kind in ('text', 'caption'):
                assert after['clips'][0]['text'] == 'Parte 1 Parte 2'
            else:
                assert after['clips'][0]['sourceStart'] == pytest.approx(0.3)
                assert after['clips'][0]['sourceEnd'] == pytest.approx(1.5)


@pytest.mark.parametrize('kind', ['video', 'voice'])
@pytest.mark.parametrize('scenario', ['track_locked', 'different_track'])
def test_refused_join_preserves_real_redo(bilingual, kind, scenario):
    suite, pid, asset, _ = bilingual
    clips = pair(suite, pid, asset, kind, scenario == 'different_track')
    if scenario == 'track_locked':
        suite.patch_track(pid, clips[0]['trackId'], TrackPatch(expectedRevision=revision(suite, pid), locked=True))
    history = get_history(suite)
    manager = EditCommandManager(suite, history)
    manager.execute(pid, AddMarkerCommand(time=0.2, marker_label='Redo que deve sobreviver'))
    manager.undo(pid)
    assert manager.can_redo(pid)
    with suite.lock:
        before = suite.get_project(pid)
        before_bytes = suite._project_path(pid).read_bytes()
        redo = copy.deepcopy(history._redo[pid])
        expected = 'TRACK_LOCKED' if scenario == 'track_locked' else 'JOIN_TRACK_MISMATCH'
        with pytest.raises(EditorSuiteError) as error:
            manager.execute(pid, JoinClipsCommand(clip_ids=tuple(clip['clipId'] for clip in clips)))
        assert error.value.code == expected
        assert suite._project_path(pid).read_bytes() == before_bytes
        assert suite.get_project(pid)['clips'] == before['clips']
        assert manager.can_redo(pid) and history._redo[pid] == redo
    manager.redo(pid)
    restored = suite.get_project(pid)
    assert any(marker['label'] == 'Redo que deve sobreviver' for marker in restored['markers'])


@pytest.mark.parametrize('kind', ['video', 'voice'])
def test_successful_join_is_one_history_action_and_roundtrips(bilingual, kind):
    suite, pid, asset, _ = bilingual
    clips = pair(suite, pid, asset, kind)
    manager = EditCommandManager(suite, get_history(suite))
    with suite.lock:
        before = suite.get_project(pid)
        joined = manager.execute(pid, JoinClipsCommand(clip_ids=tuple(clip['clipId'] for clip in clips)))
        assert joined['revision'] == before['revision'] + 1
        assert len(joined['clips']) == 1
        assert len(manager.describe_stack(pid)) == 1
        assert manager.describe_stack(pid)[0]['label'] == 'Juntar clipes'
        manager.undo(pid)
        undone = suite.get_project(pid)
        assert undone['clips'] == before['clips']
        manager.redo(pid)
        redone = suite.get_project(pid)
        assert redone['clips'] == joined['clips']
        assert not manager.can_redo(pid)


@pytest.mark.parametrize('kind', ['video', 'voice'])
def test_join_durable_failure_preserves_project_and_redo(bilingual, monkeypatch, kind):
    """Inject only the final project writer failure; real suite/history remain active."""
    import editor_core.storage as storage
    suite, pid, asset, _ = bilingual
    clips = pair(suite, pid, asset, kind)
    history = get_history(suite)
    manager = EditCommandManager(suite, history)
    manager.execute(pid, AddMarkerCommand(time=0.2, marker_label='Redo após erro de disco'))
    manager.undo(pid)
    assert manager.can_redo(pid)
    writer = storage._atomic_json
    target = suite._project_path(pid)

    def fail_project(path, payload):
        if Path(path) == target:
            raise OSError('Falha durável injetada no projeto de teste')
        return writer(path, payload)

    with suite.lock:
        before = suite.get_project(pid)
        old_bytes = target.read_bytes()
        redo = copy.deepcopy(history._redo[pid])
        with monkeypatch.context() as fault:
            fault.setattr(storage, '_atomic_json', fail_project)
            with pytest.raises(OSError, match='Falha durável injetada'):
                manager.execute(pid, JoinClipsCommand(clip_ids=tuple(clip['clipId'] for clip in clips)))
        assert target.read_bytes() == old_bytes
        assert suite.get_project(pid)['revision'] == before['revision']
        assert suite.get_project(pid)['clips'] == before['clips']
        assert manager.can_redo(pid) and history._redo[pid] == redo
    manager.redo(pid)
    result = suite.get_project(pid)
    assert any(marker['label'] == 'Redo após erro de disco' for marker in result['markers'])


@pytest.mark.parametrize('scenario', ['unlocked', 'track_locked', 'different_track'])
def test_actual_qml_join_button_respects_concrete_track_and_history(stage, tmp_path, scenario):
    from PySide6.QtCore import QObject, QPoint, Qt
    from PySide6.QtTest import QTest
    from editor_core.common import ProjectCreate
    suite = stage['suite']
    source = tmp_path / 'Fonte real para juntar # Português.mkv'
    subprocess.run([suite.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=160x90:r=10:d=2',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
                    '-f', 'lavfi', '-i', 'sine=frequency=660:duration=2',
                    '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(source)],
                   capture_output=True, check=True, timeout=30)
    pid = suite.create_project(ProjectCreate(name='Juntar pelo botão real', fps=10))['projectId']
    asset = suite.add_local_file(pid, source)
    clips = pair(suite, pid, asset, 'video', scenario == 'different_track')
    if scenario == 'track_locked':
        suite.patch_track(pid, clips[0]['trackId'], TrackPatch(expectedRevision=revision(suite, pid), locked=True))
    stage['projectController'].openProject(pid)
    evaluate(stage, 'timelineController.setProjectId(projectController.currentProjectId); playerController.setProjectId(projectController.currentProjectId)')
    ctl = stage['timelineController']
    ctl.selectClip(clips[0]['clipId'])
    ctl.toggleClipSelection(clips[1]['clipId'])
    QTest.qWait(100)
    buttons = [item for item in stage['win'].findChildren(QObject)
               if item.property('text') == '🔗 Juntar' and item.metaObject().indexOfProperty('pressed') >= 0]
    assert len(buttons) == 1
    button = buttons[0]
    assert button.property('visible') and button.property('enabled')
    point = button.mapToScene(QPoint(int(button.property('width') / 2), int(button.property('height') / 2)))
    assert 0 <= point.x() < stage['win'].width() and 0 <= point.y() < stage['win'].height()
    messages = []
    ctl.errorOccurred.connect(messages.append)
    with suite.lock:
        before = suite.get_project(pid)
        old_bytes = suite._project_path(pid).read_bytes()
        QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier, QPoint(int(point.x()), int(point.y())))
        QTest.qWait(50)
        after = suite.get_project(pid)
        if scenario == 'unlocked':
            assert not messages
            assert after['revision'] == before['revision'] + 1 and len(after['clips']) == 1
            assert after['clips'][0]['clipId'] == clips[0]['clipId']
        else:
            expected = 'TRACK_LOCKED' if scenario == 'track_locked' else 'JOIN_TRACK_MISMATCH'
            assert any(expected in message for message in messages), messages
            assert suite._project_path(pid).read_bytes() == old_bytes
            assert after['clips'] == before['clips']
    if scenario == 'unlocked':
        assert ctl.undoLast()
        assert suite.get_project(pid)['clips'] == before['clips']
        assert ctl.redoLast()
        assert suite.get_project(pid)['clips'] == after['clips']
