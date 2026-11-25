"""Toolbar tools must also use the shared keyboard/menu/palette catalog."""
import pytest
from PySide6.QtCore import QObject, QMetaObject, Qt, QUrl
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as stage, project, evaluate, key, SUPPORTED

TOOLS = {'timeline.toggle_ripple_trim', 'timeline.close_gap', 'timeline.nest',
         'timeline.flatten', 'timeline.add_text', 'timeline.toggle_snap',
         'timeline.export_marker_csv', 'timeline.zoom_in', 'timeline.zoom_out'}


def test_toolbar_tools_are_in_the_common_command_catalog(stage):
    assert TOOLS <= SUPPORTED
    for action in TOOLS:
        assert stage['win'].findChild(QObject, 'commandMenuItem_' + action) is not None


@pytest.mark.parametrize('route', ['keyboard', 'menu', 'palette'])
def test_tools_share_real_operations_and_history(stage, route):
    timeline = project(stage)
    commands = stage['projectController'].commands
    previous = None
    def invoke(action):
        nonlocal previous
        item = stage['win'].findChild(QObject, 'commandMenuItem_' + action)
        assert item.property('enabled'), item.property('reason')
        if route == 'keyboard':
            if previous:
                assert commands.saveShortcut(previous, '')
            assert commands.saveShortcut(action, 'Ctrl+Alt+F6')
            previous = action
            QTest.qWait(30)
            evaluate(stage, 'contentItem.forceActiveFocus()')
            key(stage, Qt.Key_F6, Qt.ControlModifier | Qt.AltModifier)
        elif route == 'palette':
            label = next(r['label'] for r in commands.actions if r['action'] == action)
            evaluate(stage, 'executeCommand("view.command_palette")')
            stage['win'].findChild(QObject, 'commandSearch').setProperty('text', label)
            QTest.qWait(30)
            key(stage, Qt.Key_Return)
        else:
            assert QMetaObject.invokeMethod(item, 'triggered')
            QTest.qWait(30)
    original_history = timeline.historyIndex
    snap = timeline.snapEnabled
    invoke('timeline.toggle_snap')
    assert timeline.snapEnabled != snap
    item = stage['win'].findChild(QObject, 'commandMenuItem_timeline.toggle_snap')
    assert item.property('checkable') and item.property('checked') == timeline.snapEnabled
    ripple = timeline.rippleTrimEnabled
    invoke('timeline.toggle_ripple_trim')
    assert timeline.rippleTrimEnabled != ripple
    item = stage['win'].findChild(QObject, 'commandMenuItem_timeline.toggle_ripple_trim')
    assert item.property('checked') == timeline.rippleTrimEnabled
    pane = stage['win'].findChild(QObject, 'timeline')
    zoom = pane.property('pxPerSecond')
    invoke('timeline.zoom_in')
    assert pane.property('pxPerSecond') > zoom
    invoke('timeline.zoom_out')
    assert pane.property('pxPerSecond') == pytest.approx(zoom)
    assert timeline.historyIndex == original_history
    evaluate(stage, 'irParaTempo(8)')
    invoke('timeline.add_text')
    clips = stage['suite'].get_project(timeline.projectId)['clips']
    assert len(clips) == 2 and max(c['timelineStart'] for c in clips) == 8
    timeline.selectClip(clips[0]['clipId'])
    timeline.toggleClipSelection(clips[1]['clipId'])
    invoke('timeline.nest')
    nested = stage['suite'].get_project(timeline.projectId)['clips']
    assert len(nested) == 1 and nested[0]['sequenceId']
    invoke('timeline.flatten')
    assert len(stage['suite'].get_project(timeline.projectId)['clips']) == 2
    assert timeline.historyIndex == original_history + 3
    assert timeline.undoLast()['ok']
    assert len(stage['suite'].get_project(timeline.projectId)['clips']) == 1
    assert stage['suite'].get_project(timeline.projectId)['clips'][0]['sequenceId']
    assert not stage['warnings'], stage['warnings']


def test_close_gap_command_uses_existing_ripple_history(stage):
    from editor_suite import ProjectCreate
    pid = stage['suite'].create_project(ProjectCreate(name='Vazio'))['projectId']
    assert stage['projectController'].openProject(pid)
    timeline = stage['timelineController']
    assert timeline.addTextClip('A', 0, 1) and timeline.addTextClip('B', 2, 1)
    before = stage['suite'].get_project(pid)['clips']
    timeline.setPlayhead(1.5)
    assert evaluate(stage, 'executeCommand("timeline.close_gap")')
    assert sorted(c['timelineStart'] for c in stage['suite'].get_project(pid)['clips']) == [0, 1]
    assert timeline.undoLast()['ok']
    assert stage['suite'].get_project(pid)['clips'] == before
    assert not stage['warnings'], stage['warnings']


