"""Source transport must own Space/K and preserve the hidden monitor's state."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QMediaPlayer

from tests.test_commands_desktop import evaluate, key
from tests.test_media_library_qml import click
from tests.test_media_remove_qml import wait
from tests.test_source_assembly_qml import stage as shared_stage, files as shared_files, open_source

stage, files = shared_stage, shared_files
pytestmark = pytest.mark.ffmpeg


@pytest.mark.parametrize('empty_timeline', [False, True])
def test_space_controls_source_even_before_the_first_timeline_clip(stage, files, tmp_path, empty_timeline):
    pid, _, _, _, mp = open_source(stage, files, tmp_path)
    timeline = stage['timelineController']
    if empty_timeline:
        clip = stage['suite'].get_project(pid)['clips'][0]
        timeline.selectClip(clip['clipId'])
        assert timeline.deleteSelected() and timeline.duration == 0
    position = timeline.playhead
    before = stage['suite']._project_path(pid).read_bytes()
    key(stage, Qt.Key_Space)
    wait(lambda: mp.property('playbackState') == QMediaPlayer.PlayingState, seconds=2)
    wait(lambda: mp.property('position') > 0, seconds=2)
    assert not stage['playerController'].sequencePlaying
    assert timeline.playhead == position
    key(stage, Qt.Key_Space)
    wait(lambda: mp.property('playbackState') == QMediaPlayer.PausedState, seconds=2)
    assert stage['suite']._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']


def test_k_pauses_source_and_monitor_switch_keeps_source_marks_and_position(stage, files, tmp_path):
    _, _, _, source, mp = open_source(stage, files, tmp_path)
    for pos, button in ((1, 'sourceMarkIn'), (2, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pos)
        click(stage, button)
    click(stage, 'sourcePlayPause')
    wait(lambda: mp.property('playbackState') == QMediaPlayer.PlayingState)
    key(stage, Qt.Key_K)
    wait(lambda: mp.property('playbackState') == QMediaPlayer.PausedState, seconds=2)
    position = mp.property('position')
    asset = source.property('assetId')
    evaluate(stage, 'abaMonitor = 0; contentItem.forceActiveFocus()')
    key(stage, Qt.Key_Space)
    wait(lambda: stage['playerController'].sequencePlaying)
    evaluate(stage, 'abaMonitor = 1')
    wait(lambda: not stage['playerController'].sequencePlaying)
    assert mp.property('position') == position
    assert mp.property('playbackState') == QMediaPlayer.PausedState
    assert (source.property('assetId'), source.property('sourceIn'), source.property('sourceOut')) == (asset, 1, 2)
    assert not stage['warnings'], stage['warnings']


def test_source_end_allows_out_mark_and_space_restarts_source(stage, files, tmp_path):
    _, _, _, source, mp = open_source(stage, files, tmp_path)
    evaluate(stage, 'sourceMonitor.irPara(3.9)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == 3.9)
    click(stage, 'sourcePlayPause')
    wait(lambda: mp.property('mediaStatus') == QMediaPlayer.EndOfMedia)
    assert source.property('canMark')
    key(stage, Qt.Key_O)
    assert source.property('sourceOut') == 4
    key(stage, Qt.Key_Space)
    wait(lambda: mp.property('playbackState') == QMediaPlayer.PlayingState)
    assert mp.property('position') < 4000
    assert not stage['playerController'].sequencePlaying
    assert not stage['warnings'], stage['warnings']


def test_frame_step_owns_source_without_moving_hidden_timeline(stage, files, tmp_path):
    pid, _, _, _, mp = open_source(stage, files, tmp_path)
    before = stage['suite']._project_path(pid).read_bytes()
    position = stage['timelineController'].playhead
    transport = stage['mediaController'].sourceTransport
    assert evaluate(stage, 'executeCommand("playback.next_frame")') is True
    wait(lambda: not transport.busy and transport.position > 0)
    assert transport.position == pytest.approx(.1)
    assert stage['timelineController'].playhead == position
    assert stage['suite']._project_path(pid).read_bytes() == before
    assert mp.property('audioOutput').property('volume') == 0
