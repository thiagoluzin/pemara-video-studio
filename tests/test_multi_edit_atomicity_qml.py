"""Multiple logical AV targets must commit/refuse together in the real Qt scene."""
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from editor_core.common import ClipPatch, SourceAVAssembly, TrackCreate, TrackPatch
from tests.test_av_linked_qml import source
from tests.test_commands_desktop import stage as shared_stage, evaluate, key

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def two_pairs(stage, tmp_path):
    suite, pid, asset = source(stage, tmp_path)
    original_tracks = {t['trackId'] for t in suite.get_project(pid)['tracks']}
    video = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'], kind='video'))
    video_id = next(t['trackId'] for t in video['tracks'] if t['trackId'] not in original_tracks)
    before_audio = {t['trackId'] for t in video['tracks']}
    audio = suite.add_track(pid, TrackCreate(expectedRevision=video['revision'], kind='voice'))
    audio_id = next(t['trackId'] for t in audio['tracks'] if t['trackId'] not in before_audio)
    first = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=audio['revision'],
        assetId=asset['assetId'], audioTrackId='voice', sourceStart=.3, sourceEnd=1.5, audioStream=1))
    original_ids = {c['clipId'] for c in first['clips']}
    both = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=first['revision'],
        assetId=asset['assetId'], trackId=video_id, audioTrackId=audio_id,
        sourceStart=.3, sourceEnd=1.5, audioStream=0))
    second = [c for c in both['clips'] if c['clipId'] not in original_ids]
    assert len(second) == 2 and len(both['clips']) == 4
    stage['timelineController'].refresh()
    QTest.qWait(50)
    return suite, pid, first['clips'], second


def select_pairs(stage, first, second):
    ctl = stage['timelineController']
    ctl.selectClip(next(c['clipId'] for c in first if c['avLinkRole'] == 'video'))
    ctl.toggleClipSelection(next(c['clipId'] for c in second if c['avLinkRole'] == 'video'))
    assert ctl.selectionCount == 4
    ctl.setPlayhead(.6)
    return ctl


@pytest.mark.parametrize('operation', ['delete', 'split'])
@pytest.mark.parametrize('lock', ['clip', 'track'])
def test_later_blocked_partner_refuses_all_selected_targets_without_changes(stage, tmp_path, operation, lock):
    suite, pid, first, second = two_pairs(stage, tmp_path)
    partner = next(c for c in second if c['avLinkRole'] == 'audio')
    if lock == 'clip':
        suite.patch_clip(pid, partner['clipId'], ClipPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    else:
        suite.patch_track(pid, partner['trackId'], TrackPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    stage['timelineController'].refresh()
    ctl = select_pairs(stage, first, second)
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)
    playhead = ctl._playhead.time
    ok = ctl.deleteSelected() if operation == 'delete' else ctl.splitAllAtPlayhead()
    print(json.dumps({'scenario': [operation, lock], 'returned': ok,
        'project_bytes_changed': suite._project_path(pid).read_bytes() != before,
        'history_delta': ctl.historyIndex - history,
        'selection_changed': list(ctl.selectedClipIds) != selection}))
    assert ok is False
    assert suite._project_path(pid).read_bytes() == before
    assert ctl.historyIndex == history
    assert list(ctl.selectedClipIds) == selection
    assert ctl._playhead.time == playhead
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('operation', ['delete', 'split'])
def test_keyboard_action_edits_two_pairs_with_one_history_entry_and_undo_redo(stage, tmp_path, operation):
    suite, pid, first, second = two_pairs(stage, tmp_path)
    ctl = select_pairs(stage, first, second)
    before = suite.get_project(pid)
    history = ctl.historyIndex
    evaluate(stage, 'contentItem.forceActiveFocus()')
    key(stage, Qt.Key_Delete if operation == 'delete' else Qt.Key_K,
        Qt.NoModifier if operation == 'delete' else Qt.ControlModifier)
    after = suite.get_project(pid)
    assert len(after['clips']) == (0 if operation == 'delete' else 8)
    assert after['revision'] == before['revision'] + 1
    assert ctl.historyIndex == history + 1 and ctl.selectionCount == 0
    assert ctl.undoLast().get('ok')
    assert suite.get_project(pid)['clips'] == before['clips']
    assert ctl.redoLast().get('ok')
    assert suite.get_project(pid)['clips'] == after['clips']
    assert not stage['warnings'], stage['warnings']
