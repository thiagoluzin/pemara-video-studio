"""Real QML clipboard actions preserve legacy snapshots and commit as a batch."""
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from editor_core.common import ClipCreate, ClipPatch, ProjectCreate, TrackCreate, TrackPatch
from tests.test_commands_desktop import stage as shared_stage, evaluate, key
from tests.test_av_linked_qml import source, linked

stage = shared_stage


def legacy_texts(stage):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Clipboard legado'))['projectId']
    assert stage['projectController'].openProject(pid)
    first = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='text', text='Primeiro', timelineStart=0, duration=1))
    first_id = first['clips'][0]['clipId']
    second = suite.add_clip(pid, ClipCreate(expectedRevision=first['revision'],
        track='caption', text='Segundo', timelineStart=.5, duration=1))
    second_id = next(c['clipId'] for c in second['clips'] if c['clipId'] != first_id)
    ctl = stage['timelineController']
    ctl.refresh()
    ctl.selectClip(first_id)
    ctl.toggleClipSelection(second_id)
    assert ctl.selectionCount == 2
    ctl.setPlayhead(.5)
    QTest.qWait(30)
    return suite, pid, ctl


@pytest.mark.parametrize('operation', ['paste', 'duplicate'])
def test_legacy_later_locked_lane_refuses_whole_clipboard_action(stage, operation):
    suite, pid, ctl = legacy_texts(stage)
    suite.patch_track(pid, 'caption', TrackPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
    ctl.refresh()
    assert ctl.copySelected()
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)
    playhead = ctl._playhead.time
    ok = ctl.pasteAt(2) if operation == 'paste' else ctl.duplicateSelected()
    print(json.dumps({'scenario': ['legacy_lock', operation], 'returned': ok,
        'project_bytes_changed': suite._project_path(pid).read_bytes() != before,
        'history_delta': ctl.historyIndex - history}))
    assert ok is False
    assert suite._project_path(pid).read_bytes() == before
    assert ctl.historyIndex == history
    assert list(ctl.selectedClipIds) == selection
    assert ctl._playhead.time == playhead
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('operation', ['paste', 'duplicate'])
def test_legacy_clipboard_is_one_action_preserving_selection_offsets(stage, operation):
    suite, pid, ctl = legacy_texts(stage)
    before = suite.get_project(pid)
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)
    assert ctl.copySelected()
    assert (ctl.pasteAt(2) if operation == 'paste' else ctl.duplicateSelected())
    after = suite.get_project(pid)
    old_ids = {c['clipId'] for c in before['clips']}
    copies = sorted((c for c in after['clips'] if c['clipId'] not in old_ids), key=lambda c: c['timelineStart'])
    expected_base = 2 if operation == 'paste' else 1.5
    print(json.dumps({'scenario': ['legacy_batch', operation],
        'history_delta': ctl.historyIndex - history,
        'revision_delta': after['revision'] - before['revision'],
        'copy_starts': [c['timelineStart'] for c in copies]}))
    assert ctl.historyIndex == history + 1
    assert after['revision'] == before['revision'] + 1
    assert [c['timelineStart'] for c in copies] == pytest.approx([expected_base, expected_base + .5])
    assert list(ctl.selectedClipIds) == selection
    assert ctl.undoLast().get('ok')
    assert suite.get_project(pid)['clips'] == before['clips']
    assert ctl.redoLast().get('ok')
    assert suite.get_project(pid)['clips'] == after['clips']
    assert not stage['warnings'], stage['warnings']


