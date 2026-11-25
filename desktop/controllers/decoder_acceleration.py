"""Observa a escolha real do decoder de vídeo feita pelo backend FFmpeg do Qt.

O Qt não expõe o decoder ativo em QMediaPlayer. Seu backend FFmpeg publica a
escolha em uma categoria de diagnóstico; quando ela não existe ou não informa
o formato escolhido, o estado permanece explicitamente não confirmado.
"""

from __future__ import annotations

import os
import re
import sys
import weakref

from app.logging_setup import get_logger

from shiboken6 import isValid

from PySide6.QtCore import (
    QObject,
    QLoggingCategory,
    QTimer,
    QtMsgType,
    Signal,
    qFormatLogMessage,
    qInstallMessageHandler,
)

_CATEGORY = "qt.multimedia.ffmpeg.hwaccel"
_INSTALLED = False
_PREVIOUS_HANDLER = None
_MONITORS: weakref.WeakSet[DecoderAccelerationMonitor]
_MONITORS = weakref.WeakSet()
# Qt's hwaccel log carries no QMediaPlayer identity. Keep every video surface
# registered; only an unambiguous single source can own a diagnostic decision.
_PLAYERS: dict[int, QObject] = {}
_SCOPE_GENERATION = 0
_ACTIVE_PLAYERS = ()


def _active_players():
    return _ACTIVE_PLAYERS


def _scope_changed(*_args):
    global _SCOPE_GENERATION, _ACTIVE_PLAYERS
    _SCOPE_GENERATION += 1
    _ACTIVE_PLAYERS = tuple(player for player in tuple(_PLAYERS.values())
                            if isValid(player) and not player.source().isEmpty())
    ambiguous = len(_ACTIVE_PLAYERS) > 1
    for monitor in tuple(_MONITORS):
        if isValid(monitor):
            monitor._ambiguous = ambiguous
            monitor.reset()


def observe_player(player: QObject) -> None:
    key = id(player)
    if key in _PLAYERS:
        return
    _PLAYERS[key] = player
    player.sourceChanged.connect(_scope_changed)
    def removed(*_args):
        _PLAYERS.pop(key, None)
        _scope_changed()
    player.destroyed.connect(removed)
    _scope_changed()


def _deliver(monitor, epoch, generation, message):
    if generation == _SCOPE_GENERATION:
        monitor.consume_if_current(epoch, message)



def _message_handler(mode, context, message: str) -> None:
    """Captura apenas decisões do decoder e preserva os demais logs Qt."""
    category = str(context.category or "")
    if category == _CATEGORY and mode == QtMsgType.QtDebugMsg:
        active = _active_players()
        generation = _SCOPE_GENERATION
        for monitor in tuple(_MONITORS):
            # WeakSet acompanha o wrapper Python, não a vida do QObject C++.
            # A janela pode ter destruído o parent antes de o wrapper sair.
            if not isValid(monitor):
                _MONITORS.discard(monitor)
                continue
            owner = monitor._player_ref() if monitor._player_ref else None
            attributable = (len(active) == 1 and owner is active[0]) or (not _PLAYERS and owner is None)
            if attributable and monitor.accepts(message):
                epoch = monitor.epoch
                try:
                    QTimer.singleShot(
                        0,
                        monitor,
                        lambda text=message, target=monitor, gen=epoch, scope=generation:
                            _deliver(target, gen, scope, text),
                    )
                except RuntimeError:
                    # Destruição pode correr entre a checagem e o agendamento
                    # vindo da thread do decoder. Diagnóstico não trava mídia.
                    _MONITORS.discard(monitor)
        return

    if _PREVIOUS_HANDLER is not None:
        try:
            _PREVIOUS_HANDLER(mode, context, message)
            return
        except Exception:  # noqa: BLE001 - o logger nunca pode derrubar o app
            pass
    formatted = qFormatLogMessage(mode, context, message)
    # PyInstaller windowed deixa stdout/stderr como None. Uma mensagem do
    # Qt durante QMediaPlayer.__init__ não pode impedir a janela de abrir.
    stream = sys.stderr
    if stream is not None:
        try:
            stream.write(formatted + "\n")
            stream.flush()
            return
        except (OSError, ValueError):
            # Stream encerrado/desconectado: preservar o diagnóstico em disco.
            pass
    levels = {
        QtMsgType.QtDebugMsg: 10,
        QtMsgType.QtInfoMsg: 20,
        QtMsgType.QtWarningMsg: 30,
        QtMsgType.QtCriticalMsg: 40,
        QtMsgType.QtFatalMsg: 50,
    }
    get_logger("pvs").log(levels.get(mode, 30), "Qt: %s", formatted)


