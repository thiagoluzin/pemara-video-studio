"""AudioController — motor de audio na interface (FASE 18, secao 64).

FFmpeg pesado roda em worker thread (secao 69); a UI so recebe listas.
Trocar a variante usa o mesmo clipe e o histórico compartilhado da timeline.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot
import threading

from editor_core.edit_commands import EditCommandManager, ReplaceClipAudioVariantCommand
from copilot.task_groups import get_history


class AudioController(QObject):
    """Ponte QML <-> AssetsMixin(audio) para o Inspector."""

    analysisChanged = Signal()
    errorOccurred = Signal(str)
    processStarted = Signal()
    processFinished = Signal(bool)  # ok
    _analysisReady = Signal(int, object)
    _analysisFailed = Signal(int, str)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._commands = EditCommandManager(suite, get_history(suite))
        self._analysis: dict = {}
        self._analysis_request = 0
        self._analysisReady.connect(self._accept_analysis)
        self._analysisFailed.connect(self._fail_analysis)

    def _get_analysis(self) -> dict:
        return self._analysis

    analysis = Property("QVariantMap", _get_analysis, notify=analysisChanged)

    @Slot(str, str, result=bool)
    @Slot(str, str, int, result=bool)
    def analyzeAsset(self, project_id: str, asset_id: str, audio_stream: int = 0) -> bool:
        """Silencios + loudness em worker thread (secao 69)."""
        self._analysis_request += 1
        request = self._analysis_request
        self._analysis = {}
        self.analysisChanged.emit()
        if not project_id or not asset_id:
            self.errorOccurred.emit("Projeto e asset sao obrigatorios.")
            return False
        if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
            self.errorOccurred.emit('Faixa de áudio inválida.')
            return False
        threading.Thread(
            target=self._analyze_worker,
            args=(request, project_id, asset_id, audio_stream),
            name="pvs-audio-analyze",
            daemon=True,
        ).start()
        return True

    def _analyze_worker(self, request: int, project_id: str, asset_id: str, audio_stream: int) -> None:
        try:
            result = self._suite.audio_analysis(project_id, asset_id, audio_stream=audio_stream)
            self._analysisReady.emit(request, result)
        except Exception as exc:
            self._analysisFailed.emit(request, str(exc)[:300])

    @Slot(int, object)
    def _accept_analysis(self, request: int, result: dict) -> None:
        if request == self._analysis_request:
            self._analysis = result
            self.analysisChanged.emit()

    @Slot(int, str)
    def _fail_analysis(self, request: int, message: str) -> None:
        if request == self._analysis_request:
            self.errorOccurred.emit(message)

    @Slot(str, str, str, result=bool)
    @Slot(str, str, str, int, result=bool)
    def processAsset(self, project_id: str, asset_id: str, ops_json: str, audio_stream: int = 0) -> bool:
        """Gera variante em worker thread. `ops_json`: 'normalize,denoise'."""
        try:
            names = [n.strip() for n in str(ops_json or "").split(",") if n.strip()]
            ops = [{"op": name} for name in names]
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        if not project_id or not asset_id or not ops:
            self.errorOccurred.emit("Projeto, asset e operacoes sao obrigatorios.")
            return False
        self.processStarted.emit()
        threading.Thread(
            target=self._process_worker,
            args=(project_id, asset_id, ops, audio_stream),
            name="pvs-audio",
            daemon=True,
        ).start()
        return True

    def _process_worker(self, project_id: str, asset_id: str, ops: list, audio_stream: int = 0) -> None:
        try:
            self._suite.process_audio(project_id, asset_id, ops, audio_stream=audio_stream)
            ok = True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            ok = False
        self.processFinished.emit(ok)

    @Slot(str, str, str, result=bool)
    @Slot(str, str, str, str, result=bool)
    def swapClipSource(
        self, project_id: str, clip_id: str, new_asset_id: str, track_hint: str = ""
    ) -> bool:
        """Troca atômica preservando identidade, recorte, ajustes e histórico."""
        try:
            self._commands.execute(project_id,
                ReplaceClipAudioVariantCommand(clip_id=clip_id, asset_id=new_asset_id))
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
