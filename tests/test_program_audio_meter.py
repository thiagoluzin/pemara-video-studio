"""PCM formats/channel separation, true overload and transport lifecycle."""
from array import array
import math

import pytest
from PySide6.QtCore import QByteArray, QCoreApplication
from PySide6.QtMultimedia import QAudioBuffer, QAudioFormat, QMediaPlayer

from desktop.controllers.program_audio_meter import ProgramAudioMeter, measure_buffer


def buffer(code, values, channels=2):
    fmt = QAudioFormat()
    fmt.setSampleRate(48000)
    fmt.setChannelCount(channels)
    fmt.setSampleFormat({'B': QAudioFormat.UInt8, 'h': QAudioFormat.Int16,
                         'i': QAudioFormat.Int32, 'f': QAudioFormat.Float}[code])
    return QAudioBuffer(QByteArray(array(code, values).tobytes()), fmt, 100000)


@pytest.mark.parametrize('code,values,expected', [
    ('B', [128,192,128,64], [0,.5]),
    ('h', [0,16384,0,-16384], [0,.5]),
    ('i', [0,1073741824,0,-1073741824], [0,.5]),
    ('f', [0,.5,0,-.5], [0,.5]),
])
def test_interleaved_pcm_formats_preserve_channel_rms_and_db(code, values, expected):
    result = measure_buffer(buffer(code, values))
    assert result['frames'] == 2 and result['startUs'] == 100000
    for row, value in zip(result['channels'], expected, strict=True):
        assert row['peak'] == row['rms'] == value
        assert row['rmsDb'] == (20*math.log10(value) if value else -120)
        assert not row['clipping']


def test_multichannel_and_float_overload_are_not_folded_or_clamped():
    result = measure_buffer(buffer('f', [0,.25,-.5,1,1.25,-2], channels=6))
    assert [row['peak'] for row in result['channels']] == [0,.25,.5,1,1.25,2]
    assert [row['clipping'] for row in result['channels']] == [False,False,False,True,True,True]
    assert result['channels'][-1]['peakDb'] > 0
    with pytest.raises(ValueError, match='finitas'):
        measure_buffer(buffer('f', [0,float('nan')]))


def test_stale_generation_paused_buffers_and_expiration_do_not_leave_false_levels():
    app = QCoreApplication.instance() or QCoreApplication([])
    player = QMediaPlayer()
    meter = ProgramAudioMeter(player)
    frame = buffer('f', [.5,.25])
    meter._receive(frame, meter._generation-1)
    meter._receive(frame, meter._generation)
    assert not meter.levels['active']
    meter._state = measure_buffer(frame)
    meter._last = 1
    meter._expire()
    assert not meter.levels['active']
    meter._state = measure_buffer(frame)
    meter._playback_changed(QMediaPlayer.PausedState)
    assert not meter.levels['active']
    meter._state = measure_buffer(frame)
    meter._source_changed()
    assert not meter.levels['active'] and player.audioBufferOutput() is meter._output
    player.setAudioBufferOutput(None)
    meter.deleteLater();player.deleteLater();app.processEvents()
