"""Focused parameter controls own their navigation keys, without transport edits."""
import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as stage, project, key, evaluate


@pytest.mark.parametrize('arrow,expected', [(Qt.Key_Right,1.05),(Qt.Key_Home,1),(Qt.Key_End,1)])
def test_volume_slider_owns_navigation_keys(stage, arrow, expected):
    timeline=project(stage)
    timeline.setPlayhead(2)
    player=stage['playerController']
    player.seekSequence(2)
    volume=stage['win'].findChild(QObject,'timelineSelectionVolume')
    volume.forceActiveFocus()
    QTest.qWait(30)
    assert volume.hasActiveFocus()
    history=timeline.historyIndex
    key(stage,arrow)
    assert timeline.playhead==2
    assert player.sequenceTime==2
    assert not player.sequencePlaying
    assert volume.property('value')==pytest.approx(expected)
    assert timeline.historyIndex==history+(1 if arrow==Qt.Key_Right else 0)
    assert not stage['warnings'],stage['warnings']


@pytest.mark.parametrize("activation", [Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter])
def test_focused_menu_button_owns_space_instead_of_playback(stage, activation):
    project(stage)
    button=stage['win'].findChild(QObject,'btnMenu')
    button.forceActiveFocus()
    key(stage,activation)
    assert stage['win'].findChild(QObject,'commandMenu').property('visible')
    assert not stage['playerController'].sequencePlaying
    key(stage,Qt.Key_Escape)
    assert not stage['warnings'],stage['warnings']



def test_shift_arrows_adjust_volume_and_global_undo_still_works(stage):
    timeline=project(stage)
    evaluate(stage,'irParaTempo(2)')
    volume=stage['win'].findChild(QObject,'timelineSelectionVolume')
    volume.forceActiveFocus()
    key(stage,Qt.Key_Right,Qt.ShiftModifier)
    assert timeline.playhead==2 and volume.property('value')==pytest.approx(1.05)
    key(stage,Qt.Key_Z,Qt.ControlModifier)
    assert volume.property('value')==pytest.approx(1)
    assert timeline.playhead==2
    assert not stage['warnings'],stage['warnings']


def test_frame_shortcut_returns_when_focus_leaves_slider(stage):
    timeline=project(stage)
    timeline.setPlayhead(2)
    stage['playerController'].seekSequence(2)
    volume=stage['win'].findChild(QObject,'timelineSelectionVolume')
    volume.forceActiveFocus()
    key(stage,Qt.Key_Right)
    assert timeline.playhead==2
    evaluate(stage,'contentItem.forceActiveFocus()')
    QTest.qWait(30)
    key(stage,Qt.Key_Right)
    assert timeline.playhead==pytest.approx(2+1/30,abs=1e-6)
    assert not stage['warnings'],stage['warnings']



def test_detached_timeline_slider_keeps_navigation_and_history(stage):
    from tests.test_workspace_docking import wait
    timeline=project(stage)
    evaluate(stage,'irParaTempo(2)')
    volume=stage['win'].findChild(QObject,'timelineSelectionVolume')
    original_window=volume.window()
    workspace=stage['projectController'].workspace
    assert workspace.setDetached('timeline',True)
    wait(lambda:volume.window()!=original_window)
    floating=volume.window()
    floating.requestActivate()
    volume.forceActiveFocus()
    QTest.qWait(50)
    QTest.keyClick(floating,Qt.Key_Right)
    QTest.qWait(30)
    assert timeline.playhead==2 and volume.property('value')==pytest.approx(1.05)
    QTest.keyClick(floating,Qt.Key_Z,Qt.ControlModifier)
    QTest.qWait(40)
    assert volume.property('value')==pytest.approx(1)
    floating.close()
    wait(lambda:volume.window()==original_window)
    assert not stage['warnings'],stage['warnings']
