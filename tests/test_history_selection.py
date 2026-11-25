"""History restores relevant ordered selection, including after a logical delete."""
import errno
import pytest
from tests.test_timeline_edicao import ctl as shared_ctl, _video

ctl = shared_ctl


def populate(ctl):
    suite, controller, pid = ctl
    aid = _video(suite, pid, 'history', 2)
    assert controller.addClipFromAsset('video', aid, 0)
    assert controller.addClipFromAsset('video', aid, 2)
    clips = [c['clipId'] for c in suite.get_project(pid)['clips']]
    controller.selectClip(clips[0])
    controller.addToSelection(clips[1])
    return suite, controller, pid, clips


def test_delete_undo_restores_ordered_selection_and_redo_clears_it(ctl):
    suite, controller, pid, ids = populate(ctl)
    assert controller.selectedClipIds == ids
    before = len(controller.historyStack())
    assert controller.deleteSelected()
    assert not controller.selectedClipIds and not suite.get_project(pid)['clips']

    assert len(controller.historyStack()) == before + 1
    assert controller.undoLast()['ok']
    assert controller.selectedClipIds == ids and controller.selectedClipId == ids[-1]
    assert suite.get_project(pid)['duration'] == 4
    assert controller.redoLast()['ok']
    assert not controller.selectedClipIds and not suite.get_project(pid)['clips']


def test_split_and_history_jump_restore_each_boundary_selection(ctl):
    suite, controller, pid, ids = populate(ctl)
    controller.selectClip(ids[0])
    before = controller.historyIndex
    assert controller.splitClip(ids[0], 1)
    assert not controller.selectedClipIds and len(suite.get_project(pid)['clips']) == 3
    after = controller.historyIndex
    assert after == before + 1
    assert controller.jumpHistory(before)
    assert controller.selectedClipIds == [ids[0]] and len(suite.get_project(pid)['clips']) == 2
    assert controller.jumpHistory(after)
    assert not controller.selectedClipIds and len(suite.get_project(pid)['clips']) == 3


def test_coalesced_gesture_keeps_first_selection_and_last_result(ctl):
    suite, controller, pid, ids = populate(ctl)
    controller.selectClip(ids[0])
    before = controller.historyIndex
    token = controller.beginParameterGesture('volume:' + ids[0])
    assert controller.setClipVolume(ids[0], .5)
    assert controller.setClipVolume(ids[0], .25)
    controller.endParameterGesture(token)
    assert controller.historyIndex == before + 1
    controller.selectClip(ids[1])
    assert controller.undoLast()['ok']
    assert controller.selectedClipIds == [ids[0]]
    assert suite.get_project(pid)['clips'][0]['volume'] == 1
    assert controller.redoLast()['ok']
    assert controller.selectedClipIds == [ids[0]]
    assert suite.get_project(pid)['clips'][0]['volume'] == .25


@pytest.mark.parametrize('action', ['undo', 'redo'])
def test_failed_history_save_keeps_selection_and_stack_for_retry(ctl, monkeypatch, action):
    suite, controller, pid, ids = populate(ctl)
    assert controller.deleteSelected()
    if action == 'redo':
        assert controller.undoLast()['ok']
    selected = controller.selectedClipIds
    index = controller.historyIndex
    document = suite._project_path(pid).read_bytes()
    save = suite._save_project
    def fail(_project):
        raise OSError(errno.ENOSPC, 'private full disk')
    monkeypatch.setattr(suite, '_save_project', fail)
    operation = controller.undoLast if action == 'undo' else controller.redoLast
    assert operation() == {}
    assert controller.selectedClipIds == selected and controller.historyIndex == index
    assert suite._project_path(pid).read_bytes() == document
    monkeypatch.setattr(suite, '_save_project', save)
    assert operation()['ok']
    assert controller.selectedClipIds == (ids if action == 'undo' else [])


def test_nest_undo_redo_restores_children_and_container_selection(ctl):
    suite, controller, pid, ids = populate(ctl)
    before = controller.historyIndex
    assert controller.nestSelected()
    nested = controller.selectedClipIds
    assert len(nested) == 1 and nested != ids
    assert controller.historyIndex == before + 1
    assert controller.undoLast()['ok']
    assert controller.selectedClipIds == ids
    assert controller.redoLast()['ok']
    assert controller.selectedClipIds == nested
    assert suite.get_project(pid)['clips'][0]['clipId'] == nested[0]


def test_partial_failed_jump_keeps_last_committed_selection(ctl, monkeypatch):
    suite, controller, pid, ids = populate(ctl)
    assert controller.deleteSelected()
    save = suite._save_project
    calls = []
    def fail_second(project):
        calls.append(project['revision'])
        if len(calls) == 2:
            raise OSError(errno.ENOSPC, 'private partial jump failure')
        return save(project)
    monkeypatch.setattr(suite, '_save_project', fail_second)
    assert not controller.jumpHistory(0)
    assert len(calls) == 2 and controller.historyIndex == 2
    assert len(suite.get_project(pid)['clips']) == 2 and controller.selectedClipIds == ids


def test_reopening_project_uses_its_own_history_selection(ctl):
    from editor_suite import ProjectCreate
    suite, controller, pid, ids = populate(ctl)
    assert controller.deleteSelected()
    other = suite.create_project(ProjectCreate(name='Other history context'))['projectId']
    controller.setProjectId(other)
    assert not controller.selectedClipIds and not controller.canUndo()
    controller.setProjectId(pid)
    assert controller.undoLast()['ok'] and controller.selectedClipIds == ids