@pytest.mark.ffmpeg
@pytest.mark.parametrize('operation', ['paste', 'duplicate'])
def test_legacy_video_copy_preserves_trim_speed_gain_and_concrete_lane(stage, tmp_path, operation):
    suite, pid, asset = source(stage, tmp_path)
    existing = {t['trackId'] for t in suite.get_project(pid)['tracks']}
    tracks = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'], kind='video'))
    tid = next(t['trackId'] for t in tracks['tracks'] if t['trackId'] not in existing)
    original = suite.add_clip(pid, ClipCreate(expectedRevision=tracks['revision'],
        assetId=asset['assetId'], track='video', trackId=tid, sourceStart=.3, sourceEnd=1.5, speed=2, volume=.25))
    cid = original['clips'][0]['clipId']
    original = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=original['revision'], label='Trecho editado'))
    ctl = stage['timelineController']
    ctl.refresh()
    ctl.selectClip(cid)
    assert ctl.copySelected()
    history = ctl.historyIndex
    before = suite.get_project(pid)
    assert (ctl.pasteAt(1.5) if operation == 'paste' else ctl.duplicateSelected())
    after = suite.get_project(pid)
    copied = next(c for c in after['clips'] if c['clipId'] != cid)
    wanted = next(c for c in before['clips'] if c['clipId'] == cid)
    fields = ['assetId', 'track', 'trackId', 'sourceStart', 'sourceEnd', 'speed', 'volume', 'label']
    print(json.dumps({'scenario': ['legacy_snapshot', operation],
        'changed_fields': [k for k in fields if copied.get(k) != wanted.get(k)]}))
    assert {k: copied.get(k) for k in fields} == {k: wanted.get(k) for k in fields}
    assert copied['timelineStart'] == pytest.approx(1.5 if operation == 'paste' else .6)
    assert ctl.historyIndex == history + 1 and after['revision'] == before['revision'] + 1
    assert ctl.undoLast().get('ok')
    assert suite.get_project(pid)['clips'] == before['clips']
    assert ctl.redoLast().get('ok')
    assert suite.get_project(pid)['clips'] == after['clips']
    assert not stage['warnings'], stage['warnings']


def test_legacy_copy_paste_keyboard_dispatches_one_batch(stage):
    suite, pid, ctl = legacy_texts(stage)
    ctl.setPlayhead(1.5)
    before = suite.get_project(pid)
    history = ctl.historyIndex
    evaluate(stage, 'contentItem.forceActiveFocus()')
    key(stage, Qt.Key_C, Qt.ControlModifier)
    key(stage, Qt.Key_V, Qt.ControlModifier)
    assert len(suite.get_project(pid)['clips']) == 4
    assert ctl.historyIndex == history + 1
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert suite.get_project(pid)['clips'] == before['clips']
    key(stage, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert len(suite.get_project(pid)['clips']) == 4
    assert not stage['warnings'], stage['warnings']


@pytest.mark.ffmpeg
@pytest.mark.parametrize('operation', ['paste', 'duplicate'])
def test_mixed_pair_and_legacy_caption_keep_relations_and_history(stage, tmp_path, operation):
    suite, pid, p = linked(stage, tmp_path)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='caption',
        text='Legenda portuguesa', timelineStart=.2, duration=.4))
    caption = next(c for c in p['clips'] if c['track'] == 'caption')
    ctl = stage['timelineController']
    ctl.refresh()
    ctl.selectClip(caption['clipId'])
    assert ctl.copySelected()
    old_clipboard = json.dumps(ctl._clipboard, sort_keys=True)
    video = next(c for c in p['clips'] if c.get('avLinkRole') == 'video')
    ctl.selectClip(video['clipId'])
    ctl.toggleClipSelection(caption['clipId'])
    assert ctl.selectionCount == 3
    if operation == 'paste':
        assert ctl.copySelected()
    history = ctl.historyIndex
    before = suite.get_project(pid)
    assert (ctl.pasteAt(1.5) if operation == 'paste' else ctl.duplicateSelected())
    after = suite.get_project(pid)
    original_ids = {c['clipId'] for c in before['clips']}
    copies = [c for c in after['clips'] if c['clipId'] not in original_ids]
    assert len(copies) == 3
    copied_pair = [c for c in copies if c.get('avLinkId')]
    assert len(copied_pair) == 2 and len({c['avLinkId'] for c in copied_pair}) == 1
    assert copied_pair[0]['avLinkId'] != video['avLinkId']
    assert all(c['audioStream'] == 1 for c in copied_pair)
    assert ctl.historyIndex == history + 1 and after['revision'] == before['revision'] + 1
    if operation == 'duplicate':
        assert json.dumps(ctl._clipboard, sort_keys=True) == old_clipboard
    assert ctl.undoLast().get('ok') and suite.get_project(pid)['clips'] == before['clips']
    assert ctl.redoLast().get('ok') and suite.get_project(pid)['clips'] == after['clips']
    assert not stage['warnings'], stage['warnings']
