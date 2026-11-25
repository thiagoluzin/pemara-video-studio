"""Consulta assincrona de identidade de fonte no tempo de SAIDA de um clipe.

O ponto recebido e local ao clipe; a projecao da timeline/composicao e
responsabilidade do chamador. Nao confundir com uma borda continua.
"""
from __future__ import annotations

import copy
import math
from pathlib import Path
import threading

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from app.bootstrap import resolve_ffprobe
from desktop.polling import poll_interval
from editor_core.frame_index import FrameProbeError, _fingerprint
from editor_core.frame_ordinals import FrameOrdinalIndex
from editor_core.frame_sampling import IndexedFrameSampleMap
from editor_core.render_graph import clip_output_duration


class SourceFrameController(QObject):
    changed = Signal()
    ready = Signal("QVariantMap")
    errorOccurred = Signal(str)
    invalidated = Signal()

    def __init__(self, suite, parent=None):
        super().__init__(parent)
        self._suite = suite
        self._project_id, self._revision = "", 0
        self._state, self._message, self._scanned = "idle", "", 0
        self._result = {}
        self._condition = threading.Condition()
        self._generation = 0
        self._pending = self._active = self._progress = self._outcome = None
        self._closed = False
        self._thread = None
        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval(100))
        self._timer.timeout.connect(self._poll)

    @Property(str, notify=changed)
    def state(self):
        return self._state

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(int, notify=changed)
    def scannedFrames(self):
        return self._scanned

    @Property(bool, notify=changed)
    def busy(self):
        return self._state == "indexing"

    @Property("QVariantMap", notify=changed)
    def result(self):
        return dict(self._result)

    def _status(self, state, message, scanned=0):
        self._state, self._message, self._scanned = state, message, scanned
        self.changed.emit()

    def setContext(self, project_id, revision):
        context = str(project_id or ""), int(revision)
        if context == (self._project_id, self._revision):
            return
        self.cancel()
        self._project_id, self._revision = context
        self._result = {}
        self._status("idle", "")

    def isCurrentResult(self, result):
        """Revalida no consumo tardio, mesmo sem refresh da timeline.

        Consulta somente na thread GUI. Nao cancela uma nova solicitacao
        quando o player pergunta por um resultado anterior.
        """
        if (self._closed or self._state != "resolved" or result != self._result
                or result.get("projectId") != self._project_id):
            return False
        try:
            revision = int(self._suite.get_project(self._project_id).get("revision") or 0)
            return revision == self._revision == int(result["revision"])
        except Exception:
            return False

    @Slot(str, float, result=bool)
    def requestFrame(self, clip_id, output_time):
        """Consultar um clipe folha usando seu tempo LOCAL de saida."""
        if self._closed or not self._project_id:
            return False
        try:
            project = self._suite.get_project(self._project_id)
            if int(project.get("revision") or 0) != self._revision:
                raise FrameProbeError("A timeline mudou. Atualize a consulta da fonte.")
            clip = next(c for c in project.get("clips") or [] if str(c.get("clipId")) == str(clip_id))
            asset = next(a for a in project.get("assets") or [] if a.get("assetId") == clip.get("assetId"))
            if clip.get("sequenceId") or asset.get("kind") != "video":
                raise FrameProbeError("A consulta requer um clipe de video da fonte original.")
            if not math.isfinite(output_time) or not 0 <= output_time < clip_output_duration(clip):
                raise FrameProbeError("Quadro fora do tempo de saida do clipe.")
            fps = (project.get("settings") or {}).get("fps") or 30
        except Exception as exc:
            message = str(exc) or "Clipe/fonte nao encontrado."
            self.cancel()
            self._status("error", message)
            self.errorOccurred.emit(message)
            return False
        with self._condition:
            self._cancel_locked()
            job = {"generation": self._generation, "project": self._project_id,
                   "revision": self._revision, "clip": copy.deepcopy(clip), "output": output_time,
                   "fps": fps, "sourceDuration": float(asset.get('duration') or 0), "cancelled": threading.Event()}
            self._pending = job  # No maximo um pedido pendente, sempre o mais recente.
            self._progress = self._outcome = None
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, daemon=True, name="PVS source frame")
                self._thread.start()
            self._condition.notify_all()
        self._result = {}
        self.invalidated.emit()
        self._status("indexing", "Localizando quadro da fonte...")
        self._timer.start()
        return True

    def _cancel_locked(self):
        self._generation += 1
        for job in (self._active, self._pending):
            if job is not None:
                job["cancelled"].set()
        self._pending = None

    @Slot()
    def cancel(self):
        with self._condition:
            self._cancel_locked()
            self._progress = self._outcome = None
        self._timer.stop()
        self._result = {}
        self.invalidated.emit()
        self._status("canceled", "Consulta cancelada.")

    def _work(self):
        # O worker usa somente estado Python; nunca toca QObject/QTimer.
        while True:
            with self._condition:
                while self._pending is None and not self._closed:
                    self._condition.wait()
                if self._closed:
                    return
                job, self._pending = self._pending, None
                self._active = job
            try:
                result = self._resolve(job)
                outcome = job, result, ""
            except Exception as exc:  # O erro volta para a UI, sem thread silenciosa.
                outcome = job, {}, f"Fonte [{type(exc).__name__}]: {exc}"[:300]
            with self._condition:
                self._active = None
                self._outcome = outcome

    def _resolve(self, job):
        path, _ = self._suite.asset_path(job["project"], job["clip"]["assetId"])

        def progress(count):
            with self._condition:
                self._progress = job["generation"], count

        directory = Path(self._suite.root) / "cache" / "source_frames"
        with FrameOrdinalIndex.build(resolve_ffprobe(), path, directory,
                                     cancelled=job["cancelled"], progress=progress) as index:
            sampler = IndexedFrameSampleMap.from_clip(job["clip"], index, output_fps=job["fps"],
                                                      source_duration=job['sourceDuration'])
            ordinal = sampler.source_ordinal_at(job["output"])
            point = index.pts_at(ordinal)
            next_point = index.pts_at(ordinal + 1) if ordinal + 1 < index.count else None
            if job["cancelled"].is_set():
                raise FrameProbeError("Consulta cancelada.")
            return {"projectId": job["project"], "revision": job["revision"],
                    "clipId": job["clip"]["clipId"], "assetId": job["clip"]["assetId"],
                    "sourcePath": str(path), "sourceFingerprint": [str(v) for v in index.fingerprint],
                    "sourceOrdinal": ordinal, "sourcePts": str(point), "sourceTime": float(point),
                    "sourceTimeBase": str(index.time_base), "sourceOrigin": str(index.origin),
                    "nextSourcePts": str(next_point) if next_point is not None else "",
                    "outputTime": job["output"], "sampledSourceVerified": True}

    @Slot()
    def _poll(self):
        with self._condition:
            progress, self._progress = self._progress, None
            outcome, self._outcome = self._outcome, None
        if progress is not None and progress[0] == self._generation:
            self._status("indexing", "Localizando quadro da fonte...", progress[1])
        if outcome is None:
            return
        job, result, error = outcome
        if job["generation"] != self._generation or job["cancelled"].is_set():
            return
        self._timer.stop()
        try:
            project = self._suite.get_project(self._project_id)
            if job["project"] != self._project_id or int(project.get("revision") or 0) != job["revision"]:
                self.cancel()
                self._status("stale", "A timeline mudou. Consulte o quadro novamente.")
                return
            if result and tuple(str(v) for v in _fingerprint(Path(result["sourcePath"]).resolve(strict=True))) != tuple(result["sourceFingerprint"]):
                raise FrameProbeError("A fonte mudou antes de publicar o quadro.")
        except Exception as exc:
            error = f"Projeto [{type(exc).__name__}]: {exc}"[:300]
        if error:
            self._status("error", error)
            self.errorOccurred.emit(error)
        else:
            self._result = result
            self._status("resolved", "Quadro da fonte localizado.", self._scanned)
            self.ready.emit(result)

    @Slot()
    def shutdown(self):
        self.cancel()
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=10)
