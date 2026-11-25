from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as shared_stage, evaluate
from tests.test_timeline_edicao import _inject_asset
from editor_suite import ProjectCreate, TrackCreate

stage = shared_stage


def test_s_shortcut_splits_both_selected_tracks_in_one_entry(stage):
    suite=stage['suite'];controller=stage['timelineController']
    pid=suite.create_project(ProjectCreate(name='Selected cut QML'))['projectId']
    aid=_inject_asset(suite,pid,'cutqml','video',4)
    project=suite.add_track(pid,TrackCreate(expectedRevision=suite.get_project(pid)['revision'],kind='video',name='V2'))
    target=next(t['trackId'] for t in project['tracks'] if t['kind']=='video' and t['trackId']!='video')
    assert stage['projectController'].openProject(pid)
    assert controller.addClipFromAsset('video',aid,0) and controller.addClipFromAsset(target,aid,0)
    ids=[c['clipId'] for c in suite.get_project(pid)['clips']]
    controller.selectClip(ids[0]);controller.addToSelection(ids[1]);controller.setPlayhead(1)
    index=controller.historyIndex
    evaluate(stage,'timelinePane.forceActiveFocus()')
    QTest.keyClick(stage['win'],Qt.Key_S)
    QTest.qWait(80)
    assert len(suite.get_project(pid)['clips'])==4 and controller.historyIndex==index+1
    assert not controller.selectedClipIds
    assert not stage['warnings'],stage['warnings']
