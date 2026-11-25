"""Real QML Slip input and stale context, including duplicated physical IDs."""
import os
from pathlib import Path
import pytest
from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtTest import QTest
from editor_core.common import ClipCreate, ClipPatch, ProjectDuplicate, SequenceCreate
from tests.test_slip_desktop import selected_pair, slip_dialog
from tests import test_commands_desktop as command_tests
from tests.test_commands_desktop import evaluate, key

shared_stage = command_tests.stage

pytestmark = pytest.mark.ffmpeg


@pytest.fixture
def stage(request):
    current = request.getfixturevalue('shared_stage')
    yield current
    # Deliver decoder/dialog cleanup while the original QML scene is alive.
    evaluate(current, 'slipDialog.close()')
    player = current['playerController']
    player.pauseSequence()
    player.preview.shutdown()
    player._player.stop()
    player._player.setSource(QUrl())
    QTest.qWait(50)


def open_slip(stage):
    assert evaluate(stage, 'executeCommand("timeline.slip")')
    field = stage['win'].findChild(QObject, 'slipDeltaField')
    field.setProperty('text', '0,25')
    QTest.qWait(30)
    assert slip_dialog(stage).property('visible')
    return field


def test_project_switch_with_identical_clip_ids_refuses_old_dialog(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    old_ids = {c['clipId'] for c in assembled['clips']}
    added = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=assembled['clips'][0]['assetId'], sourceStart=.3, sourceEnd=1.5, timelineStart=3))
    target = next(c['clipId'] for c in added['clips'] if c['clipId'] not in old_ids)
    ctl.refresh()
    ctl.selectClip(target)
    assert ctl.selectionCount == 1 and ctl.slipLogicalTargetId() == target
    clone = suite.duplicate_project(pid, ProjectDuplicate(expectedRevision=suite.get_project(pid)['revision'], name='Independent clone'))
    other = clone['projectId']
    assert target in {c['clipId'] for c in clone['clips']}
    open_slip(stage)
    assert stage['projectController'].openProject(other)
    QTest.qWait(40)
    ctl.selectClip(target)
    QTest.qWait(40)
    assert ctl.slipLogicalTargetId() == target
    paths = [suite._project_path(p) for p in (pid, other)]
    before = [p.read_bytes() for p in paths]
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)
    if slip_dialog(stage).property('visible'):
        assert evaluate(stage, 'slipDialog.apply()') is False
    assert [p.read_bytes() for p in paths] == before
    assert ctl.historyIndex == history and list(ctl.selectedClipIds) == selection
    assert not stage['warnings'], stage['warnings']


def test_external_revision_refuses_old_dialog_without_swallowing_new_edit(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    open_slip(stage)
    target = ctl.slipLogicalTargetId()
    suite.patch_clip(pid, target, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], volume=.45))
    ctl.refresh()
    QTest.qWait(40)
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    if slip_dialog(stage).property('visible'):
        assert evaluate(stage, 'slipDialog.apply()') is False
    assert path.read_bytes() == before and ctl.historyIndex == history
    assert not stage['warnings'], stage['warnings']


def test_actual_keys_type_delta_move_cursor_and_enter_without_timeline_shortcuts(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    before = suite.get_project(pid)
    selection = list(ctl.selectedClipIds)
    history = ctl.historyIndex
    assert evaluate(stage, 'executeCommand("timeline.slip")')
    field = stage['win'].findChild(QObject, 'slipDeltaField')
    for value in (Qt.Key_0, Qt.Key_Comma, Qt.Key_2, Qt.Key_5):
        key(stage, value)
    assert field.property('text') == '0,25'
    caret = field.property('cursorPosition')
    playhead = ctl._playhead.time
    key(stage, Qt.Key_Left)
    assert field.property('cursorPosition') == caret - 1
    assert ctl._playhead.time == playhead
    assert suite.get_project(pid)['clips'] == before['clips'] and ctl.historyIndex == history
    key(stage, Qt.Key_Return)
    assert not slip_dialog(stage).property('visible')
    after = suite.get_project(pid)
    assert ctl.historyIndex == history + 1 and list(ctl.selectedClipIds) == selection
    for old in before['clips']:
        new = next(c for c in after['clips'] if c['clipId'] == old['clipId'])
        assert abs(new['sourceStart'] - old['sourceStart'] - .25) < 1e-6
        assert new['timelineStart'] == old['timelineStart']
    assert ctl.undoLast()['ok']
    assert suite.get_project(pid)['clips'] == before['clips']
    assert ctl.redoLast()['ok']
    assert suite.get_project(pid)['clips'] == after['clips']
    assert not stage['warnings'], stage['warnings']


def test_cancel_reopen_and_replay_cannot_apply_a_previous_dialog(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    target = ctl.slipLogicalTargetId()
    open_slip(stage)
    old = slip_dialog(stage).property('contextToken')
    assert old
    evaluate(stage, 'slipDialog.close()')
    QTest.qWait(30)
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    assert ctl.slipSelected(.25, target, old) is False
    assert path.read_bytes() == before and ctl.historyIndex == history
    open_slip(stage)
    current = slip_dialog(stage).property('contextToken')
    assert current and current != old
    assert evaluate(stage, 'slipDialog.apply()')
    after = path.read_bytes()
    assert ctl.historyIndex == history + 1
    assert ctl.slipSelected(.25, target, current) is False
    assert path.read_bytes() == after and ctl.historyIndex == history + 1
    assert not stage['warnings'], stage['warnings']


def test_revision_changes_between_validation_and_command_commit_are_refused(stage, tmp_path, monkeypatch):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    open_slip(stage)
    target = ctl.slipLogicalTargetId()
    execute = ctl._execute
    external = {}
    history = ctl.historyIndex

    def concurrent_edit(command, **kwargs):
        suite.patch_clip(pid, target, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], volume=.45))
        external['bytes'] = suite._project_path(pid).read_bytes()
        return execute(command, **kwargs)

    monkeypatch.setattr(ctl, '_execute', concurrent_edit)
    assert evaluate(stage, 'slipDialog.apply()') is False
    assert suite._project_path(pid).read_bytes() == external['bytes']
    assert ctl.historyIndex == history
    assert not stage['warnings'], stage['warnings']


