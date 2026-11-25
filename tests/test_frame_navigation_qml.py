"""Frame navigation pauses transport and preserves edits in the actual QML window."""
import pytest
from PySide6.QtCore import Qt, QObject
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as stage, project, evaluate, key


@pytest.mark.parametrize('direction', ['playback.jkl_reverse', 'playback.jkl_forward'])
@pytest.mark.parametrize('action', ['playback.next_frame', 'playback.previous_frame', 'playback.next_ten', 'playback.previous_ten'])
def test_frame_command_stops_running_transport(stage, action, direction):
    timeline = project(stage)
    player = stage['playerController']
    evaluate(stage, 'irParaTempo(2)')
    assert evaluate(stage, 'executeCommand("'+direction+'")')
    assert player.sequencePlaying
    before = stage['suite'].get_project(timeline.projectId)['clips']
    history = timeline.historyIndex
    evaluate(stage, 'executeCommand("'+action+'")')
    assert not player.sequencePlaying
    assert player.transportLabel == ''
    assert timeline.playhead == pytest.approx(player.sequenceTime, abs=1e-6)
    point = timeline.playhead
    QTest.qWait(80)
    assert timeline.playhead == point
    assert stage['suite'].get_project(timeline.projectId)['clips'] == before
    assert timeline.historyIndex == history
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('fps', [24, 25, 29.97, 30, 59.94, 60])
@pytest.mark.parametrize('count', [-10, -1, 0, 1, 10])
def test_steps_are_relative_to_the_visible_frame_after_free_seek(fps, count):
    from editor_core.playhead import Playhead
    position = (40 + .8) / fps
    head = Playhead(position, fps=fps, duration=10)
    head.step(count)
    expected = (40 + count) / fps if count else position
    assert head.time == pytest.approx(expected, abs=1e-8)


@pytest.mark.parametrize('fps', [29.97, 60])
@pytest.mark.parametrize('route', ['keyboard', 'palette'])
def test_frame_step_uses_visible_frame_via_keyboard_and_palette(stage, fps, route):
    from editor_suite import ProjectCreate
    pid = stage['suite'].create_project(ProjectCreate(name='Passos', width=320, height=240, fps=fps))['projectId']
    assert stage['projectController'].openProject(pid)
    timeline = stage['timelineController']
    assert timeline.addTextClip('Quadros', 0, 2)
    evaluate(stage, 'contentItem.forceActiveFocus(); irParaTempo('+str(40.8/fps)+')')
    history = timeline.historyIndex
    if route == 'keyboard':
        key(stage, Qt.Key_Right)
    else:
        evaluate(stage, 'executeCommand("view.command_palette")')
        stage['win'].findChild(QObject, 'commandSearch').setProperty('text', 'Proximo quadro')
        QTest.qWait(30)
        key(stage, Qt.Key_Return)
    assert timeline.playhead == pytest.approx(41/fps, abs=1e-6)
    assert stage['playerController'].sequenceTime == pytest.approx(41/fps, abs=1e-6)
    assert not stage['playerController'].sequencePlaying
    assert timeline.historyIndex == history
    assert not stage['warnings'], stage['warnings']


def test_arrow_keys_inside_text_leave_playhead_and_history_unchanged(stage):
    timeline = project(stage)
    evaluate(stage, 'irParaTempo(2); modoProjeto="renomear"; campoNome.text="Teste"; campoNome.forceActiveFocus()')
    point, history = timeline.playhead, timeline.historyIndex
    for arrow in (Qt.Key_Right, Qt.Key_Left):
        key(stage, arrow)
        key(stage, arrow, Qt.ShiftModifier)
    assert timeline.playhead == point and timeline.historyIndex == history
    assert not stage['playerController'].sequencePlaying
    assert not stage['warnings'], stage['warnings']
