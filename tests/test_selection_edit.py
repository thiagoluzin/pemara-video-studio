"""Selection actions retain relative placement, relationships and atomic history."""
import pytest
from tests.test_timeline_edicao import ctl as shared_ctl, _video
from editor_suite import ClipGroup, TrackCreate

ctl = shared_ctl


def setup(ctl):
    suite, controller, pid = ctl
    aid = _video(suite, pid, 'selection', 2)
    assert controller.addClipFromAsset('video', aid, 1)
    assert controller.addClipFromAsset('video', aid, 4)
    ids = [c['clipId'] for c in suite.get_project(pid)['clips']]
    controller.selectClip(ids[0]); controller.addToSelection(ids[1])
    controller.setSnapEnabled(False)
    return suite, controller, pid, ids


def test_drag_moves_entire_selection_as_one_history_action(ctl):
    suite, controller, pid, ids = setup(ctl)
    index = controller.historyIndex
    assert controller.dragBegin(ids[0])
    controller.dragTo(2, 'move')
    assert controller.dragCommit()
    assert [c['timelineStart'] for c in suite.get_project(pid)['clips']] == [2, 5]
    assert controller.historyIndex == index+1
    controller.undoLast()
    assert [c['timelineStart'] for c in suite.get_project(pid)['clips']] == [1, 4]


def test_copy_of_group_has_independent_group_identity(ctl):
    suite, controller, pid, ids = setup(ctl)
    result = suite.group_clips(pid, ClipGroup(expectedRevision=suite.get_project(pid)['revision'], clipIds=ids))
    old = result['groupId']
    controller.refresh()
    assert controller.copySelected() and controller.pasteAt(10)
    groups = [c['groupId'] for c in suite.get_project(pid)['clips']]
    assert groups[:2] == [old, old]
    assert groups[2] == groups[3] and groups[2] != old


def test_group_selection_move_floor_and_ungroup_keep_shapes_and_history(ctl):
    suite, controller, pid, ids = setup(ctl)
    assert controller.groupSelected()
    controller.clearSelection(); controller.selectClip(ids[1])
    assert set(controller.selectedClipIds) == set(ids) and controller.selectedClipId == ids[1]
    assert controller.dragBegin(ids[1])
    assert controller.dragTo(0, 'move') == 3
    assert controller.dragPositions == {ids[0]: 0, ids[1]: 3}
    assert controller.dragCommit()
    assert [c['timelineStart'] for c in suite.get_project(pid)['clips']] == [0, 3]
    assert controller.ungroupSelected()
    controller.selectClip(ids[0])
    assert controller.selectedClipIds == [ids[0]]
    assert controller.undoLast()['ok']
    assert {c.get('groupId') for c in suite.get_project(pid)['clips']} != {None}


@pytest.mark.parametrize('locked', ['clip', 'track'])
def test_locks_refuse_entire_move_and_group_without_writes(ctl, locked):
    suite, controller, pid, ids = setup(ctl)
    project = suite._load_project(pid)
    if locked == 'clip': project['clips'][1]['locked'] = True
    else: next(t for t in project['tracks'] if t['trackId'] == 'video')['locked'] = True
    suite._save_project(project); controller.refresh()
    before = suite._project_path(pid).read_bytes(); index = controller.historyIndex
    assert not controller.dragBegin(ids[0])
    assert not controller.dragPositions and not controller.groupSelected()
    assert suite._project_path(pid).read_bytes() == before and controller.historyIndex == index


def test_move_cancel_noop_and_stale_revision_do_not_write(ctl):
    suite, controller, pid, ids = setup(ctl)
    before = suite._project_path(pid).read_bytes(); index = controller.historyIndex
    assert controller.dragBegin(ids[0])
    controller.dragTo(2); controller.dragCancel()
    assert not controller.dragCommit() and suite._project_path(pid).read_bytes() == before
    assert controller.dragBegin(ids[0]); assert controller.dragCommit()
    assert controller.historyIndex == index and suite._project_path(pid).read_bytes() == before
    assert controller.dragBegin(ids[0]); controller.dragTo(2)
    assert controller.setDefaultImageDuration(2.5)
    current = suite._project_path(pid).read_bytes()
    assert not controller.dragCommit() and not controller.dragPositions
    assert suite._project_path(pid).read_bytes() == current


def test_paste_and_duplicate_select_new_independent_groups_and_restore_selection(ctl):
    suite, controller, pid, ids = setup(ctl)
    assert controller.groupSelected() and controller.copySelected()
    assert controller.pasteAt(10)
    copied = controller.selectedClipIds
    assert len(copied) == 2 and not set(copied) & set(ids)
    assert controller.undoLast()['ok'] and controller.selectedClipIds == ids
    assert controller.redoLast()['ok'] and controller.selectedClipIds == copied
    assert controller.duplicateSelected()
    duplicated = controller.selectedClipIds
    assert len(duplicated) == 2 and not set(duplicated) & set(ids+copied)
    groups = {c['groupId'] for c in suite.get_project(pid)['clips']}
    assert len(groups) == 3


def test_cross_track_move_validates_destination_and_locks(ctl):
    suite, controller, pid, ids = setup(ctl)
    added = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'], kind='video', name='V2'))
    target = next(t['trackId'] for t in added['tracks'] if t['kind'] == 'video' and t['trackId'] != 'video')
    controller.refresh()
    before = suite._project_path(pid).read_bytes()
    assert not controller.moveClipToTrack(ids[0], 'absent')
    assert suite._project_path(pid).read_bytes() == before
    assert controller.moveClipToTrack(ids[0], target)
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == ids[0])['trackId'] == target
    controller.undoLast()
    p = suite._load_project(pid)
    next(t for t in p['tracks'] if t['trackId'] == target)['locked'] = True
    suite._save_project(p); controller.refresh()
    before = suite._project_path(pid).read_bytes()
    assert not controller.moveClipToTrack(ids[0], target)
    assert suite._project_path(pid).read_bytes() == before
