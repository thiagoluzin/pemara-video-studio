"""Prévia composta pelo mesmo render do export, com revisão e cache explícitos."""
from __future__ import annotations

import hashlib
import json

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from desktop.polling import poll_interval
from editor_suite import EditorSuiteError, PreviewCreate

# Incrementar quando a composição mudar sem alteração do modelo do projeto.
RENDER_CACHE_VERSION = 37  # Captured Program sources inherit render canvas and retain final mix history.


class PreviewController(QObject):
    changed = Signal()
    invalidated = Signal()
    ready = Signal(str, "QVariantMap")

    def __init__(self, suite, parent=None):
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._identity = ""
        self._revision = 0
        self._divisor = 1
        self._playback_divisor = 1
        self._paused_divisor = 1
        self._high_quality = True
        self._region_only = False
        self._transport_playing = False
        self._job = ""
        self._composition_duration_ms = -1
        self._composition_cache_hit = False
        self._path = ""
        self._state = "idle"
        self._message = ""
        self._progress = 0
        self._managed = False
        self._rebuild_cache = False
        self._explicitly_canceled = False
        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval(1000))
        self._timer.timeout.connect(self.refresh)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(650)
        self._debounce.timeout.connect(self._start)

    @Property(str, notify=changed)
    def state(self):
        return self._state

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(int, notify=changed)
    def progress(self):
        return self._progress

    @Property(bool, notify=changed)
    def managed(self):
        return self._managed

    @Property(int, notify=changed)
    def divisor(self):
        return self._divisor

    @Property(int, notify=changed)
    def playbackDivisor(self):
        return self._playback_divisor

    @Property(int, notify=changed)
    def pausedDivisor(self):
        return self._paused_divisor

    @Property(bool, notify=changed)
    def highQualityPlayback(self):
        return self._high_quality

    @Property(bool, notify=changed)
    def regionOnly(self):
        return self._region_only

    @Slot(bool)
    def setRegionOnly(self, enabled):
        if bool(enabled) == self._region_only:
            return
        self._region_only = bool(enabled)
        self._rebuild_cache = False
        self._explicitly_canceled = False
        self.changed.emit()
        self.refresh()

    @Slot(bool)
    def setHighQualityPlayback(self, enabled):
        enabled = bool(enabled)
        if enabled == self._high_quality:
            return
        self._high_quality = enabled
        self._rebuild_cache = False
        self._explicitly_canceled = False
        self.changed.emit()
        self.refresh()

    @Property(int, notify=changed)
    def compositionDurationMs(self):
        return self._composition_duration_ms

    @Property(bool, notify=changed)
    def compositionCacheHit(self):
        return self._composition_cache_hit

    def _status(self, state, message, progress=0):
        values = (state, message, progress)
        if values != (self._state, self._message, self._progress):
            self._state, self._message, self._progress = values
            self.changed.emit()

    def _cancel_job(self):
        self._debounce.stop()
        if self._job:
            try:
                self._suite.cancel_job(self._job)
            except Exception:
                pass
            self._job = ""

    @Slot(str)
    def setProjectId(self, project_id):
        if project_id == self._project_id:
            return
        self._cancel_job()
        self._project_id = project_id
        self._rebuild_cache = False
        self._explicitly_canceled = False
        self._identity = self._path = ""
        self._managed = False
        self.invalidated.emit()
        self.changed.emit()
        if project_id:
            self._timer.start()
            self.refresh()
        else:
            self._timer.stop()
            self._status("idle", "")

    @Slot(int)
    def setDivisor(self, value):
        """Compatibilidade: define a mesma qualidade para os dois estados."""
        if (value not in (1, 2, 4, 8)
                or (value == self._divisor and value == self._playback_divisor
                    and value == self._paused_divisor)):
            return
        self._playback_divisor = value
        self._paused_divisor = value
        self._activate_divisor(value)
        self.changed.emit()

    @Slot(int)
    def setPlaybackDivisor(self, value):
        if value not in (1, 2, 4, 8) or value == self._playback_divisor:
            return
        self._playback_divisor = value
        self.changed.emit()
        if self._transport_playing:
            self._activate_divisor(value)

    @Slot(int)
    def setPausedDivisor(self, value):
        if value not in (1, 2, 4, 8) or value == self._paused_divisor:
            return
        self._paused_divisor = value
        self.changed.emit()
        if not self._transport_playing:
            self._activate_divisor(value)

    @Slot(bool)
    def setPlaybackActive(self, active):
        self._transport_playing = bool(active)
        self._activate_divisor(self._playback_divisor if self._transport_playing
                               else self._paused_divisor)

    def _activate_divisor(self, value):
        if value == self._divisor:
            return
        self._divisor = value
        self._rebuild_cache = False
        self._explicitly_canceled = False
        self.changed.emit()
        self.refresh()

    def _fingerprint(self, project):
        sources = []
        for asset in project.get("assets", []):
            try:
                path = self._suite._asset_local_path(project, asset["assetId"])
                stat = path.stat()
                sources.append((asset["assetId"], str(path.resolve()), stat.st_size, stat.st_mtime_ns))
            except (OSError, KeyError, EditorSuiteError):
                sources.append((asset.get("assetId"), "missing"))
        from editor_core.grade_controls import lut_resource_state
        payload = (RENDER_CACHE_VERSION, project["projectId"], project["revision"], self._divisor, self._high_quality, self._region_only, project.get('region') if self._region_only else None, sources,lut_resource_state(project))
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32]

    @Slot()
    def refresh(self):
        if not self._project_id:
            return
        try:
            project = self._suite.get_project(self._project_id)
            identity = self._fingerprint(project)
            from editor_core.group_composition import prepare_flatten_groups
            managed = any(c.get("track") == "video" for c in prepare_flatten_groups(project).get("clips", []))
            if identity != self._identity:
                self._cancel_job()
                self._identity = identity
                self._revision = int(project["revision"])
                self._managed = managed
                self._path = ""
                self.invalidated.emit()
                self.changed.emit()
                if not managed:
                    self._status("idle", "Adicione imagem ou vídeo à faixa de vídeo para compor a prévia.")
                    return
                # O cache de mídia pode avançar a revisão depois de Cancelar.
                # Atualizar contexto não é um novo pedido de composição.
                if self._explicitly_canceled:
                    return
                from editor_core.interpolation_cache import uses_interpolation
                # Checking the complete media bytes belongs to the worker,
                # including when opening an existing interpolated preview.
                cached = (None if self._rebuild_cache or uses_interpolation(project) else self._suite.preview_state(
                    self._project_id, source_key=identity, resolution_divisor=self._divisor))
                if cached and cached.get("revision") == self._revision and cached.get("timeMap"):
                    self._accept(cached, cache_hit=True)
                else:
                    self._status("waiting", "Preparando prévia da edição atual…")
                    self._debounce.start()
            if self._job:
                self._poll()
        except Exception as exc:
            self._cancel_job()
            self._path = ""
            self.invalidated.emit()
            self._status("error", f"Prévia: {str(exc)[:220]}")

    def _start(self):
        if not self._managed or not self._project_id or self._explicitly_canceled:
            return
        try:
            # Metadados de thumbnail/waveform também avançam a revisão durante
            # o debounce. Revalidar antes de enviar a composição ao worker.
            identity = self._identity
            self.refresh()
            if (identity != self._identity or not self._managed
                    or self._path or self._job or self._state == "error"
                    or self._explicitly_canceled):
                return
            job = self._suite.start_preview(self._project_id, PreviewCreate(
                expectedRevision=self._revision, resolutionDivisor=self._divisor,
                highQualityPlayback=self._high_quality,
                regionOnly=self._region_only,
                sourceKey=self._identity, segmentCache=True, rebuildCache=self._rebuild_cache))
            self._rebuild_cache = False
            self._job = job["jobId"]
            self._composition_duration_ms = -1
            self._composition_cache_hit = False
            self.changed.emit()
            self._status("rendering", "Compondo imagem e áudio…")
        except Exception as exc:
            if isinstance(exc, EditorSuiteError) and exc.code == "REVISION_CONFLICT":
                # O commit pode ocorrer entre a releitura e start_preview.
                # Só reagendar se a identidade realmente mudou; outros erros
                # continuam visíveis e não entram em repetição automática.
                identity = self._identity
                self.refresh()
                if identity != self._identity:
                    return
            self._status("error", f"Prévia: {str(exc)[:220]}")

    def _poll(self):
        job_id = self._job
        if not job_id:
            return
        job = self._suite.get_job(job_id)
        # Uma entrega iniciada antes do cancelamento/troca de contexto não
        # pode publicar quadro, erro ou progresso na sessão atual.
        if job_id != self._job or self._explicitly_canceled:
            return
        state = job.get("status")
        if state == "completed":
            self._job = ""
            result = (job.get("result") or {}).get("preview") or {}
            if (result.get("revision") == self._revision
                    and result.get("sourceKey") == self._identity
                    and result.get("highQualityPlayback", True) == self._high_quality
                    and result.get("regionOnly", False) == self._region_only
                    and result.get("resolutionDivisor") == self._divisor):
                try:
                    self._composition_duration_ms = max(
                        0, int(result.get("renderDurationMs", -1)))
                except (TypeError, ValueError, OverflowError):
                    self._composition_duration_ms = -1
                self._accept(result, cache_hit=False)
            else:
                self._status("error", "Prévia substituída. Atualize para gerar a edição atual.")
        elif state in ("failed", "canceled", "interrupted"):
            self._job = ""
            self._status("error" if state == "failed" else "canceled",
                         str(job.get("message") or "Prévia interrompida.")[:250])
        else:
            self._status("rendering", job.get("message") or "Compondo imagem e áudio…",
                         int(job.get("progress") or 0))

    def _accept(self, metadata, *, cache_hit=False):
        if bool(metadata.get('regionOnly')) != self._region_only:
            raise ValueError('A região da prévia não corresponde à solicitada.')
        if metadata.get('highQualityPlayback', True) != self._high_quality:
            raise ValueError('A qualidade da prévia não corresponde à solicitada.')
        directory = self._suite.projects_root / self._project_id / "preview"
        path = (directory / str(metadata["filename"])).resolve()
        if directory.resolve() not in path.parents or not path.is_file():
            raise ValueError("Arquivo de prévia indisponível.")
        self._path = str(path)
        cache = metadata.get("segmentCache") or {}
        reused = f" · {cache['reused']}/{cache['total']} trechos reutilizados" if cache else ""
        if cache.get("wholeReused"):
            reused = " · composição completa reutilizada"
        interpolation = metadata.get('interpolationCache') or {}
        if interpolation.get('wholeReused'):
            reused = ' · interpolação composta verificada e reutilizada'
        self._composition_cache_hit = bool(cache_hit or cache.get("wholeReused") or interpolation.get('wholeReused'))
        if self._composition_cache_hit:
            self._composition_duration_ms = -1
        scope = 'In/Out · ' if self._region_only else ''
        self._status("ready", f"Prévia composta · {scope}{metadata.get('width')}×{metadata.get('height')}"
                     f" · {metadata.get('fps'):g} fps{reused}", 100)
        self.changed.emit()
        self.ready.emit(self._path, metadata)

    @Slot()
    def retry(self):
        if not self._managed:
            return
        self._cancel_job()
        self._explicitly_canceled = False
        self._rebuild_cache = True
        self._path = ""
        self.invalidated.emit()
        self._status("waiting", "Preparando prévia…")
        self._debounce.start()

    @Slot()
    def cancel(self):
        self._explicitly_canceled = True
        self._cancel_job()
        self._status("canceled", "Prévia cancelada. Use Atualizar prévia para tentar novamente.")

    @Slot()
    def shutdown(self):
        self._timer.stop()
        self._debounce.stop()
        self._explicitly_canceled = True
        self._cancel_job()