def test_invalid_delta_keeps_dialog_usable_for_a_corrected_value(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    field = open_slip(stage)
    token = slip_dialog(stage).property('contextToken')
    target = ctl.slipLogicalTargetId()
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    assert ctl.slipSelected(float('nan'), target, token) is False
    assert suite._project_path(pid).read_bytes() == before and ctl.historyIndex == history
    field.setProperty('text', '0,25')
    assert evaluate(stage, 'slipDialog.apply()')
    assert ctl.historyIndex == history + 1
    assert not stage['warnings'], stage['warnings']


def test_sequence_roundtrip_refuses_old_dialog_even_with_original_selection(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    old_ids = {c['clipId'] for c in assembled['clips']}
    added = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=assembled['clips'][0]['assetId'], sourceStart=.3, sourceEnd=1.5, timelineStart=3))
    target = next(c['clipId'] for c in added['clips'] if c['clipId'] not in old_ids)
    root = suite.get_project(pid)['activeSequenceId']
    updated = suite.create_sequence(pid, SequenceCreate(expectedRevision=suite.get_project(pid)['revision'], name='Other'))
    other = next(s['sequenceId'] for s in updated['sequences'] if s['sequenceId'] != root)
    ctl.refresh()
    ctl.selectClip(target)
    assert ctl.slipLogicalTargetId() == target
    open_slip(stage)
    project = stage['projectController']
    assert project.openSequence(other)
    assert project.openSequence(root)
    ctl.selectClip(target)
    QTest.qWait(40)
    assert ctl.slipLogicalTargetId() == target
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    if slip_dialog(stage).property('visible'):
        assert evaluate(stage, 'slipDialog.apply()') is False
    assert suite._project_path(pid).read_bytes() == before and ctl.historyIndex == history
    assert not stage['warnings'], stage['warnings']


def test_failed_durable_save_keeps_dialog_and_existing_redo_for_retry(stage, tmp_path, monkeypatch):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    target = ctl.slipLogicalTargetId()
    assert ctl.setClipVolume(target, .45)
    assert ctl.undoLast()['ok'] and ctl.canRedo()
    open_slip(stage)
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    replace = os.replace

    def refuse(src, dst):
        if Path(dst) == path:
            raise OSError('Slip context diagnostic: durable replacement refused')
        return replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, 'replace', refuse)
        assert evaluate(stage, 'slipDialog.apply()') is False
    assert path.read_bytes() == before and ctl.historyIndex == history and ctl.canRedo()
    assert slip_dialog(stage).property('visible')
    assert evaluate(stage, 'slipDialog.apply()')
    assert ctl.historyIndex == history + 1 and not ctl.canRedo()
    assert ctl.undoLast()['ok']
    assert suite.get_project(pid)['clips'] == assembled['clips']
    assert not stage['warnings'], stage['warnings']


def test_failed_reopen_cannot_fall_back_to_unbound_legacy_application(stage, tmp_path):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    open_slip(stage)
    target = ctl.slipLogicalTargetId()
    suite.patch_clip(pid, target, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], volume=.45))
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    # Requesting another dialog fails because its displayed model is obsolete.
    # Any still-open prior dialog must remain unable to apply through the old API.
    assert suite.get_project(pid)['revision'] != ctl._revision
    evaluate(stage, 'slipDialog.request()')
    assert evaluate(stage, 'slipDialog.apply()') is False
    assert suite._project_path(pid).read_bytes() == before and ctl.historyIndex == history
    assert not stage['warnings'], stage['warnings']
