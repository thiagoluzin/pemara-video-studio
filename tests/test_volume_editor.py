"""Volume editor: real command history and offscreen pointer gestures."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend')]
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_CONTROLS_STYLE', 'Fusion')

from PySide6.QtCore import QPoint, QUrl, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_core.keyframe_editor import add_keyframe, graph_data  # noqa: E402
from editor_core.keyframes import slice_keyframes, value_at  # noqa: E402
from editor_suite import ClipCreate, ProjectCreate, ProjectPatch, TrackPatch  # noqa: E402


@pytest.fixture()
def volume_editor(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    suite = create_suite(tmp_path / 'data')
    pid = suite.create_project(ProjectCreate(name='Volume editor'))['projectId']
    path = suite.projects_root / pid / 'project.json'
    project = json.loads(path.read_text(encoding='utf-8'))
    project.setdefault('assets', []).append({'assetId': 'tone0001', 'kind': 'audio',
        'name': 'tone.wav', 'duration': 4.0, 'hasAudio': True, 'relativePath': 'media/tone.wav'})
    path.write_text(json.dumps(project), encoding='utf-8')
    for start in (0.0, 5.0):
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
                       assetId='tone0001', track='voice', timelineStart=start, sourceEnd=4.0))
    ctl = TimelineController(suite)
    ctl.setProjectId(pid)
    clip = suite.get_project(pid)['clips'][0]['clipId']
    ctl.selectClip(clip)
    yield app, suite, ctl, pid, clip
    ctl.sourceFrames.shutdown()
    shutdown_suite(suite)


def points(ctl):
    return [(p['t'], p['v']) for p in ctl.keyframeGraph['pontos']]


def test_volume_curve_create_move_separate_gestures_remove_and_undo(volume_editor):
    _, suite, ctl, pid, _ = volume_editor
    ctl.setSnapEnabled(False)
    assert ctl.keyframeProp == 'volume' and ctl.keyframeGraph['animavel']
    assert ctl.addKeyframe(0.0, 0.25)
    assert ctl.addKeyframe(3.0, 0.75)
    assert ctl.beginKeyframeGesture(3.0)
    assert ctl.moveKeyframe(3.0, 2.0, 0.6)
    assert ctl.moveKeyframe(3.0, 2.5, 0.5)
    ctl.endKeyframeGesture()
    assert points(ctl) == [(0.0, 0.25), (2.5, 0.5)]
    assert ctl.undoLast()['ok']
    assert points(ctl) == [(0.0, 0.25), (3.0, 0.75)]
    assert ctl.redoLast()['ok']
    assert ctl.beginKeyframeGesture(2.5)
    assert ctl.moveKeyframe(2.5, 2.0, 1.0)
    ctl.endKeyframeGesture()
    assert ctl.undoLast()['ok']
    assert points(ctl) == [(0.0, 0.25), (2.5, 0.5)]
    assert ctl.removeKeyframe(2.5)
    assert points(ctl) == [(0.0, 0.25)]
    assert ctl.undoLast()['ok']
    assert len(points(ctl)) == 2
    assert suite.get_project(pid)['clips'][0]['keyframes']['volume']


def test_volume_snap_respects_playhead_and_can_be_disabled(volume_editor):
    _, _, ctl, _, _ = volume_editor
    ctl.setPlayhead(1.0)
    ctl.keyframeFromGraph(0, 0, 400, 150)
    assert ctl.addKeyframe(0.96, 0.5)
    assert points(ctl)[0][0] == 1.0
    ctl.setSnapEnabled(False)
    assert ctl.addKeyframe(2.96, 0.75)
    unsnapped = points(ctl)[1][0]
    assert abs(unsnapped - 2.96) <= 1 / ctl.fps
    assert unsnapped * ctl.fps == pytest.approx(round(unsnapped * ctl.fps), abs=1e-4)


def test_volume_and_transform_preserve_each_other_and_split_clock():
    data = {'opacity': [{'t': 0.0, 'v': 0.2}],
            'volume': [{'t': 0.0, 'v': 0.25}, {'t': 4.0, 'v': 0.75}]}
    changed = add_keyframe(data, 'x', 1.0, 0.1)
    assert changed['volume'][1]['v'] == 0.75
    assert graph_data({'outputDuration': 4, 'keyframes': changed}, 'volume')['prop'] == 'volume'
    tail = slice_keyframes(changed, 2.0, 4.0)
    assert value_at(tail['volume'], 0.0) == pytest.approx(0.5)
    assert value_at(tail['volume'], 2.0) == pytest.approx(0.75)
    assert 'opacity' in tail and 'x' in tail


def test_adjacent_volume_frames_remain_distinct_at_60fps(volume_editor):
    _, suite, ctl, pid, _ = volume_editor
    suite.patch_project(pid, ProjectPatch(expectedRevision=suite.get_project(pid)['revision'], fps=60))
    ctl.refresh()
    ctl.setSnapEnabled(False)
    assert ctl.addKeyframe(0, .25)
    assert ctl.addKeyframe(1/60, .75)
    assert len(points(ctl)) == 2
    assert ctl.removeKeyframe(1/60)
    assert points(ctl) == [(0.0, .25)]


def test_capture_writes_volume_and_refuses_changed_clip_context(volume_editor):
    _, suite, ctl, pid, clip = volume_editor
    ctl.setAutomationMode('write')
    assert ctl.startAutomation()
    assert ctl.automationSample(0.25)
    ctl.setPlayhead(2)
    assert ctl.automationSample(0.75)
    assert ctl.stopAutomation()
    assert points(ctl) == [(0.0, 0.25), (2.0, 0.75)]
    assert ctl.undoLast()['ok'] and points(ctl) == []
    assert ctl.startAutomation() and ctl.automationSample(0.5)
    other = next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['clipId'] != clip)
    ctl.selectClip(other)
    assert not ctl.stopAutomation()
    assert not any(c.get('keyframes') for c in suite.get_project(pid)['clips'])


def test_locked_track_and_stale_gesture_refuse_without_history(volume_editor):
    _, suite, ctl, pid, clip = volume_editor
    ctl.setSnapEnabled(False)
    assert ctl.addKeyframe(1, 0.5)
    assert ctl.beginKeyframeGesture(1)
    other = next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['clipId'] != clip)
    ctl.selectClip(other)
    revision = suite.get_project(pid)['revision']
    assert not ctl.moveKeyframe(1, 2, 1)
    assert suite.get_project(pid)['revision'] == revision
    ctl.selectClip(clip)
    suite.patch_track(pid, 'voice', TrackPatch(expectedRevision=revision, locked=True))
    ctl.refresh()
    revision = suite.get_project(pid)['revision']
    assert not ctl.keyframeGraph['animavel']
    assert not ctl.addKeyframe(2, 1) and not ctl.startAutomation()
    assert suite.get_project(pid)['revision'] == revision


def find_visual(root, name):
    if root.objectName() == name:
        return root
    for child in root.childItems():
        result = find_visual(child, name)
        if result is not None:
            return result
    return None


def test_offscreen_graph_pointer_owns_drag_through_model_updates(volume_editor):
    app, _, ctl, _, _ = volume_editor
    ctl.setSnapEnabled(False)
    view = QQuickView()
    view.setSource(QUrl.fromLocalFile(str(ROOT / 'desktop/qml/KeyframeGraphEditor.qml')))
    assert view.status() == QQuickView.Ready, [error.toString() for error in view.errors()]
    root = view.rootObject()
    root.setProperty('timeline', ctl)
    root.setWidth(540)
    root.setHeight(780)
    view.resize(540, 780)
    view.show()
    QTest.qWait(30)
    area = find_visual(root, 'curvaMouse')
    assert area is not None and area.isEnabled()
    start = area.mapToScene(QPoint(round(area.width() * 0.25), round(area.height() * 0.875))).toPoint()
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, start)
    app.processEvents()
    assert len(points(ctl)) == 1
    point = ctl.keyframeGraph['pontos'][0]
    center = area.mapToScene(QPoint(round(point['x'] * (area.width() - 10) + 5), round((1-point['y']) * (area.height()-10) + 5))).toPoint()
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, center)
    QTest.mouseMove(view, center + QPoint(40, -15), delay=20)
    QTest.mouseMove(view, center + QPoint(90, -30), delay=20)
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, center + QPoint(90, -30))
    app.processEvents()
    assert points(ctl)[0][0] > 1.2
    assert ctl.undoLast()['ok']
    assert points(ctl)[0][0] == pytest.approx(1.0, abs=0.05)
    view.close()
