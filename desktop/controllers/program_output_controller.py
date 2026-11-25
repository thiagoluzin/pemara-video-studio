"""Saída limpa do Programa: mesmos quadros, decoder e áudio do monitor interno."""

from __future__ import annotations

from PySide6.QtCore import QObject, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QVideoFrame, QVideoSink


class ProgramOutputController(QObject):
    changed = Signal()
    focusedChanged = Signal()
    closed = Signal()
    errorOccurred = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._screens = []
        self._selected_name = ""
        self._target_name = ""
        self._active = False
        self._focused = False
        self._sink: QVideoSink | None = None
        self._last_frame = QVideoFrame()
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.screenAdded.connect(self.refreshScreens)
            app.screenRemoved.connect(self._screen_removed)
        self.refreshScreens()

    @Property("QVariantList", notify=changed)
    def screens(self) -> list:
        return [{"name": s.name(), "label": f"{i + 1} · {s.name()} · "
                 f"{s.geometry().width()}×{s.geometry().height()}"}
                for i, s in enumerate(self._screens)]

    @Property(int, notify=changed)
    def selectedIndex(self) -> int:
        return next((i for i, s in enumerate(self._screens)
                     if s.name() == self._selected_name), -1)

    @Property(int, notify=changed)
    def screenIndex(self) -> int:
        return next((i for i, s in enumerate(self._screens)
                     if s.name() == self._target_name), -1)

    @Property("QVariantMap", notify=changed)
    def screenGeometry(self) -> dict:
        index = self.screenIndex
        if index < 0:
            return {}
        rect = self._screens[index].geometry()
        return {"x": rect.x(), "y": rect.y(), "width": rect.width(), "height": rect.height()}

    @Property(bool, notify=changed)
    def active(self) -> bool:
        return self._active

    @Property(bool, notify=focusedChanged)
    def focused(self) -> bool:
        return self._focused

    @Slot(bool)
    def setFocused(self, focused: bool) -> None:
        focused = bool(focused and self._active)
        if focused != self._focused:
            self._focused = focused
            self.focusedChanged.emit()

    @Slot()
    def refreshScreens(self) -> None:
        app = QGuiApplication.instance()
        self._screens = list(app.screens()) if isinstance(app, QGuiApplication) else []
        names = [s.name() for s in self._screens]
        if self._selected_name not in names:
            self._selected_name = names[min(1, len(names) - 1)] if names else ""
        self.changed.emit()

    def _screen_removed(self, screen) -> None:
        removed_name = screen.name() if screen is not None else ""
        if self._active and removed_name == self._target_name:
            self.close()
            self.errorOccurred.emit("Tela de saída desconectada; continue pelo monitor Programa.")
        app = QGuiApplication.instance()
        live_screens = list(app.screens()) if isinstance(app, QGuiApplication) else []
        if any(s not in live_screens for s in self._screens):
            self._screens = [s for s in self._screens if s is not screen and s.name() != removed_name]
        else:
            self._screens = [s for s in live_screens if s is not screen and s.name() != removed_name]
        names = [s.name() for s in self._screens]
        if self._selected_name == removed_name or self._selected_name not in names:
            self._selected_name = names[min(1, len(names) - 1)] if names else ""
        self.changed.emit()

    @Slot(int, result=bool)
    def selectScreen(self, index: int) -> bool:
        if not 0 <= index < len(self._screens):
            return False
        self._selected_name = self._screens[index].name()
        if self._active:
            self._target_name = self._selected_name
            if self._sink is not None:
                self._sink.setVideoFrame(self._last_frame)
        self.changed.emit()
        return True

    @Slot(str, result=bool)
    def toggleScreenName(self, name: str) -> bool:
        if self._active and self._target_name == name:
            self.close()
            return True
        return self._open(name)

    @Slot(result=bool)
    def toggleSelected(self) -> bool:
        return self.toggleScreenName(self._selected_name)

    def _open(self, name: str) -> bool:
        if not any(s.name() == name for s in self._screens):
            self.errorOccurred.emit("A tela escolhida não está disponível.")
            return False
        self._target_name = name
        self._active = True
        if self._sink is not None:
            self._sink.setVideoFrame(self._last_frame)
        self.changed.emit()
        return True

    @Slot()
    def close(self) -> None:
        if not self._active:
            return
        self._active = False
        self.setFocused(False)
        if self._sink is not None:
            self._sink.setVideoFrame(QVideoFrame())
        self.changed.emit()
        self.closed.emit()

    @Slot(QObject)
    def attachSink(self, sink: QObject | None) -> None:
        # Não ligar o QMediaPlayer a este sink: a saída recebe os quadros já
        # decodificados. Assim nenhum player/áudio adicional é criado.
        next_sink = sink if isinstance(sink, QVideoSink) else None
        if self._sink is not next_sink:
            if self._sink is not None:
                self._sink.destroyed.disconnect(self._sink_destroyed)
                self._sink.setVideoFrame(QVideoFrame())
            self._sink = next_sink
            if self._sink is not None:
                self._sink.destroyed.connect(self._sink_destroyed)
        if self._sink is not None and self._active:
            self._sink.setVideoFrame(self._last_frame)

    @Slot()
    def _sink_destroyed(self) -> None:
        # A janela QML pode ser destruída antes do controller. Não reter o
        # wrapper Python de um QVideoSink cujo objeto C++ já foi liberado.
        self._sink = None

    def present(self, frame: QVideoFrame, *, retain_last: bool = False) -> None:
        if frame.isValid():
            self._last_frame = QVideoFrame(frame)
        elif retain_last:
            return
        else:
            self._last_frame = QVideoFrame()
        if self._active and self._sink is not None:
            self._sink.setVideoFrame(self._last_frame)

    def clear(self) -> None:
        self._last_frame = QVideoFrame()
        if self._sink is not None:
            self._sink.setVideoFrame(QVideoFrame())
