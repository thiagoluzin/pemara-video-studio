"""Real Source decoder, pointer marks and contextual shortcuts in the QML window."""
from __future__ import annotations

from pathlib import Path
import json

import pytest
from PySide6.QtCore import QObject, Qt, QUrl, QPointF
from PySide6.QtTest import QTest

from editor_core.common import ProjectCreate, TrackCreate
from tests.test_commands_desktop import stage as shared_stage, evaluate, key
from tests.test_media_library_qml import choose, click, setup
from tests.test_media_relink import files as shared_files
from tests.test_media_remove_qml import wait

files = shared_files
pytestmark = pytest.mark.ffmpeg


@pytest.fixture
def stage(tmp_path, monkeypatch):
    # A real profile path exercises URI escaping through Qt's decoder.
    profile = tmp_path / 'São Paulo # 100%'
    profile.mkdir()
    yield from shared_stage.__wrapped__(profile, monkeypatch)


def open_source(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    suite = stage['suite']
    p = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'],
                                        kind='video', name='Destino V2'))
    tid = next(t['trackId'] for t in p['tracks'] if t['name'] == 'Destino V2')
    stage['timelineController'].refresh()
    evaluate(stage, 'abaMonitor = 1')
    QTest.qWait(120)
    choose(stage, 'sourceAssetChooser', 0)
    wait(lambda: evaluate(stage, 'sourceMonitor.canMark'))
    source = stage['win'].findChild(QObject, 'sourceMonitor')
    mp = source.findChild(QObject, 'sourceMediaPlayer')
    assert Path(QUrl(mp.property('source')).toLocalFile()) == Path(stage['mediaController'].playablePath(assets[0]['assetId']))
    assert mp.property('duration') == 4000
    tracks = evaluate(stage, 'sourceMonitor.destinationTracks.map(t => t.trackId)')
    if hasattr(tracks, 'toVariant'):
        tracks = tracks.toVariant()
    choose(stage, 'sourceTargetTrack', tracks.index(tid))
    return pid, assets, tid, source, mp


@pytest.mark.parametrize('overwrite', [False, True])
def test_source_pointer_marks_assemble_into_chosen_lane_and_undo(stage, files, tmp_path, overwrite, record_property):
    if overwrite:
        stage['win'].resize(1000, 720)
    pid, assets, tid, source, mp = open_source(stage, files, tmp_path)
    before = stage['suite'].get_project(pid)['clips']
    for pos, button in ((1, 'sourceMarkIn'), (2, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(pos))
        click(stage, button)
    assert source.property('sourceIn') == 1 and source.property('sourceOut') == 2
    geometry = {}
    for name in ('sourceMonitor', 'sourceAssemblyMode', 'sourceTargetTrack', 'sourceInsert', 'sourceOverwrite'):
        obj = stage['win'].findChild(QObject, name)
        point = obj.mapToScene(QPointF())
        geometry[name] = {'x':point.x(), 'y':point.y(), 'width':obj.width(), 'height':obj.height()}
    record_property('source_geometry', json.dumps(geometry))
    bounds = geometry['sourceMonitor']
    for name, item in geometry.items():
        if name == 'sourceMonitor':
            continue
        assert bounds['x'] <= item['x'] and item['x'] + item['width'] <= bounds['x'] + bounds['width'] + 1, name
        assert bounds['y'] <= item['y'] and item['y'] + item['height'] <= bounds['y'] + bounds['height'] + 1, name
    screen = tmp_path / 'source-controls-before.png'
    assert stage['win'].grabWindow().save(str(screen))
    record_property('source_screen', str(screen))
    clicked = []
    button = stage['win'].findChild(QObject, 'sourceOverwrite' if overwrite else 'sourceInsert')
    button.clicked.connect(lambda: clicked.append(True))
    click(stage, 'sourceOverwrite' if overwrite else 'sourceInsert')
    assert clicked, geometry
    result = stage['suite'].get_project(pid)['clips']
    assert [c for c in result if c['trackId'] != tid] == before
    added = [c for c in result if c['trackId'] == tid]
    assert len(added) == 1
    assert (added[0]['assetId'], added[0]['sourceStart'], added[0]['sourceEnd'], added[0]['timelineStart']) == (
        assets[0]['assetId'], 1, 2, .5)
    assert source.property('lastError') == ''
    ctl = stage['timelineController']
    assert ctl.undoLast()
    assert stage['suite'].get_project(pid)['clips'] == before
    assert ctl.redoLast()
    assert stage['suite'].get_project(pid)['clips'] == result
    assert source.property('sourceIn') == 1 and source.property('sourceOut') == 2
    assert not stage['warnings'], stage['warnings']


def test_source_keyboard_marks_do_not_change_timeline_region_and_project_switch_clears_source(stage, files, tmp_path):
    pid, _, _, source, mp = open_source(stage, files, tmp_path)
    before = stage['suite']._project_path(pid).read_bytes()
    evaluate(stage, 'contentItem.forceActiveFocus()')
    for pos, shortcut in ((1, Qt.Key_I), (2, Qt.Key_O)):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(pos))
        key(stage, shortcut)
    assert source.property('sourceIn') == 1 and source.property('sourceOut') == 2
    assert stage['suite']._project_path(pid).read_bytes() == before
    click(stage, 'sourceTargetTrack')
    assert evaluate(stage, 'dialogoAberto')
    key(stage, Qt.Key_I)
    assert source.property('sourceIn') == 1
    key(stage, Qt.Key_Escape)
    other = stage['suite'].create_project(ProjectCreate(name='Outro projeto privado'))['projectId']
    assert stage['projectController'].openProject(other)
    assert source.property('assetId') == '' and source.property('targetTrackId') == ''
    assert source.property('sourceIn') == -1 and source.property('sourceOut') == -1
    assert QUrl(mp.property('source')).isEmpty()
    assert not stage['warnings'], stage['warnings']
