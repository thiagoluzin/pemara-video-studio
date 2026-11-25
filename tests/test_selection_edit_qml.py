from PySide6.QtCore import Qt, QPoint, QObject
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as shared_stage, evaluate, _visual_item, _reveal_timeline_item
from tests.test_timeline_edicao import _inject_asset
from editor_suite import ProjectCreate

stage = shared_stage


def test_group_shortcuts_and_live_multiple_clip_positions(stage):
    suite = stage['suite']; controller = stage['timelineController']
    pid = suite.create_project(ProjectCreate(name='Selection QML'))['projectId']
    aid = _inject_asset(suite, pid, 'selectqml', 'video', 1)
    assert stage['projectController'].openProject(pid)
    assert controller.addClipFromAsset('video', aid, 0)
    assert controller.addClipFromAsset('video', aid, 2)
    ids = [c['clipId'] for c in suite.get_project(pid)['clips']]
    controller.selectClip(ids[0]); controller.addToSelection(ids[1]); controller.setSnapEnabled(False)
    evaluate(stage, 'timelinePane.forceActiveFocus()')
    QTest.keyClick(stage['win'], Qt.Key_G, Qt.ControlModifier); QTest.qWait(60)
    assert all(c.get('groupId') for c in suite.get_project(pid)['clips'])
    controller.selectClip(ids[0]); assert len(controller.selectedClipIds) == 2
    assert controller.dragBegin(ids[0]); controller.dragTo(1)
    QTest.qWait(50)
    first = _visual_item(stage, 'clip_' + ids[0]); second = _visual_item(stage, 'clip_' + ids[1])
    pps = first.property('pxPerSecond')
    assert abs(first.x()-pps) < .01 and abs(second.x()-3*pps) < .01
    assert controller.dragCommit()
    QTest.keyClick(stage['win'], Qt.Key_G, Qt.ControlModifier | Qt.ShiftModifier); QTest.qWait(60)
    assert all(not c.get('groupId') for c in suite.get_project(pid)['clips'])
    # Clicking another selected member promotes the primary without discarding peers.
    item = _visual_item(stage, 'clip_' + ids[0]); _reveal_timeline_item(stage, item)
    point = item.mapToScene(QPoint(int(item.width()/2), int(item.height()/2)))
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier, QPoint(int(point.x()), int(point.y())))
    assert set(controller.selectedClipIds) == set(ids) and controller.selectedClipId == ids[0]
    before = suite._project_path(pid).read_bytes()
    evaluate(stage, 'timelinePane.adjustZoom(1.25)'); QTest.qWait(60)
    first = _visual_item(stage, 'clip_' + ids[0])
    assert first.width() == 75
    scroll = stage['win'].findChild(QObject, 'timelineScroll')
    flick = scroll.property('contentItem')
    assert flick.setProperty('contentX', 100)
    QTest.qWait(30)
    assert abs(flick.property('contentX')-100) < .01
    flick.setProperty('contentX', 0)
    # The ruler and the empty margin above the visible clip are not selectable media.
    evaluate(stage, 'timelinePane.beginMarquee(0,0,1);timelinePane.updateMarquee(0,400,3);timelinePane.endMarquee()')
    assert not controller.selectedClipIds
    evaluate(stage, 'timelinePane.beginMarquee(0,0,5);timelinePane.updateMarquee(0,400,50);timelinePane.endMarquee()')
    assert set(controller.selectedClipIds) == set(ids)
    assert suite._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']