def _install() -> None:
    global _INSTALLED, _PREVIOUS_HANDLER
    if _INSTALLED:
        return
    # Uma nova instância de QLoggingCategory não altera a instância estática
    # privada do plugin. Reaplicar as regras do ambiente mais a regra exata
    # habilita a categoria do backend sem descartar filtros já configurados.
    existing_rules = os.environ.get("QT_LOGGING_RULES", "").replace(";", "\n")
    rules = f"{existing_rules.rstrip()}\n{_CATEGORY}.debug=true".lstrip()
    QLoggingCategory.setFilterRules(rules)
    _PREVIOUS_HANDLER = qInstallMessageHandler(_message_handler)
    _INSTALLED = True


class DecoderAccelerationMonitor(QObject):
    """Best-effort, per-player decode status backed by Qt FFmpeg diagnostics."""

    changed = Signal()

    _POTENTIAL_CODEC = re.compile(
        r'Found potential codec\s+"([^"]+)"\s+for hw accel\s+(\d+)'
    )
    _HW_CONTEXT = re.compile(r"Checking HW context:\s*([a-z0-9_]+)", re.I)
    _SELECTED_HARDWARE = re.compile(r"Selected format\s+\S+\s+for hw\s+(\d+)")
    _SELECTED_SOFTWARE = re.compile(
        r"Selected format with (?:no )?conversion\s+\S+"
    )

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._player_ref = None
        self._ambiguous = False
        self._software_reason = ""
        self._decoded_frame_seen = False
        self._epoch = 0
        self._state = "unknown"
        self._backend = ""
        self._codec = ""
        self._pending_hw_id = ""
        self._backend_by_hw_id: dict[str, str] = {}
        _install()
        _MONITORS.add(self)
        reference = weakref.ref(self)
        self.destroyed.connect(lambda: _unregister(reference))

    def attach_player(self, player: QObject) -> None:
        self._player_ref = weakref.ref(player)
        observe_player(player)

    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def state(self) -> str:
        return self._state

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def label(self) -> str:
        if self._state == "hardware":
            return f"Decode: HW ({self._backend.upper()})"
        if self._state == "software":
            return "Decode: software"
        return "Decode: auto"

    @property
    def detail(self) -> str:
        if self._state == "hardware":
            return (
                f"Qt FFmpeg confirmou decode por hardware ({self._backend.upper()})"
                + (f" para {self._codec.upper()}." if self._codec else ".")
                + " A aceleração de exportação é independente."
            )
        if self._state == "software":
            return self._software_reason + (
                "Qt FFmpeg confirmou decode por software para esta mídia; "
                "a reprodução segue pelo caminho de CPU. A aceleração de exportação "
                "é independente."
            )
        if self._ambiguous:
            return ("Há vários players com mídia aberta. O diagnóstico global do Qt não "
                    "identifica qual deles escolheu o decoder; aceleração deste player "
                    "não confirmada. A reprodução continua normalmente.")
        return (
            "O backend ainda não confirmou o caminho de decode. GPU detectada ou "
            "NVENC de exportação não comprovam aceleração da prévia."
        )

    @classmethod
    def accepts(cls, message: str) -> bool:
        return (
            "Found potential codec" in message
            or "Checking HW context:" in message
            or "Selected format" in message
            or "No hw acceleration found for codec id" in message
        )

    def reset(self) -> None:
        self._epoch += 1
        self._software_reason = ""
        self._decoded_frame_seen = False
        self._state = "unknown"
        self._backend = ""
        self._codec = ""
        self._pending_hw_id = ""
        self._backend_by_hw_id.clear()
        self.changed.emit()

    def decoded_frame(self, frame) -> None:
        if frame.isValid():
            self._decoded_frame_seen = True
            if self._software_reason and self._state == "unknown":
                self._set_state("software", "")

    def consume_if_current(self, epoch: int, message: str) -> None:
        if epoch == self._epoch:
            self._consume(message)

    def _consume(self, message: str) -> None:
        if "No hw acceleration found for codec id" in message:
            self._software_reason = "O backend não encontrou aceleração compatível para esta mídia. "
            if self._decoded_frame_seen:
                self._set_state("software", "")
            return
        codec = self._POTENTIAL_CODEC.search(message)
        if codec:
            self._codec, self._pending_hw_id = codec.groups()
            return

        context = self._HW_CONTEXT.search(message)
        if context and self._pending_hw_id:
            self._backend_by_hw_id[self._pending_hw_id] = context.group(1).lower()
            return

        hardware = self._SELECTED_HARDWARE.search(message)
        if hardware:
            backend = self._backend_by_hw_id.get(hardware.group(1), "")
            if backend and self._codec:
                self._set_state("hardware", backend)
            return

        if self._SELECTED_SOFTWARE.search(message):
            self._set_state("software", "")

    def _set_state(self, state: str, backend: str) -> None:
        if self._state == state and self._backend == backend:
            return
        self._state = state
        self._backend = backend
        self.changed.emit()


def _unregister(reference: weakref.ReferenceType) -> None:
    monitor = reference()
    if monitor is not None:
        _MONITORS.discard(monitor)