def test_csv_command_has_modal_guard_and_exports_without_editing(stage, tmp_path):
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    timeline = project(stage)
    assert timeline.addMarkerAt(2)
    before = stage['suite']._project_path(timeline.projectId).read_bytes()
    dialog = stage['win'].findChild(QObject, 'markersSaveCsvDialog')
    expression = QQmlExpression(QQmlEngine.contextForObject(dialog), dialog, 'options = FileDialog.DontUseNativeDialog')
    expression.evaluate()
    assert not expression.hasError()
    assert evaluate(stage, 'executeCommand("timeline.export_marker_csv")')
    QTest.qWait(80)
    assert dialog.property('visible') and evaluate(stage, 'dialogoAberto')
    key(stage, Qt.Key_Delete)
    assert stage['suite']._project_path(timeline.projectId).read_bytes() == before
    target = tmp_path / 'marcadores.csv'
    dialog.setProperty('selectedFile', QUrl.fromLocalFile(str(target)))
    QMetaObject.invokeMethod(dialog, 'accepted', Qt.DirectConnection)
    QMetaObject.invokeMethod(dialog, 'close', Qt.DirectConnection)
    QTest.qWait(30)
    assert target.is_file() and '2' in target.read_text(encoding='utf-8-sig')
    assert stage['suite']._project_path(timeline.projectId).read_bytes() == before
    assert not evaluate(stage, 'dialogoAberto')
    assert not stage['warnings'], stage['warnings']



def test_added_menu_tools_remain_accessible_at_minimum_window(stage):
    from tests.test_media_library_qml import click
    timeline = project(stage)
    stage['win'].setWidth(1000)
    stage['win'].setHeight(720)
    QTest.qWait(100)
    snap = timeline.snapEnabled
    click(stage, 'btnMenu')
    click(stage, 'commandMenuCategoryItem_Timeline')
    click(stage, 'commandMenuItem_timeline.toggle_snap')
    assert timeline.snapEnabled != snap
    assert evaluate(stage, 'executeCommand("timeline.toggle_snap")')
    item = stage['win'].findChild(QObject, 'commandMenuItem_timeline.toggle_snap')
    assert item.property('checked') == snap
    pane = stage['win'].findChild(QObject, 'timeline')
    zoom = pane.property('pxPerSecond')
    click(stage, 'btnMenu')
    click(stage, 'commandMenuCategoryItem_Timeline')
    click(stage, 'commandMenuItem_timeline.zoom_out')
    assert pane.property('pxPerSecond') < zoom
    assert not stage['warnings'], stage['warnings']



def test_palette_empty_disabled_and_enabled_actions_follow_context(stage):
    key(stage, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
    assert evaluate(stage, 'commandPalette.visible')
    search = stage['win'].findChild(QObject, 'commandSearch')
    search.setProperty('text', 'no-such-command-7654321')
    QTest.qWait(30)
    assert evaluate(stage, 'commandPalette.matches.length') == 0
    key(stage, Qt.Key_Return)
    assert evaluate(stage, 'commandPalette.visible')
    search.setProperty('text', 'Aninhar clipes selecionados')
    QTest.qWait(30)
    assert evaluate(stage, 'commandPalette.matches.length') == 1
    key(stage, Qt.Key_Return)
    assert evaluate(stage, 'commandPalette.visible')
    assert not stage['projectController'].currentProjectId
    evaluate(stage, 'commandPalette.close()')
    timeline = project(stage)
    before = stage['suite'].get_project(timeline.projectId)['clips']
    key(stage, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
    search.setProperty('text', 'aninhar clipes selecionados')
    QTest.qWait(30)
    key(stage, Qt.Key_Return)
    clips = stage['suite'].get_project(timeline.projectId)['clips']
    assert len(clips) == 1 and clips[0]['sequenceId']
    assert not evaluate(stage, 'commandPalette.visible')
    assert timeline.undoLast()['ok']
    assert stage['suite'].get_project(timeline.projectId)['clips'] == before
    assert not stage['warnings'], stage['warnings']


def test_custom_tool_shortcut_does_not_edit_while_typing(stage):
    timeline = project(stage)
    assert stage['projectController'].commands.saveShortcut('timeline.add_text', 'Ctrl+Alt+F6')
    QTest.qWait(30)
    evaluate(stage, 'modoProjeto="renomear"; campoNome.text="Texto"; campoNome.forceActiveFocus()')
    before = stage['suite'].get_project(timeline.projectId)['clips']
    history = timeline.historyIndex
    key(stage, Qt.Key_F6, Qt.ControlModifier | Qt.AltModifier)
    assert timeline.historyIndex == history
    assert stage['suite'].get_project(timeline.projectId)['clips'] == before
    assert not stage['warnings'], stage['warnings']
