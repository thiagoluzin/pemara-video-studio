"""Editable Source still-image duration through real QML input and export."""
import json
import subprocess

import numpy as np
import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest

from editor_core.common import ProjectCreate, TrackCreate
from tests.test_commands_desktop import evaluate
from tests.test_media_library_qml import choose, click
from tests.test_media_remove_qml import wait
from tests.test_source_assembly_qml import stage as shared_stage

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def opened_image(stage, tmp_path):
    suite = stage['suite']
    path = tmp_path / 'Foto azul # São Paulo.png'
    image = QImage(80, 60, QImage.Format_RGB32)
    image.fill(QColor('blue'))
    assert image.save(str(path))
    pid = suite.create_project(ProjectCreate(name='Fonte imagem', width=320, height=240, fps=10))['projectId']
    asset = suite.add_local_file(pid, path)
    project = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'], kind='video', name='Foto V2'))
    tid = next(t['trackId'] for t in project['tracks'] if t['name'] == 'Foto V2')
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    evaluate(stage, 'abaMonitor = 1; sourceMonitor.openAsset("' + asset['assetId'] + '")')
    QTest.qWait(140)
    source = stage['win'].findChild(QObject, 'sourceMonitor')
    tracks = evaluate(stage, 'sourceMonitor.destinationTracks.map(t => t.trackId)')
    if hasattr(tracks, 'toVariant'):
        tracks = tracks.toVariant()
    choose(stage, 'sourceTargetTrack', tracks.index(tid))
    return suite, pid, tid, source


def enter_duration(stage, value):
    control = stage['win'].findChild(QObject, 'sourceImageDuration')
    assert control is not None and control.property('visible') and control.property('enabled')
    field = control.property('contentItem')
    field.forceActiveFocus()
    QTest.keyClick(stage['win'], Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(stage['win'], Qt.Key_Backspace)
    for char in value:
        QTest.keyClick(stage['win'], Qt.Key(ord(char)))
    QTest.keyClick(stage['win'], Qt.Key_Return)
    QTest.qWait(50)
    return control


@pytest.mark.parametrize('overwrite', [False, True])
def test_source_image_duration_decimal_assembly_lane_and_history(stage, tmp_path, overwrite):
    suite, pid, tid, source = opened_image(stage, tmp_path)
    if overwrite:
        stage['win'].resize(1000, 720)
        QTest.qWait(100)
    before = suite._project_path(pid).read_bytes()
    assert source.property('imageDurationSeconds') == 4
    control = enter_duration(stage, '2,5' if overwrite else '2.5')
    assert control.property('value') == 25 and source.property('imageDurationSeconds') == 2.5
    assert suite._project_path(pid).read_bytes() == before
    evaluate(stage, 'abaMonitor = 0; abaMonitor = 1')
    QTest.qWait(100)
    click(stage, 'sourceOverwrite' if overwrite else 'sourceInsert')
    result = suite.get_project(pid)['clips']
    assert len(result) == 1, (source.property('lastError'), stage['warnings'])
    assert (result[0]['trackId'], result[0]['duration'], result[0]['sourceEnd']) == (tid, 2.5, 2.5)
    assert result[0].get('audioStream') is None
    ctl = stage['timelineController']
    assert ctl.undoLast()['ok'] and suite.get_project(pid)['clips'] == []
    assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'] == result
    assert stage['projectController'].openProject(pid) and suite.get_project(pid)['clips'] == result
    assert not stage['warnings'], stage['warnings']


def test_source_image_duration_reaches_the_export_frame_count(stage, tmp_path, record_property):
    suite, pid, _, _ = opened_image(stage, tmp_path)
    enter_duration(stage, '2.5')
    click(stage, 'sourceInsert')
    out = tmp_path / 'imagem-480p.mp4'
    command, _ = suite._render_command(suite.get_project(pid), out, profile='quality', encoder='cpu',
                                       work_dir=tmp_path, spec={'resolution': '480p'})
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams',
        '-show_format', '-of', 'json', str(out)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    assert video['height'] == 480 and int(video['nb_read_frames']) == 25
    assert abs(float(video['duration']) - 2.5) < .02
    rgb = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(out), '-vf', 'scale=1:1',
        '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    frames = np.frombuffer(rgb, dtype=np.uint8).reshape(-1, 3)
    assert len(frames) == 25 and np.all(frames[:, 2] > 180) and np.all(frames[:, :2] < 40)
    record_property('image_export_path', str(out))
    record_property('image_export_ffprobe', json.dumps(probe))
    subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(out), '-f', 'null', '-'],
                   check=True, capture_output=True, timeout=30)
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('text,expected', [('0', .1), ('3601', 3600), ('', 4)])
def test_source_image_duration_bounds_and_empty_entry_do_not_edit_the_project(stage, tmp_path, text, expected):
    suite, pid, _, source = opened_image(stage, tmp_path)
    before = suite._project_path(pid).read_bytes()
    enter_duration(stage, text)
    assert source.property('imageDurationSeconds') == expected
    assert suite._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']
