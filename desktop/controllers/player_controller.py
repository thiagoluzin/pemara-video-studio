"""PlayerController — a previa: arquivo da Biblioteca OU a timeline.

Dois modos, um so `QMediaPlayer`:

* **file** — o ▶ do cartao da Biblioteca: toca o arquivo solto, como antes.
* **sequence** — a TIMELINE: com a suite vinculada, reproduz o cache composto
  pelo grafo do export (imagem e mixagem juntas). A sequência sem vídeo base
  conserva o caminho legado de arquivo individual.

A regra de "o que toca agora" NAO mora aqui: quem responde e
`editor_core.sequence.Sequence` (puro, testado sem Qt). Este controlador so
pergunta e obedece — carrega a fonte certa, posiciona no ponto de origem e
deixa o relogio do proprio `QMediaPlayer` mandar no tempo, que e o que
mantem imagem e som casados.

Por que o relogio e o do player e nao um `QTimer` puro: `positionChanged`
vem do decodificador. Um timer contando sozinho desanda do audio em poucos
segundos (o video trava em buffer e o som nao). O timer aqui existe so para
os VAZIOS, onde nao ha decodificador nenhum para consultar.
"""

from __future__ import annotations

import math
from fractions import Fraction
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QElapsedTimer, QObject, Property, QTimer, Signal, Slot
from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink

from .decoder_acceleration import DecoderAccelerationMonitor
from .program_output_controller import ProgramOutputController
from .program_audio_meter import ProgramAudioMeter
from .program_video_scopes import ProgramVideoScopes

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENGINES_DIR = REPO_ROOT / "engines"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.sequence import Sequence, SequenceClip  # noqa: E402
from editor_core.time_model import quantize_time  # noqa: E402
from editor_core.render_graph import to_output_time  # noqa: E402
from editor_core.frame_index import _fingerprint  # noqa: E402

# Intervalo do relogio dos vazios. 30 ms ~ 33 Hz: suficiente para o playhead
# andar liso e barato o bastante para nao pesar (a UI nao e reconstruida).
TICK_MS = 33

# Dois clipes do MESMO arquivo com a origem emendada (fim de um = inicio do
# outro) tocam sem recarregar: e o caso do corte e do "juntar". Recarregar
# aqui daria um engasgo visivel em cada emenda.
CONTIGUIDADE_S = 0.05

# Quanto o playhead espera uma fonte que nao abre antes de desistir dela.
# Esperar para sempre tambem e defeito: um arquivo corrompido travaria a
# previa no primeiro quadro, sem mensagem e sem saida.
CARGA_MAXIMA_S = 2.0


class FrameDropCounter:
    """Estima quadros omitidos pelos timestamps CFR recebidos pelo monitor."""

    def __init__(self) -> None:
        self.fps = 0.0
        self.received = 0
        self.expected = 0
        self.dropped = 0
        self.last_pts_us: int | None = None
        self.measurement_frames = 0
        self.measurement_start: float | None = None
        self.measurement_end: float | None = None

    def reset(self, fps: float = 0.0) -> None:
        rate = float(fps)
        self.fps = rate if math.isfinite(rate) and rate > 0 else 0.0
        self.received = self.expected = self.dropped = 0
        self.last_pts_us = None
        self._reset_rate_window()

    def _reset_rate_window(self) -> None:
        self.measurement_frames = 0
        self.measurement_start = None
        self.measurement_end = None

    def reset_baseline(self) -> None:
        # Pausas e seeks iniciam uma nova janela de medição sem apagar o total.
        self.last_pts_us = None
        self._reset_rate_window()

    def observe(self, pts_us: int, fps: float, wall_time: float | None = None) -> bool:
        try:
            rate = float(fps)
            pts = int(pts_us)
        except (TypeError, ValueError, OverflowError):
            return False
        if pts < 0 or rate <= 0 or not math.isfinite(rate):
            return False
        if abs(rate - self.fps) > 1e-6:
            self.reset(rate)
        try:
            sample_time = time.perf_counter() if wall_time is None else float(wall_time)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(sample_time):
            return False
        if self.last_pts_us is None:
            self.last_pts_us = pts
            self.received += 1
            self.expected += 1
            self._observe_rate(sample_time)
            return True
        delta = pts - self.last_pts_us
        if delta <= 0:
            # Timestamp repetido ou relógio reiniciado; nunca contar como perda.
            if delta < 0:
                self.last_pts_us = pts
            return False
        steps = int(round(delta * self.fps / 1_000_000))
        if steps < 1:
            return False
        self.last_pts_us = pts
        self.received += 1
        self.expected += steps
        self.dropped += steps - 1
        self._observe_rate(sample_time)
        return True

    def _observe_rate(self, wall_time: float) -> None:
        if self.measurement_start is None:
            self.measurement_start = wall_time
        self.measurement_end = wall_time
        self.measurement_frames += 1

    @property
    def measured_fps(self) -> float:
        if self.measurement_frames < 2 or self.measurement_start is None or self.measurement_end is None:
            return 0.0
        elapsed = self.measurement_end - self.measurement_start
        return (self.measurement_frames - 1) / elapsed if elapsed > 0 else 0.0

    @property
    def measurement_seconds(self) -> float:
        if self.measurement_start is None or self.measurement_end is None:
            return 0.0
        return max(0.0, self.measurement_end - self.measurement_start)


