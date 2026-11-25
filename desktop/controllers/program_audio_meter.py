"""Passive PCM metering of the existing Program decoder, before listening gain.

No second player/output, DSP or audio-device settings are introduced here.
"""
from __future__ import annotations

from array import array
import math
import time

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioBufferOutput, QAudioFormat, QMediaPlayer


def measure_buffer(buffer) -> dict:
    """Measure every interleaved channel; preserve over-range float peaks."""
    fmt = buffer.format()
    channels, frames = fmt.channelCount(), buffer.frameCount()
    if not buffer.isValid() or channels < 1 or frames < 1:
        raise ValueError('Buffer PCM vazio')
    types = {
        QAudioFormat.SampleFormat.UInt8: ('B', 128.0, 128.0),
        QAudioFormat.SampleFormat.Int16: ('h', 32768.0, 0.0),
        QAudioFormat.SampleFormat.Int32: ('i', 2147483648.0, 0.0),
        QAudioFormat.SampleFormat.Float: ('f', 1.0, 0.0),
    }
    spec = types.get(fmt.sampleFormat())
    if spec is None:
        raise ValueError('Formato PCM não suportado')
    code, scale, offset = spec
    samples = array(code)
    samples.frombytes(bytes(buffer.constData())[:buffer.byteCount()])
    if len(samples) != channels * frames:
        raise ValueError('Buffer PCM incompleto')
    rows = []
    threshold = 1.0 if code == 'f' else 1.0 - 1.0 / scale
    for channel in range(channels):
        values = [(float(v) - offset) / scale for v in samples[channel::channels]]
        if not all(math.isfinite(v) for v in values):
            raise ValueError('Amostras PCM não finitas')
        peak = max(abs(v) for v in values)
        rms = math.sqrt(math.fsum(v * v for v in values) / frames)
        rows.append(dict(channel=channel + 1, peak=peak, rms=rms,
                         peakDb=20 * math.log10(peak) if peak else -120.0,
                         rmsDb=20 * math.log10(rms) if rms else -120.0,
                         clipping=peak >= threshold))
    return dict(active=True, channels=rows, frames=frames, sampleRate=fmt.sampleRate(),
                startUs=buffer.startTime(), durationUs=buffer.duration(),
                scope='PCM do Programa, antes do volume e mudo de escuta')


class ProgramAudioMeter(QObject):
    changed = Signal()

    def __init__(self, player, parent=None):
        super().__init__(parent)
        self._player = player
        self._state = self._empty()
        self._last = 0.0
        self._generation = 0
        self._output = QAudioBufferOutput(self)
        self._callback = None
        player.setAudioBufferOutput(self._output)
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._expire)
        player.sourceChanged.connect(self._source_changed)
        player.playbackStateChanged.connect(self._playback_changed)
        player.mediaStatusChanged.connect(self._media_changed)
        self._source_changed()

    @staticmethod
    def _empty():
        return dict(active=False, channels=[], frames=0, sampleRate=0,
                    startUs=-1, durationUs=0,
                    scope='PCM do Programa, antes do volume e mudo de escuta')

    @Property('QVariantMap', notify=changed)
    def levels(self):
        return self._state

    @Slot()
    def reset(self):
        self._last = 0.0
        if self._state != self._empty():
            self._state = self._empty()
            self.changed.emit()

    def _source_changed(self, *_):
        self.reset()
        self._generation += 1
        generation = self._generation
        if self._callback is not None:
            self._output.audioBufferReceived.disconnect(self._callback)
        self._callback = lambda buffer: self._receive(buffer, generation)
        self._output.audioBufferReceived.connect(self._callback)

    def _playback_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._timer.start()
        else:
            self._timer.stop()
            self.reset()

    def _media_changed(self, status):
        if status in (QMediaPlayer.MediaStatus.LoadingMedia,
                      QMediaPlayer.MediaStatus.NoMedia,
                      QMediaPlayer.MediaStatus.InvalidMedia,
                      QMediaPlayer.MediaStatus.EndOfMedia):
            self.reset()

    def _expire(self):
        if self._last and time.monotonic() - self._last > .4:
            self.reset()

    def _receive(self, buffer, generation):
        if generation != self._generation or self._player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            return
        if not buffer.isValid():
            self.reset()
            return
        # Ignore stale/pre-roll buffers around seeks; position is decoder time.
        start = buffer.startTime()
        position = self._player.position() * 1000
        if start < 0 or start + buffer.duration() < position - 250000 or start > position + 250000:
            return
        try:
            state = measure_buffer(buffer)
        except ValueError:
            self.reset()
            return
        self._state = state
        self._last = time.monotonic()
        self.changed.emit()
