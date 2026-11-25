"""Source Home/End owns its decoder and does not edit the hidden timeline."""
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QAudioBufferOutput, QAudioFormat, QMediaPlayer
from PySide6.QtTest import QTest

from tests.test_commands_desktop import evaluate, key
from tests.test_media_library_qml import choose, click
from tests.test_media_remove_qml import wait
from tests.test_source_audio_selection import stage as shared_stage, bilingual as shared_bilingual, open_bilingual, peak

stage, bilingual = shared_stage, shared_bilingual
pytestmark = pytest.mark.ffmpeg


@pytest.mark.parametrize('empty_timeline', [False, True])
def test_source_home_end_preserve_range_project_audio_and_timeline(stage, bilingual, empty_timeline):
    suite, pid, _, source, mp = open_bilingual(stage, bilingual)
    choose(stage, 'sourceAudioTrack', 1)
    for pos, button in ((.3, 'sourceMarkIn'), (1.5, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(pos))
        click(stage, button)
    if not empty_timeline:
        click(stage, 'sourceInsert')
        stage['timelineController'].setPlayhead(.5)
    cursor = stage['timelineController'].playhead
    before = suite._project_path(pid).read_bytes()
    evaluate(stage, 'contentItem.forceActiveFocus()')
    assert evaluate(stage, 'commandReason("playback.start")') == ''
    key(stage, Qt.Key_Home)
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == 0)
    assert not mp.property('playing')
    key(stage, Qt.Key_End)
    wait(lambda: mp.property('position') == mp.property('duration'))
    assert source.property('canMark') and not mp.property('playing')
    assert (source.property('sourceIn'), source.property('sourceOut')) == (.3, 1.5)
    assert source.property('selectedAudioStream') == mp.property('activeAudioTrack') == 1
    assert stage['timelineController'].playhead == cursor
    assert not stage['playerController'].sequencePlaying
    assert suite._project_path(pid).read_bytes() == before
    key(stage, Qt.Key_O)
    assert source.property('sourceOut') == mp.property('duration') / 1000
    assert not stage['warnings'], stage['warnings']


def test_source_end_then_space_restarts_with_actual_portuguese_audio(stage, bilingual, record_property):
    _, _, _, _, mp = open_bilingual(stage, bilingual)
    choose(stage, 'sourceAudioTrack', 1)
    output = QAudioBufferOutput()
    mp.setProperty('audioBufferOutput', output)
    buffers = []
    def receive(buffer):
        if buffer.isValid():
            fmt = buffer.format()
            assert fmt.sampleFormat() == QAudioFormat.Float
            samples = np.frombuffer(bytes(buffer.constData()), dtype='<f4').reshape(-1, fmt.channelCount()).mean(axis=1)
            buffers.append((samples.copy(), fmt.sampleRate()))
    output.audioBufferReceived.connect(receive)
    evaluate(stage, 'contentItem.forceActiveFocus()')
    key(stage, Qt.Key_End)
    wait(lambda: mp.property('position') == mp.property('duration'))
    key(stage, Qt.Key_Space)
    wait(lambda: mp.property('playbackState') == QMediaPlayer.PlayingState)
    wait(lambda: bool(buffers) and sum(len(data) for data, _ in buffers) >= buffers[0][1] // 2)
    key(stage, Qt.Key_K)
    assert mp.property('position') < mp.property('duration')
    actual = peak(np.concatenate([data for data, _ in buffers]), buffers[0][1])
    assert abs(actual - 660) < 5, actual
    record_property('source_end_restart_audio_hz', float(actual))
    mp.setProperty('audioBufferOutput', None)
    assert not stage['playerController'].sequencePlaying
    assert not stage['warnings'], stage['warnings']


def test_source_navigation_guards_unavailable_and_popup_without_changing_program(stage, bilingual):
    suite, pid, _, source, mp = open_bilingual(stage, bilingual)
    before = suite._project_path(pid).read_bytes()
    evaluate(stage, 'sourceMonitor.irPara(.5); contentItem.forceActiveFocus()')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    click(stage, 'sourceAudioTrack')
    assert evaluate(stage, 'dialogoAberto')
    key(stage, Qt.Key_End)
    assert stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5)
    key(stage, Qt.Key_Escape)
    evaluate(stage, 'sourceMonitor.openAsset("")')
    assert evaluate(stage, 'executeCommand("playback.start")') is False
    assert source.property('assetId') == '' and mp.property('position') == 0
    assert suite._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']


def test_source_home_uses_remapped_shortcut_and_program_boundaries_keep_source(stage, bilingual):
    suite, pid, _, source, mp = open_bilingual(stage, bilingual)
    click(stage, 'sourceInsert')
    evaluate(stage, 'sourceMonitor.irPara(.5); contentItem.forceActiveFocus()')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    assert stage['projectController'].commands.saveShortcut('playback.start', 'Alt+Home')
    QTest.qWait(50)
    key(stage, Qt.Key_Home)
    assert stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5)
    key(stage, Qt.Key_Home, Qt.AltModifier)
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == 0)
    evaluate(stage, 'sourceMonitor.irPara(.7)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(.7))
    before = suite._project_path(pid).read_bytes()
    evaluate(stage, 'abaMonitor = 0; contentItem.forceActiveFocus()')
    key(stage, Qt.Key_End)
    wait(lambda: stage['timelineController'].playhead == stage['timelineController'].duration)
    key(stage, Qt.Key_Home, Qt.AltModifier)
    wait(lambda: stage['timelineController'].playhead == 0)
    assert stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(.7) and source.property('assetId') != ''
    assert suite._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']