class PlayerController(QObject):
    """Ponte QML <-> QMediaPlayer para o painel de previa."""

    sourceChanged = Signal()
    playingChanged = Signal()
    positionChanged = Signal()
    durationChanged = Signal()
    volumeChanged = Signal()
    mutedChanged = Signal()
    mediaLoaded = Signal()
    errorOccurred = Signal(str)
    modeChanged = Signal()
    sequenceChanged = Signal()
    sequenceTimeChanged = Signal()
    previewChanged = Signal()
    playbackMetricsChanged = Signal()
    transportChanged = Signal()
    decoderStatusChanged = Signal()
    audioLevelsChanged = Signal()
    sourceFrameReady = Signal("QVariantMap")
    sourceFrameCueChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._decoder_monitor = DecoderAccelerationMonitor(self)
        self._decoder_monitor.changed.connect(self.decoderStatusChanged)
        self._program_output = ProgramOutputController(self)
        self._program_output.errorOccurred.connect(self.errorOccurred)
        self._player = QMediaPlayer(self)
        self._video_scopes = ProgramVideoScopes(self,player=self._player)
        self._player.mediaStatusChanged.connect(self._scope_media_status)
        self._audio_meter = ProgramAudioMeter(self._player, self)
        self._audio_meter.changed.connect(self.audioLevelsChanged)
        self._decoder_monitor.attach_player(self._player)
        self._audio = QAudioOutput(self)
        self._master_volume = 0.8
        self._user_muted = False
        self._audio.setVolume(self._master_volume)
        self._player.setAudioOutput(self._audio)
        # Sink estavel desde o boot: o QML liga uma vez e nunca religa.
        self._sink = QVideoSink(self)
        self._player.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_preview_frame)
        self._preview = None
        self._composed_path = ""
        self._composed_meta: dict = {}
        self._resume_preview = False
        self._preroll = False
        self._source_cue = None
        self._source_frame_validator = None
        self._source_cue_generation = 0
        self._source_cue_timer = QTimer(self)
        self._source_cue_timer.setSingleShot(True)
        self._source_cue_timer.setInterval(10000)
        self._source_cue_timer.timeout.connect(self._source_cue_timeout)
        self._frame_drop_counter = FrameDropCounter()

        self._source = ""
        self._playing = False
        self._position = 0
        self._duration = 0

        # -- modo sequencia --------------------------------------------
        self._mode = "file"
        self._seq: Optional[Sequence] = None
        self._seq_time = 0.0
        self._seq_playing = False
        self._inside_preview_invalidation = False
        self._jkl_direction = 0
        self._jkl_rate_index = 0
        self._jkl_rate = 1.0
        self._reverse_clock_position: float | None = None
        self._active: Optional[SequenceClip] = None
        self._active_path = ""
        self._resolver: Optional[Callable[[str], str]] = None
        self._path_cache: dict[str, str] = {}
        self._path_cache_ids: frozenset[str] = frozenset()
        self._failed: set[str] = set()
        self._loading_since = 0.0
        self._pending: Optional[tuple[int, bool]] = None
        self._clock = QElapsedTimer()
        self._tick = QTimer(self)
        self._tick.setInterval(TICK_MS)
        self._tick.timeout.connect(self._on_tick)

        self._player.playbackStateChanged.connect(self._on_state_changed)
        self._player.positionChanged.connect(self._on_position_changed)
        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.mediaStatusChanged.connect(self._on_status_changed)
        self._player.errorOccurred.connect(self._on_player_error)

    @Slot(QObject)
    def observeDecoderPlayer(self, player: QObject) -> None:
        from .decoder_acceleration import observe_player
        observe_player(player)

    # -- propriedades (QML liga aqui) ----------------------------------
    def _get_source(self) -> str:
        return self._source

    def _get_playing(self) -> bool:
        return (self._seq_playing or self._resume_preview) if self._in_sequence() else self._playing

    def _get_position(self) -> int:
        if self._in_sequence():
            return int(round(self._seq_time * 1000.0))
        return self._position

    def _get_duration(self) -> int:
        if self._in_sequence():
            return int(round((self._seq.duration if self._seq else 0.0) * 1000.0))
        return self._duration

    def _get_volume(self) -> float:
        return round(float(self._master_volume), 3)

    def _get_muted(self) -> bool:
        # Vontade do usuario, nao o estado da saida: um clipe sem som deixa a
        # saida muda, e o botao mostraria "mudo" sem ninguem ter pedido.
        return bool(self._user_muted)

    def _get_has_media(self) -> bool:
        if self._in_sequence():
            return self._get_has_sequence()
        return bool(self._source)

    def _get_video_sink(self) -> Any:
        return self._player.videoSink()

    def _get_mode(self) -> str:
        return self._mode

    def _get_sequence_time(self) -> float:
        return round(self._seq_time, 6)

    def _get_sequence_duration(self) -> float:
        return round(self._seq.duration, 6) if self._seq else 0.0

    def _get_has_sequence(self) -> bool:
        return self._has_sequence_content()

    def _has_sequence_content(self) -> bool:
        return self._seq is not None and (not self._seq.is_empty()
            or (self._seq.duration>0 and self._managed_preview()))

    def _get_sequence_playing(self) -> bool:
        return self._seq_playing

    def _get_sequence_debug(self) -> dict:
        """O que o painel de debug mostra — a mesma pergunta do render."""
        if self._seq is None:
            return {}
        info = self._seq.describe(self._seq_time)
        info["playing"] = self._seq_playing
        info["mode"] = self._mode
        info["activeClipId"] = self._active.clip_id if self._active else ""
        return info

    source = Property(str, _get_source, notify=sourceChanged)
    playing = Property(bool, _get_playing, notify=playingChanged)
    position = Property(int, _get_position, notify=positionChanged)
    duration = Property(int, _get_duration, notify=durationChanged)
    volume = Property(float, _get_volume, notify=volumeChanged)
    muted = Property(bool, _get_muted, notify=mutedChanged)
    hasMedia = Property(bool, _get_has_media, notify=sourceChanged)
    videoSink = Property(QObject, _get_video_sink, constant=True)
    mode = Property(str, _get_mode, notify=modeChanged)
    sequenceTime = Property(float, _get_sequence_time, notify=sequenceTimeChanged)
    sequenceDuration = Property(float, _get_sequence_duration, notify=sequenceChanged)
    sequencePlaying = Property(bool, _get_sequence_playing, notify=playingChanged)
    hasSequence = Property(bool, _get_has_sequence, notify=sequenceChanged)
    sequenceDebug = Property("QVariantMap", _get_sequence_debug, notify=sequenceTimeChanged)

    def _get_transport_label(self) -> str:
        if not self._jkl_direction:
            return ""
        rate = f"{self._jkl_rate:g}×"
        return f"−{rate} · sem áudio" if self._jkl_direction < 0 else rate

    transportLabel = Property(str, _get_transport_label, notify=transportChanged)

    def _get_frame_drop_metrics(self) -> dict:
        counter = self._frame_drop_counter
        rate = counter.dropped / counter.expected if counter.expected else 0.0
        return {"received": counter.received, "expected": counter.expected,
                "dropped": counter.dropped, "rate": rate,
                "measuredFps": counter.measured_fps,
                "measurementFrames": counter.measurement_frames,
                "measurementSeconds": counter.measurement_seconds}

    frameDropMetrics = Property("QVariantMap", _get_frame_drop_metrics,
                                notify=playbackMetricsChanged)

    @Property("QVariantMap", notify=audioLevelsChanged)
    def audioLevels(self):
        return self._audio_meter.levels

    @Property(QObject, constant=True)
    def videoScopes(self):
        return self._video_scopes

    def _scope_media_status(self, status):
        if status in (QMediaPlayer.MediaStatus.NoMedia, QMediaPlayer.MediaStatus.InvalidMedia):
            self._video_scopes.reset()

    @Property(QObject, constant=True)
    def programOutput(self):
        return self._program_output

    @Property(str, notify=decoderStatusChanged)
    def decoderAccelerationLabel(self) -> str:
        return self._decoder_monitor.label

    @Property(str, notify=decoderStatusChanged)
    def decoderAccelerationDetail(self) -> str:
        return self._decoder_monitor.detail

    @Property(str, notify=decoderStatusChanged)
    def decoderAccelerationState(self) -> str:
        return self._decoder_monitor.state

    @Property(QObject, notify=previewChanged)
    def preview(self):
        return self._preview

    @Property(bool, notify=previewChanged)
    def composedActive(self):
        return bool(self._composed_path) and self._in_sequence() and self._preview_contains(self._seq_time)

    def _get_composed_quality(self) -> dict:
        if not self.composedActive:
            return {"active": False}
        meta = self._composed_meta or {}
        width = int(meta.get("width") or 0)
        height = int(meta.get("height") or 0)
        fps = float(meta.get("fps") or 0.0)
        divisor = int(meta.get("resolutionDivisor") or (self._preview.divisor if self._preview is not None else 1) or 1)
        high_quality = bool(meta.get(
            "highQualityPlayback",
            self._preview.highQualityPlayback if self._preview is not None else True,
        ))
        region_only = bool(meta.get(
            "regionOnly",
            self._preview.regionOnly if self._preview is not None else False,
        ))
        divisor_label = "Total" if divisor <= 1 else f"1/{divisor}"
        return {
            "active": True,
            "width": width,
            "height": height,
            "fps": fps,
            "divisor": divisor,
            "divisorLabel": divisor_label,
            "highQuality": high_quality,
            "qualityLabel": "Alta" if high_quality else "Rascunho",
            "regionOnly": region_only,
        }

    composedQuality = Property("QVariantMap", _get_composed_quality, notify=previewChanged)

    def _get_composed_quality_label(self) -> str:
        info = self._get_composed_quality()
        if not info.get("active") or int(info.get("width") or 0) <= 0 or int(info.get("height") or 0) <= 0:
            return ""
        scope = "In/Out · " if info.get("regionOnly") else ""
        return f"{scope}{info['width']}×{info['height']} · {info['divisorLabel']} · {info['qualityLabel']}"

    composedQualityLabel = Property(str, _get_composed_quality_label, notify=previewChanged)

    def _preview_output_time(self, seconds: float) -> float:
        return to_output_time(seconds, self._composed_meta.get('timeMap', [])) - float(self._composed_meta.get('outputStart') or 0)

    def _preview_contains(self, seconds: float) -> bool:
        if not self._composed_meta.get('regionOnly'):
            return True
        point = self._preview_output_time(seconds)
        return -1e-7 <= point <= float(self._composed_meta['outputEnd']) - float(self._composed_meta['outputStart']) + 1e-7

    def _preview_bounds(self) -> tuple[float, float]:
        if self._composed_meta.get('regionOnly'):
            return (self._timeline_time(0), self._timeline_time(
                float(self._composed_meta['outputEnd']) - float(self._composed_meta['outputStart'])))
        return (0.0, self._seq.duration if self._seq else 0.0)

    def bindSuite(self, suite) -> None:
        from desktop.controllers.preview_controller import PreviewController

        self._preview = PreviewController(suite, self)
        self._preview.invalidated.connect(self._invalidate_preview)
        self._preview.ready.connect(self._accept_preview)
        self._preview.changed.connect(self._preview_status_changed)
        self.previewChanged.emit()

    def _preview_status_changed(self) -> None:
        if self._preview.state in ("error", "canceled"):
            self._resume_preview = False
            self.playingChanged.emit()
        self.previewChanged.emit()

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self.cancelSourceFrameCue()
        if self._preview is not None:
            if project_id == self._preview._project_id:
                return
            self._program_output.close()
            self._program_output.clear()
            self._video_scopes.reset()
            self._resume_preview = False
            self.pauseSequence()
            self._seq = None
            self._seq_time = 0.0
            self._preview.setProjectId(project_id)
            self.sequenceChanged.emit()
            self.sequenceTimeChanged.emit()
            self.positionChanged.emit()
            self.durationChanged.emit()

    @Slot()
    def refreshPreview(self) -> None:
        if self._preview is not None:
            self._preview.refresh()

    def _managed_preview(self) -> bool:
        return self._preview is not None and self._preview.managed

    def _invalidate_preview(self) -> None:
        self._audio_meter.reset()
        self._video_scopes.reset()
        self._program_output.clear()
        self._composed_path = ""
        self._composed_meta = {}
        self._preroll = False
        self._frame_drop_counter.reset()
        self.playbackMetricsChanged.emit()
        if self._in_sequence():
            resume = self._resume_preview or self._seq_playing
            direction, rate_index, rate = (
                self._jkl_direction, self._jkl_rate_index, self._jkl_rate)
            if self._resume_preview or self._seq_playing:
                self._inside_preview_invalidation = True
                try:
                    self.pauseSequence()
                finally:
                    self._inside_preview_invalidation = False
                if direction:
                    self._jkl_direction = direction
                    self._jkl_rate_index = rate_index
                    self._jkl_rate = rate
                    self.transportChanged.emit()
            self._resume_preview = resume
            self.playingChanged.emit()
            self._pending = None
            self._active = None
            self._player.setSource(QUrl())
            sink = self._player.videoSink()
            if sink is not None:
                sink.setVideoFrame(QVideoFrame())
        self.previewChanged.emit()

    def _accept_preview(self, path: str, metadata: dict) -> None:
        self._composed_path, self._composed_meta = path, metadata
        self._frame_drop_counter.reset(float(metadata.get("fps") or 0))
        self.playbackMetricsChanged.emit()
        self.previewChanged.emit()
        if self._in_sequence():
            if self._resume_preview:
                self._resume_preview = False
                if self._jkl_direction:
                    self._begin_jkl_transport()
                else:
                    self.playSequence()
            else:
                self._show_frame(self._seq_time)

    def _timeline_time(self, seconds: float) -> float:
        seconds += float(self._composed_meta.get('outputStart') or 0)
        from editor_core.root_clock import timeline_time
        value=timeline_time(seconds,self._composed_meta.get('timeMap',[]))
        return self._seq.clamp(value) if self._seq else value

    def _paused_preview_target(self, seconds: float) -> tuple[int, int, int]:
        """CFR composto: seek dentro do quadro, identidade pelo PTS de inicio."""
        point = max(0.0, self._preview_output_time(seconds))
        clock = self._composed_meta.get("frameClock")
        if clock:
            rate = Fraction(clock["rate"])
            tb = Fraction(clock["timeBase"])
            ordinal = math.floor(Fraction(str(point)) * rate + tb * rate / 2)
            ordinal = min(ordinal, int(clock["frames"]) - 1)
            frame_time = round(Fraction(ordinal, 1) / rate / tb) * tb
            tolerance_us = max(1, math.ceil(tb * 500000))
        else:
            # Projetos/previews anteriores: mesmo formato CFR do renderer.
            rate = Fraction(f"{float(self._composed_meta.get('fps') or 25.0):.6f}")
            duration = float(self._composed_meta.get("duration") or 0.0)
            if duration > 0:
                point = min(point, max(0.0, duration - .001))
            ordinal = math.floor(Fraction(str(point)) * rate + Fraction(1, 1000000) * rate)
            frame_time = Fraction(ordinal, 1) / rate
            tolerance_us = max(1, min(1000, math.floor(100000 / float(rate))))
        # Qt busca em ms e pode escolher o quadro anterior na borda exata.
        # O playhead continua no tempo solicitado; so o decoder entra 1 ms.
        position = math.floor(frame_time * 1000) + 1
        target_us = round(frame_time * 1000000)
        # PTS pode ser arredondado pelo muxer; nunca aceitar quadro adjacente.
        return position, target_us, tolerance_us

    def _on_preview_frame(self, frame) -> None:
        if (self._in_sequence() and self._managed_preview()
                and self._composed_meta.get('regionOnly') and not self._preview_contains(self._seq_time)):
            return
        self._decoder_monitor.decoded_frame(frame)
        if self._source_cue is not None:
            if not frame.isValid() or frame.startTime() < 0:
                return
            cue = self._source_cue
            if abs(frame.startTime() - cue["target_us"]) > cue["tolerance_us"]:
                return
            generation = cue["generation"]
            decoded_pts = frame.startTime()
            QTimer.singleShot(0, self, lambda: self._finish_source_cue(generation, decoded_pts))
        if self._preroll and frame.isValid():
            # O decoder pode entregar um quadro da busca anterior depois de
            # setPosition(). Só encerrar o preroll quando chegar ao pedido
            # atual; o primeiro callback, sozinho, não prova que o seek acabou.
            _, target_us, tolerance_us = self._paused_preview_target(self._seq_time)
            if frame.startTime() < 0 or abs(frame.startTime() - target_us) > tolerance_us:
                return
            # A busca já ocorre pausada. Não alterar o transporte dentro
            # deste sinal: o VideoOutput ainda está recebendo o quadro.
            self._preroll = False
            self._apply_span_audio()
        self._program_output.present(frame, retain_last=self.composedActive)
        self._video_scopes.observe(frame)
        if frame.isValid():
            self._record_preview_frame(frame)

    def _record_preview_frame(self, frame) -> None:
        if (not self._in_sequence() or not self._seq_playing or not self._composed_path
                or self._jkl_direction < 0 or self._jkl_rate != 1.0):
            return
        fps = self._composed_meta.get("fps") or 0
        if self._frame_drop_counter.observe(frame.startTime(), fps):
            self.playbackMetricsChanged.emit()

    @Slot()
    def resetFrameDropMetrics(self) -> None:
        self._frame_drop_counter.reset(float(self._composed_meta.get("fps") or 0))
        self.playbackMetricsChanged.emit()

    @Slot(QObject)
    def attachVideoSink(self, sink: QObject | None) -> None:
        """Adota o sink do `VideoOutput` do QML (a prop QML e read-only).

        Sem saida de video conectada o audio toca no escuro; com o
        attach, o frame aparece no painel. Chamado no onCompleted do QML.
        """
        if sink is not None:
            self._video_scopes.reset()
            old = self._player.videoSink()
            if old is not None:
                old.videoFrameChanged.disconnect(self._on_preview_frame)
            self._player.setVideoSink(sink)
            sink.videoFrameChanged.connect(self._on_preview_frame)

    def bindAssetResolver(self, resolver: Callable[[str], str]) -> None:
        """Como sair de um `assetId` para um arquivo em disco.

        Injetado pelo `window.py` (usa o proxy 720p quando existe). Fora do
        Qt — nos testes — pode ser qualquer funcao.
        """
        self._resolver = resolver
        self._path_cache.clear()
        self._path_cache_ids = frozenset()

    # -- modo sequencia (a timeline) -----------------------------------
    def _in_sequence(self) -> bool:
        return self._mode == "sequence"

    def _set_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self.cancelSourceFrameCue()
        self._program_output.close()
        self._program_output.clear()
        self._video_scopes.reset()
        self._mode = mode
        self._reset_jkl_state()
        self._frame_drop_counter.reset(float(self._composed_meta.get("fps") or 0))
        self.playbackMetricsChanged.emit()
        self.modeChanged.emit()
        self.sourceChanged.emit()
        self.playingChanged.emit()
        self.positionChanged.emit()
        self.durationChanged.emit()
        self.previewChanged.emit()

    @Slot("QVariantList", float, float)
    @Slot("QVariantList", float, float, bool)
    def setSequence(self, tracks: list, duration: float = 0.0, fps: float = 30.0,
                    preserve_file: bool = False) -> None:
        """Recebe a timeline inteira (o mesmo dado que o QML desenha).

        Chamado a cada `timelineChanged`. Atualiza a sequência antes de
        consultar o cache; uma revisão nova suspende a reprodução até a
        composição atual ficar disponível, preservando o playhead.
        """
        file_context = None
        if preserve_file and self._mode == "file" and self._source:
            point, resume = self._pending if self._pending is not None else (self._position, self._playing)
            file_context = self._source, point, resume
        try:
            self._seq = Sequence.from_tracks(tracks or [], duration=duration, fps=fps)
        except Exception as exc:  # noqa: BLE001 - a UI nao pode morrer por isso
            self.errorOccurred.emit(f"Previa [{type(exc).__name__}]: {exc}"[:300])
            return
        self._seq_time = self._seq.clamp(self._seq_time)
        if self._reverse_clock_position is not None:
            self._reverse_clock_position = self._seq.clamp(self._reverse_clock_position)
        self.refreshPreview()
        # O resolvedor le o `project.json` para achar o proxy: guardar por
        # asset evita reler o projeto a cada troca de clipe na reproducao.
        ids = frozenset(clip.asset_id for clip in self._seq.clips)
        if ids != self._path_cache_ids:
            self._path_cache.clear()
            self._failed.clear()
            self._path_cache_ids = ids
        if not self._has_sequence_content():
            self._seq_time = 0.0
            self._active = None
            if self._mode == "sequence":
                self.pauseSequence()
        self.sequenceChanged.emit()
        self.sequenceTimeChanged.emit()
        self.positionChanged.emit()
        self.durationChanged.emit()
        if file_context is not None:
            self.reloadRelinkedFile(*file_context)
            return
        if self._has_sequence_content() and self._mode == "file":
            # Ha clipe na timeline e nada foi pedido na Biblioteca: a previa
            # e da timeline. Sem isto o usuario poe o clipe, aperta play e
            # ouve o silencio de um player sem fonte.
            self._set_mode("sequence")
            self._show_frame(self._seq_time)
        elif self._in_sequence() and self._composed_path:
            self._show_frame(self._seq_time)

    @Slot(result=bool)
    def playSequence(self) -> bool:
        self.cancelSourceFrameCue()
        if not self._has_sequence_content():
            self.errorOccurred.emit("A timeline esta vazia.")
            return False
        self._set_mode("sequence")
        self._reset_jkl_state()
        if self._preview is not None:
            self._preview.setPlaybackActive(True)
        if self._managed_preview() and not self._composed_path:
            self._resume_preview = True
            self._seq_playing = False
            self._tick.stop()
            self.playingChanged.emit()
            if self._preview.state in ("error", "canceled"):
                self._preview.retry()
            return True
        self._resume_preview = False
        begin, end = self._preview_bounds()
        if self._seq.at_end(self._seq_time) or not self._preview_contains(self._seq_time) or self._seq_time >= end - 1e-7:
            self._seq_time = begin
            self.positionChanged.emit()
        self._seq_playing = True
        self._frame_drop_counter.reset_baseline()
        self._clock.restart()
        self._tick.setInterval(TICK_MS)
        self._tick.start()
        self.playingChanged.emit()
        self._show_frame(self._seq_time, force_play=True)
        self._apply_transport_rate()
        self.sequenceTimeChanged.emit()
        return True

    def _reset_jkl_state(self) -> None:
        self._jkl_direction = 0
        self._jkl_rate_index = 0
        self._jkl_rate = 1.0
        self._reverse_clock_position = None
        if hasattr(self, "_tick"):
            self._tick.setInterval(TICK_MS)
        if hasattr(self, "transportChanged"):
            self.transportChanged.emit()

    def _start_jkl(self, direction: int, *, shuttle: bool = False) -> bool:
        if not self._has_sequence_content():
            self.errorOccurred.emit("A timeline esta vazia.")
            return False
        self._set_mode("sequence")
        if self._preview is not None:
            self._preview.setPlaybackActive(True)
        if self._jkl_direction == direction:
            self._jkl_rate_index = min(2, self._jkl_rate_index + 1)
        else:
            self._jkl_rate_index = 1 if shuttle else 0
        self._jkl_direction = direction
        self._jkl_rate = (1.0, 2.0, 4.0)[self._jkl_rate_index]
        self.transportChanged.emit()

        if self._managed_preview() and not self._composed_path:
            self._resume_preview = True
            self._seq_playing = False
            self._tick.stop()
            self._player.pause()
            self.playingChanged.emit()
            if self._preview.state in ("error", "canceled"):
                self._preview.retry()
            return True
        return self._begin_jkl_transport()

    def _begin_jkl_transport(self) -> bool:
        if self._seq is None or not self._jkl_direction:
            return False
        self._resume_preview = False
        begin, end = self._preview_bounds()
        if self._jkl_direction > 0 and (not self._preview_contains(self._seq_time) or self._seq_time >= end - 1e-7):
            self._seq_time = begin
            self.positionChanged.emit()
        elif self._jkl_direction < 0 and self._composed_meta.get('regionOnly') and (not self._preview_contains(self._seq_time) or self._seq_time <= begin):
            self._seq_time = self._timeline_time(max(0, float(self._composed_meta['outputEnd']) - float(self._composed_meta['outputStart']) - 1 / float(self._composed_meta['fps'])))
            self.positionChanged.emit()
        self._seq_playing = True
        self._frame_drop_counter.reset_baseline()
        self._reverse_clock_position = self._seq_time if self._jkl_direction < 0 else None
        self._clock.restart()
        if self._jkl_direction < 0:
            self._player.pause()
            fps = max(1.0, float(self._composed_meta.get("fps") or self._seq.fps))
            self._tick.setInterval(max(16, int(round(1000 / min(60.0, fps * self._jkl_rate)))))
        else:
            self._tick.setInterval(TICK_MS)
        self._tick.start()
        self.playingChanged.emit()
        self._show_frame(self._seq_time, force_play=self._jkl_direction > 0)
        self._apply_transport_rate()
        self._apply_span_audio()
        self.sequenceTimeChanged.emit()
        return True

    @Slot(result=bool)
    def jklReverse(self) -> bool:
        return self._start_jkl(-1)

    @Slot(result=bool)
    def jklForward(self) -> bool:
        return self._start_jkl(1)

    @Slot(result=bool)
    def shuttleReverse(self) -> bool:
        return self._start_jkl(-1, shuttle=True)

    @Slot(result=bool)
    def shuttleForward(self) -> bool:
        return self._start_jkl(1, shuttle=True)

    @Slot()
    def pauseSequence(self) -> None:
        self._resume_preview = False
        self._seq_playing = False
        self._reset_jkl_state()
        self._frame_drop_counter.reset_baseline()
        self._tick.stop()
        if self._pending is not None:
            self._pending = (self._pending[0], False)
        # Qt já parou em EndOfMedia. pause() nesse estado volta a abrir o
        # primeiro quadro, embora o playhead continue no fim da timeline.
        if not (self._managed_preview()
                and self._player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia):
            self._player.pause()
        self._apply_transport_rate()
        self._apply_span_audio()
        if self._preview is not None and not self._inside_preview_invalidation:
            self._preview.setPlaybackActive(False)
        self.playingChanged.emit()

    @Slot()
    def toggleSequence(self) -> None:
        if self._seq_playing or self._resume_preview:
            self.pauseSequence()
        else:
            self.playSequence()

    @Slot()
    def stopSequence(self) -> None:
        self._resume_preview = False
        self._seq_playing = False
        self._reset_jkl_state()
        self._frame_drop_counter.reset_baseline()
        self._tick.stop()
        self._player.stop()
        self._seq_time = 0.0
        self._active = None
        if self._preview is not None and not self._inside_preview_invalidation:
            self._preview.setPlaybackActive(False)
        self.playingChanged.emit()
        self.sequenceTimeChanged.emit()
        self.positionChanged.emit()
        self._show_frame(0.0)

    @Slot(float)
    def seekSequence(self, seconds: float) -> None:
        """Playhead do usuario -> ponto do arquivo. Anda com o dedo."""
        self._audio_meter.reset()
        self._video_scopes.reset()
        self.cancelSourceFrameCue()
        if self._seq is None:
            return
        self._set_mode("sequence")
        self._seq_time = self._seq.clamp(seconds)
        if self._jkl_direction < 0:
            self._reverse_clock_position = self._seq_time
        self._frame_drop_counter.reset_baseline()
        self._clock.restart()
        self._show_frame(self._seq_time)
        self.positionChanged.emit()
        self.sequenceTimeChanged.emit()

    @Slot(float, result=float)
    def frameAt(self, seconds: float) -> float:
        """Tempo alinhado ao frame do projeto (o QML nao faz conta, secao 12)."""
        if self._seq is None:
            return 0.0
        return quantize_time(self._seq.clamp(seconds), self._seq.fps)

    @Slot()
    def invalidatePaths(self) -> None:
        """Esquece os caminhos resolvidos (toggle de proxy, item 250).

        O resolvedor troca original<->proxy por baixo do player; sem limpar
        o cache, o clipe atual continuaria no arquivo antigo ate a proxima
        troca de clipe. Reposiciona o quadro atual no novo caminho.
        """
        self._path_cache.clear()
        self._failed.clear()
        if self._in_sequence() and self._seq is not None:
            self._active = None
            self._active_path = ""
            self._show_frame(self._seq_time)
            self.sequenceTimeChanged.emit()

    # -- file (Biblioteca) ---------------------------------------------
    @Slot(str, int, bool, result=bool)
    def reloadRelinkedFile(self, path: str, position: int, resume: bool) -> bool:
        """Recarga do arquivo religado no Fonte, mantendo busca e transporte."""
        local = str(path or "").strip()
        if not local or not Path(local).is_file():
            self._fail("Arquivo religado não encontrado.")
            return False
        self.cancelSourceFrameCue()
        self.pauseSequence()
        self._player.pause()
        self._active = None
        self._active_path = ""
        self._preroll = not resume
        self._set_mode("file")
        self._source = local
        self._pending = (max(0, int(position)), bool(resume))
        self._apply_span_audio()
        self._player.setPlaybackRate(1)
        self.sourceChanged.emit()
        self._player.setSource(QUrl())
        self._player.setSource(QUrl.fromLocalFile(local))
        return True

    @Slot(str, result=bool)
    def playFile(self, path: str) -> bool:
        """Troca a midia e da play. "" ou inexistente = erro, sem crash."""
        local = str(path or "").strip()
        if not local or not Path(local).is_file():
            self._fail("Arquivo de midia nao encontrado.")
            return False
        self.cancelSourceFrameCue()
        self.pauseSequence()
        self._pending = None
        self._preroll = False
        self._active = None
        self._apply_span_audio()
        self._set_mode("file")
        self._source = local
        self.sourceChanged.emit()
        # QUrl cru quebra drive Windows ("D:\..."); fromLocalFile e obrigatorio.
        self._player.setSource(QUrl.fromLocalFile(local))
        self._player.play()
        return True

    @Slot()
    def play(self) -> None:
        self.cancelSourceFrameCue()
        if self._in_sequence():
            self.playSequence()
        elif self._source:
            self._player.play()

    @Slot()
    def pause(self) -> None:
        self.cancelSourceFrameCue()
        if self._in_sequence():
            self.pauseSequence()
        else:
            self._player.pause()

    @Slot()
    def toggle(self) -> None:
        self.cancelSourceFrameCue()
        if self._in_sequence():
            self.toggleSequence()
        elif self._playing:
            self._player.pause()
        elif self._source:
            self._player.play()

    @Slot()
    def stop(self) -> None:
        self.cancelSourceFrameCue()
        if self._in_sequence():
            self.stopSequence()
        else:
            self._player.stop()

    @Slot(int)
    def seek(self, ms: int) -> None:
        self._audio_meter.reset()
        self._video_scopes.reset()
        self.cancelSourceFrameCue()
        if self._in_sequence():
            self.seekSequence(int(ms) / 1000.0)
        elif self._duration > 0:
            self._player.setPosition(max(0, min(int(ms), self._duration)))

    @Slot(float)
    def setVolume(self, level: float) -> None:
        self._master_volume = max(0.0, min(1.0, float(level)))
        self._apply_span_audio()
        self.volumeChanged.emit()

    @Slot(bool)
    def setMuted(self, muted: bool) -> None:
        self._user_muted = bool(muted)
        self._apply_span_audio()
        self.mutedChanged.emit()

    @Slot(result="QVariantMap")
    def mpvInfo(self) -> dict:
        """Sonda libmpv p/ futuro player da timeline (Settings -> Sistema)."""
        from engines.player.mpv_bridge import probe_mpv

        return probe_mpv()

    # -- motor da sequencia ---------------------------------------------
    def _clip_at(self, time: float) -> Optional[SequenceClip]:
        """O clipe que deve tocar agora, ja sem os que nao abriram.

        Um arquivo que nunca carrega vira vazio: e a unica forma de a previa
        nao ficar presa tentando abrir a mesma fonte para sempre.
        """
        if self._seq is None:
            return None
        clip = self._seq.playable_at(time)
        if clip is not None and clip.clip_id in self._failed:
            return None
        return clip

    def _on_tick(self) -> None:
        if not self._seq_playing or self._seq is None:
            return
        if self._jkl_direction < 0:
            elapsed = max(0.0, self._clock.restart() / 1000.0)
            self._advance_reverse(elapsed)
            return
        if self._managed_preview():
            if self._composed_path:
                self._set_seq_time(self._timeline_time(self._player.position() / 1000.0))
            return
        clip = self._clip_at(self._seq_time)
        if clip is None:
            # Vazio de verdade: nao ha decodificador para consultar, entao o
            # tempo anda no relogio de parede.
            elapsed = self._clock.restart() / 1000.0
            self._set_seq_time(self._seq_time + max(0.0, elapsed) * self._jkl_rate)
        elif self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            # O decodificador e o relogio: imagem e som saem do mesmo ponto.
            self._loading_since = 0.0
            current = clip.timeline_at(self._player.position() / 1000.0)
            if current > self._seq_time:
                self._set_seq_time(current)
        else:
            # Fonte carregando/trocando: o playhead ESPERA. Se andasse aqui,
            # fugiria do video e a barra chegaria no fim antes da imagem.
            self._loading_since += max(0.0, self._clock.restart() / 1000.0)
            if self._loading_since >= CARGA_MAXIMA_S:
                self._loading_since = 0.0
                self._failed.add(clip.clip_id)
                self.errorOccurred.emit(
                    "Midia demorou para carregar; seguindo sem ela."
                )
        if self._seq.at_end(self._seq_time):
            self._seq_time = self._seq.duration
            self.pauseSequence()
            self.sequenceTimeChanged.emit()
            return
        self._sync_active()

    def _set_seq_time(self, seconds: float) -> None:
        value = max(0.0, min(float(seconds), self._seq.duration if self._seq else 0.0))
        if abs(value - self._seq_time) < 1e-6:
            return
        self._seq_time = value
        self.positionChanged.emit()
        self.sequenceTimeChanged.emit()

    def _advance_reverse(self, elapsed: float) -> None:
        if not self._seq_playing or self._jkl_direction >= 0 or self._seq is None:
            return
        fps = max(1.0, float(self._composed_meta.get("fps") or self._seq.fps))
        current = self._seq_time
        # Keep sub-frame time across ticks. Feeding the floored display time
        # back into the clock subtracts up to an extra frame on every tick.
        position = current if self._reverse_clock_position is None else self._reverse_clock_position
        begin, _ = self._preview_bounds()
        self._reverse_clock_position = max(begin, self._seq.clamp(position - max(0.0, float(elapsed)) * self._jkl_rate))
        if self._composed_meta.get('regionOnly'):
            local = max(0, self._preview_output_time(self._reverse_clock_position))
            target = self._timeline_time(math.floor(local * fps + 1e-7) / fps)
        else:
            target = self._seq.clamp(quantize_time(self._reverse_clock_position, fps))
        if target < current:
            self._seq_time = target
            self.positionChanged.emit()
            self.sequenceTimeChanged.emit()
            self._show_frame(target)
        if self._seq_time <= begin + 1e-7:
            self.pauseSequence()

    def _sync_active(self) -> None:
        """Carrega a fonte do clipe que passou a valer (ou para no vazio)."""
        if self._seq is None:
            return
        clip = self._clip_at(self._seq_time)
        if clip is None:
            if self._active is not None:
                # Vazio: para o decodificador e deixa o relogio correr.
                self._player.pause()
                self._active = None
                self._active_path = ""
                self._clock.restart()
            return
        if self._active is not None and clip.clip_id == self._active.clip_id:
            return
        self._open(clip, self._seq_time)

    def _show_frame(self, seconds: float, *, force_play: bool = False) -> None:
        """Posiciona a imagem no instante pedido, tocando ou parado."""
        if self._seq is None:
            return
        if self._managed_preview():
            if not self._composed_path:
                return
            if self._composed_meta.get('regionOnly'):
                self.previewChanged.emit()
                if not self._preview_contains(seconds):
                    if self._seq_playing:
                        self.pauseSequence()
                    self._pending = None
                    self._preroll = False
                    self._player.setSource(QUrl())
                    self._program_output.clear()
                    self._video_scopes.reset()
                    self._audio_meter.reset()
                    return
            position = max(0, int(round(self._preview_output_time(seconds) * 1000)))
            play = (force_play or self._seq_playing) and self._jkl_direction >= 0
            if not play:
                position, _, _ = self._paused_preview_target(seconds)
            self._active = None
            self._preroll = not play
            self._player.setPlaybackRate(self._safe_rate(
                self._jkl_rate if self._jkl_direction > 0 else 1.0))
            self._apply_span_audio()
            source_url = QUrl.fromLocalFile(self._composed_path)
            if self._player.source() != source_url:
                self._pending = (position, play)
                self._player.setSource(source_url)
            elif self._pending is not None:
                self._pending = (position, play)
            else:
                if not play:
                    self._player.pause()
                self._player.setPosition(position)
                if play:
                    self._player.play()
            return
        clip = self._clip_at(seconds)
        if clip is None:
            self._player.pause()
            self._active = None
            self._active_path = ""
            return
        self._open(clip, seconds, force_play=force_play)

    def _open(self, clip: SequenceClip, seconds: float, *, force_play: bool = False) -> None:
        path = self._resolve(clip.asset_id)
        if not path:
            self.errorOccurred.emit(f"Arquivo do clipe {clip.clip_id} nao encontrado.")
            self._active = None
            return
        position_ms = max(0, int(round(clip.source_at(seconds) * 1000.0)))
        play = (force_play or self._seq_playing) and self._jkl_direction >= 0

        emenda = (
            self._active is not None
            and path == self._active_path
            and abs(clip.source_start - self._active.source_end) < CONTIGUIDADE_S
        )
        if emenda and self._player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            # Mesmo arquivo, origem emendada: o decodificador continua de
            # onde esta. Recarregar aqui daria um engasgo em cada corte.
            self._active = clip
            self._apply_span_audio(clip)
            self._apply_transport_rate()
            return

        self._active = clip
        self._active_path = path
        source_url = QUrl.fromLocalFile(path)
        if self._player.source() != source_url:
            self._pending = (position_ms, play)
            self._player.setSource(source_url)
        elif self._pending is not None:
            self._pending = (position_ms, play)
        else:
            self._player.setPosition(position_ms)
            if play:
                self._player.play()
        self._apply_span_audio(clip)
        self._apply_transport_rate()

    def _apply_pending(self) -> None:
        if self._pending is None:
            return
        if (self._mode == "file" or self._managed_preview()) and self._player.mediaStatus() not in (
                QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            # LoadedMedia antigo pode chegar depois de trocar o URL. Preserve
            # a busca até o arquivo atual carregar, inclusive na religação.
            return
        if self._source_cue is not None:
            expected = QUrl.fromLocalFile(self._source_cue["result"]["sourcePath"])
            if self._player.source() != expected or self._player.mediaStatus() not in (
                    QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
                # Callback LoadedMedia de uma midia anterior pode estar
                # enfileirado. Guardar o pedido ate a fonte atual carregar.
                return
        position_ms, play = self._pending
        self._pending = None
        if (self._preroll or self._source_cue is not None) and not play:
            self._player.pause()
        self._player.setPosition(position_ms)
        if play:
            self._player.play()

    def _apply_span_audio(self, clip: Optional[SequenceClip] = None) -> None:
        """Volume do clipe: o do slider multiplica o do clipe.

        Silenciar e a UNIAO de duas vontades: o botao do usuario e o clipe
        (mudo, volume zero, ou video com o audio desvinculado). O usuario
        nunca perde o controle por causa do clipe.
        """
        active = clip if clip is not None else self._active
        level = self._master_volume
        if active is not None:
            level *= max(0.0, min(2.0, active.volume))
        self._audio.setVolume(max(0.0, min(1.0, level)))
        sem_som = active is not None and not active.has_audio
        self._audio.setMuted(bool(self._user_muted) or sem_som)
        if self._preroll or self._jkl_direction < 0:
            self._audio.setMuted(True)

    def _apply_transport_rate(self) -> None:
        clip_speed = 1.0
        if not self._managed_preview() and self._active is not None:
            clip_speed = self._active.speed
        shuttle_rate = self._jkl_rate if self._jkl_direction > 0 else 1.0
        requested = clip_speed * shuttle_rate
        if self._jkl_direction > 0 and 0.1 <= clip_speed <= 4.0:
            requested = min(4.0, requested)
        self._player.setPlaybackRate(self._safe_rate(requested))

    def _safe_rate(self, speed: float) -> float:
        """`setPlaybackRate` do Qt so aceita uma faixa estreita."""
        rate = float(speed or 1.0)
        if 0.1 <= rate <= 4.0:
            return rate
        return 1.0

    def _resolve(self, asset_id: str) -> str:
        if not asset_id:
            return ""
        cached = self._path_cache.get(asset_id)
        if cached is not None:
            return cached
        if self._resolver is None:
            return ""
        try:
            path = str(self._resolver(asset_id) or "")
        except Exception as exc:  # noqa: BLE001
            self.errorOccurred.emit(f"Midia [{type(exc).__name__}]: {exc}"[:300])
            return ""
        if path:
            self._path_cache[asset_id] = path
        return path

    # -- eventos internos ------------------------------------------------
    def _on_state_changed(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if playing != self._playing:
            self._playing = playing
            self.playingChanged.emit()

    def _on_position_changed(self, ms: int) -> None:
        if self._in_sequence():
            # No modo sequencia quem publica a posicao e o tick, em tempo de
            # timeline — nao em tempo do arquivo.
            return
        self._position = int(ms)
        self.positionChanged.emit()

    def _on_duration_changed(self, ms: int) -> None:
        self._duration = int(ms)
        self.durationChanged.emit()

    def _on_status_changed(self, status) -> None:
        if status in (
            QMediaPlayer.MediaStatus.LoadingMedia,
            QMediaPlayer.MediaStatus.NoMedia,
        ):
            self._decoder_monitor.reset()
        elif status == QMediaPlayer.MediaStatus.LoadedMedia:
            self.mediaLoaded.emit()
            # Deixar o backend concluir LoadedMedia antes de pausar/buscar.
            # Alterar o transporte dentro do sinal pode perder a primeira
            # busca pausada, mesmo com posição e estado aparentemente certos.
            QTimer.singleShot(0, self, self._apply_pending)
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._fail("Midia invalida ou sem decodificador.")
        elif status == QMediaPlayer.MediaStatus.EndOfMedia and self._in_sequence() and self._seq is not None:
            # Fim normal não é timeout de carga. O último frame pode vir
            # antes da duração nominal; avançar ao limite sem inventar erro.
            if self._managed_preview():
                self._set_seq_time(self._preview_bounds()[1])
                self.pauseSequence()
            elif self._active is not None:
                self._set_seq_time(self._active.end)
                if self._seq.at_end(self._seq_time):
                    self.pauseSequence()
                else:
                    self._sync_active()

    def _on_player_error(self, _error, error_string: str = "") -> None:
        message = error_string or self._player.errorString()
        if message:
            self.cancelSourceFrameCue()
            if self._in_sequence() and self._managed_preview():
                self.pauseSequence()
            self._fail(message)

    def _fail(self, message: str) -> None:
        self.errorOccurred.emit(str(message)[:300])

    @Property(bool, notify=sourceFrameCueChanged)
    def sourceFrameCueBusy(self):
        return self._source_cue is not None

    def bindSourceFrameValidator(self, validator):
        self._source_frame_validator = validator

    @Slot("QVariantMap", result=bool)
    def cueSourceFrame(self, result):
        """Busca pausada; so confirma ao receber o PTS observado solicitado."""
        try:
            if self._source_frame_validator is not None and not self._source_frame_validator(result):
                raise ValueError("A timeline mudou depois da consulta da fonte.")
            path = Path(str(result["sourcePath"])).resolve(strict=True)
            fingerprint = _fingerprint(path)
            if tuple(result["sourceFingerprint"]) != tuple(str(v) for v in fingerprint):
                raise ValueError("A fonte mudou depois da consulta.")
            point = Fraction(str(result["sourcePts"]))
            tb = Fraction(str(result["sourceTimeBase"]))
            if point < 0 or tb <= 0:
                raise ValueError("Timestamp da fonte invalido.")
            target_us = round(point * 1000000)
            # Qt pode escolher o quadro anterior na borda inclusiva da
            # busca em ms. Pedir o primeiro ms DENTRO do quadro observado.
            seek_ms = math.floor(point * 1000) + 1
            following = result.get("nextSourcePts")
            if following and Fraction(seek_ms, 1000) >= Fraction(str(following)):
                raise ValueError("A busca em milissegundos nao distingue esse quadro da fonte.")
        except (KeyError, ValueError, OSError, ZeroDivisionError) as exc:
            self._fail(f"Quadro da fonte: {exc}"[:300])
            return False
        self.cancelSourceFrameCue()
        self.pauseSequence()
        self._player.pause()
        self._set_mode("file")
        self._preroll = False
        self._active = None
        self._source = str(path)
        self.sourceChanged.emit()
        self._source_cue_generation += 1
        self._source_cue = {"generation": self._source_cue_generation, "result": dict(result),
                            "target_us": target_us, "tolerance_us": max(1, math.ceil(float(tb) * 500000))}
        self._source_cue_timer.start()
        self.sourceFrameCueChanged.emit()
        self._audio.setMuted(True)
        self._player.setPlaybackRate(1)
        self._pending = (max(0, seek_ms), False)
        # Recarga intencional: o URL pode ser o mesmo com outro arquivo.
        self._player.setSource(QUrl())
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        return True

    @Slot()
    def cancelSourceFrameCue(self):
        if self._source_cue is None:
            return
        self._source_cue_generation += 1
        self._source_cue = None
        self._pending = None
        self._source_cue_timer.stop()
        self._apply_span_audio()
        self.sourceFrameCueChanged.emit()

    def _finish_source_cue(self, generation, decoded_pts):
        cue = self._source_cue
        if cue is None or cue["generation"] != generation:
            return
        frame = self._player.videoSink().videoFrame()
        if not frame.isValid() or abs(frame.startTime() - cue["target_us"]) > cue["tolerance_us"]:
            return
        result = cue["result"]
        try:
            if self._source_frame_validator is not None and not self._source_frame_validator(result):
                raise ValueError("A timeline mudou antes de confirmar o quadro.")
            if tuple(str(v) for v in _fingerprint(Path(result["sourcePath"]).resolve(strict=True))) != tuple(result["sourceFingerprint"]):
                raise ValueError("A fonte mudou antes de exibir o quadro.")
        except (OSError, ValueError) as exc:
            self.cancelSourceFrameCue()
            self._fail(f"Quadro da fonte: {exc}"[:300])
            return
        self._source_cue = None
        self._source_cue_timer.stop()
        self._player.pause()
        self._apply_span_audio()
        self.sourceFrameCueChanged.emit()
        # Receber o quadro do decoder nao confirma a apresentacao pelo monitor.
        self.sourceFrameReady.emit({**result, "decodedPtsUs": decoded_pts, "decodedFrameVerified": True})

    @Slot()
    def _source_cue_timeout(self):
        self.cancelSourceFrameCue()
        self._fail("O decoder nao confirmou o quadro solicitado da fonte.")
