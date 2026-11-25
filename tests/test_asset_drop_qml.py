"""Exercise the production QML drop functions offscreen, without OS drag input."""
import json
from PySide6.QtCore import QMetaObject
from tests.test_commands_desktop import stage as shared_stage, evaluate, _visual_item
from tests.test_media_relink_qml import wait
from tests.test_timeline_edicao import _inject_asset
from editor_suite import ProjectCreate

stage = shared_stage


def test_drop_indication_matches_collision_commit_and_invalid_lane(stage):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Drop geometry'))['projectId']
    aid = _inject_asset(suite, pid, 'drop', 'video', 2.0)
    assert stage['projectController'].openProject(pid)
    timeline = stage['timelineController']
    assert timeline.addClipFromAsset('video', aid, 1)
    wait(lambda: _visual_item(stage, 'timelineTrack_video') is not None)
    row = _visual_item(stage, 'timelineTrack_video')
    stage['engine'].rootContext().setContextProperty('qaTrack', row)
    drag = '{source:{assetId:' + json.dumps(aid) + '},x:qaTrack.pxPerSecond*1.02}'
    evaluate(stage, 'qaTrack.updateDrop(' + drag + ')')
    ghost = _visual_item(stage, 'assetDropPreview_video')
    assert ghost.isVisible() and ghost.x() == 3 * row.property('pxPerSecond')
    assert ghost.width() == 2 * row.property('pxPerSecond')
    assert evaluate(stage, 'qaTrack.dropAsset(' + drag + ')')
    assert len(suite.get_project(pid)['clips']) == 2
    assert suite.get_project(pid)['clips'][-1]['timelineStart'] == 3
    # The same production function refuses audio on a video lane before committing.
    audio = _inject_asset(suite, pid, 'sound', 'audio', 2.0)
    timeline.refresh()
    row = _visual_item(stage, 'timelineTrack_video')
    stage['engine'].rootContext().setContextProperty('qaTrack', row)
    drag = '{source:{assetId:' + json.dumps(audio) + '},x:0}'
    before = suite._project_path(pid).read_bytes()
    evaluate(stage, 'qaTrack.updateDrop(' + drag + ')')
    assert not _visual_item(stage, 'assetDropPreview_video').isVisible()
    assert _visual_item(stage, 'assetDropError_video').isVisible()
    assert not evaluate(stage, 'qaTrack.dropAsset(' + drag + ')')
    assert suite._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']


def test_library_duration_control_and_source_default(stage):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Still duration'))['projectId']
    aid = _inject_asset(suite, pid, 'image', 'image', 0.0)
    assert stage['projectController'].openProject(pid)
    spin = _visual_item(stage, 'defaultStillImageDuration')
    assert spin is not None and spin.isVisible()
    spin.setProperty('value', 25)
    assert QMetaObject.invokeMethod(spin, 'valueModified')
    assert stage['timelineController'].defaultImageDuration == 2.5
    evaluate(stage, 'sourceMonitor.openAsset(' + json.dumps(aid) + ')')
    assert evaluate(stage, 'sourceMonitor.imageDurationSeconds') == 2.5
    assert stage['timelineController'].addAssetToTrack(aid, 'video', .5)
    assert suite.get_project(pid)['clips'][0]['duration'] == 2.5
    assert not stage['warnings'], stage['warnings']
