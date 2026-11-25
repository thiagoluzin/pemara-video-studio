"""Actual private QML history buttons and keyboard routes restore selection."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as shared_stage, evaluate
from tests.test_media_library_qml import click
from tests.test_timeline_edicao import _inject_asset
from editor_suite import ProjectCreate

stage = shared_stage


def test_keyboard_and_history_buttons_restore_selection(stage):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Selection history QML'))['projectId']
    aid = _inject_asset(suite, pid, 'historyqml', 'video', 2.0)
    assert stage['projectController'].openProject(pid)
    controller = stage['timelineController']
    assert controller.addClipFromAsset('video', aid, 0)
    cid = suite.get_project(pid)['clips'][0]['clipId']
    controller.selectClip(cid)
    before = controller.historyIndex
    assert controller.deleteSelected()
    evaluate(stage, 'timelinePane.forceActiveFocus()')
    QTest.keyClick(stage['win'], Qt.Key_Z, Qt.ControlModifier)
    QTest.qWait(80)
    assert controller.selectedClipIds == [cid] and controller.historyIndex == before
    evaluate(stage, 'abaFerramentas=7')
    QTest.qWait(80)
    click(stage, 'historyRedo')
    assert not controller.selectedClipIds and not suite.get_project(pid)['clips']
    click(stage, 'historyUndo')
    assert controller.selectedClipIds == [cid] and len(suite.get_project(pid)['clips']) == 1
    assert not stage['warnings'], stage['warnings']
