"""Synthetic offscreen mouse routing, immutable edit state and shared commands."""
import copy
import pytest
from PySide6.QtCore import QObject,QPoint,Qt,QMetaObject
from PySide6.QtTest import QTest
from editor_suite import ProjectCreate
from tests.test_commands_desktop import stage as stage,project,evaluate,key


def setup(stage):
    ctl=project(stage);pid=stage['projectController'].currentProjectId
    assert ctl.addTextClip('Fim distante',150,5)
    clips=[c for t in ctl.tracks for c in t['clips']];ctl.selectClip(clips[0]['clipId']);ctl.setPlayhead(2)
    pane=stage['win'].findChild(QObject,'timeline');pane.setProperty('pxPerSecond',120)
    surface=stage['win'].findChild(QObject,'timelinePanSurface');scroll=stage['win'].findChild(QObject,'timelineScroll');flick=scroll.property('contentItem')
    QTest.qWait(40);assert surface.width()>150 and surface.height()>45
    return ctl,pid,pane,surface,flick


def point(surface,x,y):return surface.mapToScene(QPoint(round(x),round(y))).toPoint()


def drag(stage,surface,button,dx=-70,dy=-25,x=None,y=None):
    x=surface.width()*.65 if x is None else x;y=surface.height()*.55 if y is None else y
    start=point(surface,x,y);end=start+QPoint(dx,dy)
    assert 0<end.x()<stage['win'].width() and 0<end.y()<stage['win'].height()
    QTest.mousePress(stage['win'],button,Qt.NoModifier,start);QTest.mouseMove(stage['win'],end,20);QTest.mouseRelease(stage['win'],button,Qt.NoModifier,end);QTest.qWait(20)


def snapshot(stage,ctl,pid):
    return dict(bytes=stage['suite']._project_path(pid).read_bytes(),history=ctl.historyIndex,selection=list(ctl.selectedClipIds),primary=ctl.selectedClipId,playhead=ctl.playhead,clips=copy.deepcopy(stage['suite'].get_project(pid)['clips']))


def test_middle_button_pans_xy_over_clips_without_edits(stage):
    ctl,pid,pane,surface,flick=setup(stage);before=snapshot(stage,ctl,pid)
    assert not ctl.handTool;drag(stage,surface,Qt.MiddleButton)
    assert flick.property('contentX')==pytest.approx(70,abs=1)
    assert flick.property('contentY')==pytest.approx(25,abs=1)
    assert not pane.property('panning') and not ctl.handTool
    assert snapshot(stage,ctl,pid)==before
    assert not stage['warnings'],stage['warnings']


def test_hand_toolbar_left_pan_over_ruler_and_escape_preserves_selection(stage):
    ctl,pid,pane,surface,flick=setup(stage);before=snapshot(stage,ctl,pid)
    button=stage['win'].findChild(QObject,'timelineHandButton');assert QMetaObject.invokeMethod(button,'clicked',Qt.DirectConnection)
    assert ctl.handTool and button.property('checked')
    drag(stage,surface,Qt.LeftButton,dx=-65,dy=0,x=surface.width()*.6,y=10)
    assert flick.property('contentX')==pytest.approx(65,abs=1)
    key(stage,Qt.Key_Escape);assert not ctl.handTool and not button.property('checked')
    assert snapshot(stage,ctl,pid)==before


def test_pan_limits_and_escape_during_grab_do_not_leak_to_selection(stage):
    ctl,pid,pane,surface,flick=setup(stage);before=snapshot(stage,ctl,pid)
    endx=flick.property('contentWidth')-flick.width();endy=flick.property('contentHeight')-flick.height()
    flick.setProperty('contentX',endx-5);flick.setProperty('contentY',endy-5)
    drag(stage,surface,Qt.MiddleButton);assert flick.property('contentX')==pytest.approx(endx,abs=1) and flick.property('contentY')==pytest.approx(endy,abs=1)
    flick.setProperty('contentX',5);flick.setProperty('contentY',5);drag(stage,surface,Qt.MiddleButton,dx=45,dy=25)
    assert flick.property('contentX')==0 and flick.property('contentY')==0
    ctl.setHandTool(True);start=point(surface,surface.width()*.6,15)
    QTest.mousePress(stage['win'],Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(stage['win'],start-QPoint(30,0),20);assert pane.property('panning')
    key(stage,Qt.Key_Escape);assert not pane.property('panning') and not ctl.handTool
    frozen=flick.property('contentX');QTest.mouseMove(stage['win'],start-QPoint(60,0),20);QTest.mouseRelease(stage['win'],Qt.LeftButton,Qt.NoModifier,start-QPoint(60,0))
    assert flick.property('contentX')==frozen and snapshot(stage,ctl,pid)==before


def test_hand_command_palette_menu_shortcut_text_focus_and_conflict(stage):
    ctl,pid,pane,surface,flick=setup(stage)
    assert evaluate(stage,'commandReason("timeline.hand")')=='' and evaluate(stage,'commandCheckable("timeline.hand")')
    item=stage['win'].findChild(QObject,'commandMenuItem_timeline.hand');assert item
    assert QMetaObject.invokeMethod(item,'triggered',Qt.DirectConnection);assert ctl.handTool
    evaluate(stage,'contentItem.forceActiveFocus()');key(stage,Qt.Key_H);assert not ctl.handTool
    key(stage,Qt.Key_P,Qt.ControlModifier|Qt.ShiftModifier)
    assert evaluate(stage,'commandPalette.visible')
    stage['win'].findChild(QObject,'commandSearch').setProperty('text','ferramenta mao');QTest.qWait(30)
    key(stage,Qt.Key_Return);assert ctl.handTool and not evaluate(stage,'commandPalette.visible')
    assert evaluate(stage,'commandChecked("timeline.hand")')
    ctl.setHandTool(False)
    editor=stage['win'].findChild(QObject,'clipTextEditor');assert editor
    editor.forceActiveFocus();QTest.qWait(20);key(stage,Qt.Key_H);assert not ctl.handTool
    commands=stage['win'].property('commands')
    assert not commands.saveShortcut('timeline.hand','Ctrl+K')
    assert commands.saveShortcut('timeline.hand','Ctrl+Alt+H')
    assert next(row for row in commands.actions if row['action']=='timeline.hand')['shortcut']=='Ctrl+Alt+H'
    evaluate(stage,'contentItem.forceActiveFocus()');key(stage,Qt.Key_H,Qt.ControlModifier|Qt.AltModifier);assert ctl.handTool


def test_navigation_mode_cancels_pending_clip_drag_and_resets_on_project_change(stage):
    ctl,pid,pane,surface,flick=setup(stage);before=snapshot(stage,ctl,pid)
    assert ctl.dragBegin(ctl.selectedClipId);ctl.dragTo(5);assert ctl._drag
    ctl.setHandTool(True);assert not ctl._drag and snapshot(stage,ctl,pid)==before
    other=stage['suite'].create_project(ProjectCreate(name='Outro projeto'))['projectId'];ctl.setProjectId(other)
    assert not ctl.handTool and not pane.property('panning')
    assert flick.property('contentX')==0 and flick.property('contentY')==0
