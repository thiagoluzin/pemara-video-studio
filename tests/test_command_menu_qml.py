"""A single catalog drives grouped menus and the existing dispatch paths."""
from PySide6.QtCore import QObject, QMetaObject, Qt
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as stage, project, evaluate, key


def test_menu_contains_exactly_the_registered_commands_and_context_states(stage):
    host = stage['win']
    commands = stage['projectController'].commands
    for row in commands.actions:
        item = host.findChild(QObject, 'commandMenuItem_' + row['action'])
        assert item is not None, row['action']
        assert item.property('enabled') == (evaluate(stage, 'commandReason("'+row['action']+'")') == '')
    project(stage)
    QTest.qWait(30)
    assert not host.findChild(QObject, 'commandMenuItem_timeline.join').property('enabled')
    assert host.findChild(QObject, 'commandMenuItem_timeline.split_selected').property('enabled')
    assert not stage['warnings'], stage['warnings']


def test_menu_split_undo_and_modal_keyboard_guard(stage):
    timeline = project(stage)
    timeline.setPlayhead(3)
    before = stage['suite'].get_project(timeline.projectId)['clips']
    button = stage['win'].findChild(QObject, 'btnMenu')
    QMetaObject.invokeMethod(button, 'clicked')
    QTest.qWait(30)
    assert evaluate(stage, 'dialogoAberto')
    key(stage, Qt.Key_Delete)
    assert stage['suite'].get_project(timeline.projectId)['clips'] == before
    item = stage['win'].findChild(QObject, 'commandMenuItem_timeline.split_selected')
    QMetaObject.invokeMethod(item, 'triggered')
    QTest.qWait(30)
    assert len(stage['suite'].get_project(timeline.projectId)['clips']) == 2
    undo = stage['win'].findChild(QObject, 'commandMenuItem_edit.undo')
    QMetaObject.invokeMethod(undo, 'triggered')
    QTest.qWait(30)
    assert stage['suite'].get_project(timeline.projectId)['clips'] == before
    assert not stage['warnings'], stage['warnings']



def test_actual_menu_click_split_and_escape_restore_focus(stage):
    from tests.test_media_library_qml import click
    timeline = project(stage)
    timeline.setPlayhead(3)
    original = stage['suite'].get_project(timeline.projectId)['clips']
    click(stage, 'btnMenu')
    click(stage, 'commandMenuCategoryItem_Timeline')
    click(stage, 'commandMenuItem_timeline.split_selected')
    assert len(stage['suite'].get_project(timeline.projectId)['clips']) == 2
    assert not stage['win'].findChild(QObject, 'commandMenu').property('visible')
    assert not evaluate(stage, 'dialogoAberto')
    click(stage, 'btnMenu')
    key(stage, Qt.Key_Escape)
    QTest.qWait(100)
    assert stage['win'].activeFocusItem() == stage['win'].findChild(QObject, 'btnMenu')
    point = timeline.playhead
    key(stage, Qt.Key_Right)
    assert timeline.playhead > point
    assert timeline.undoLast()['ok']
    assert stage['suite'].get_project(timeline.projectId)['clips'] == original
    assert not stage['warnings'], stage['warnings']


def test_menu_shortcut_labels_follow_customization_and_source_context(stage):
    project(stage)
    command = stage['projectController'].commands
    assert command.saveShortcut('playback.next_frame', 'Ctrl+Alt+Right')
    QTest.qWait(30)
    item = stage['win'].findChild(QObject, 'commandMenuItem_playback.next_frame')
    assert 'Ctrl+Alt+Right' in item.property('text')
    evaluate(stage, 'abaMonitor = 1')
    QTest.qWait(30)
    assert not item.property('enabled')
    assert 'fonte' in item.property('reason').lower()
    assert not stage['warnings'], stage['warnings']
