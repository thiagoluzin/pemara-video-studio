"""AppController — ciclo de vida do aplicativo (autosave + recovery).

O core persiste a cada mutacao (sincrono): a janela de perda e ~zero.
O que o app garante a cada 30 s (so faz algo util — sem fake):

* heartbeat em `session.json` (ultimo projeto aberto, shutdown limpo?);
* flush dos logs.

Recovery: boot com `cleanShutdown=false` de uma sessao anterior + projeto
existente = dialogo [RECUPERAR (reabre o ultimo projeto)] [DESCARTAR].
Saida limpa marca `cleanShutdown=true` (window.py chama ao sair).
"""

from __future__ import annotations

import json
import errno
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from app.logging_setup import get_logger
from desktop.controllers.media_dependencies import MediaDependencies


def _session_path(data_root: str | Path) -> Path:
    return Path(data_root).expanduser().parent / "session.json"


def _read_session(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_session(path: Path, payload: dict) -> None:
    # Reutiliza a escrita durável do core: falha antes do replace não
    # trunca o último registro de recuperação que já estava salvo.
    from app.bootstrap import ensure_backend_on_path
    ensure_backend_on_path()
    from editor_core.common import _atomic_json
    _atomic_json(path, payload)


class AppController(QObject):
    """Ponte QML <-> sessao (autosave, recovery, saida limpa)."""

    recoveryChanged = Signal()
    mediaDependenciesChanged = Signal()
    errorOccurred = Signal(str)

    def __init__(self, suite: Any, data_root: str | Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._media_dependencies = MediaDependencies(self)
        self._media_dependencies.changed.connect(self.mediaDependenciesChanged.emit)
        self._session_file = _session_path(data_root)
        self._current_project_id = ""
        self._recovery: dict = {}
        self._session_failure = ""
        self._detect_recovery()
        self._timer = QTimer(self)
        self._timer.setInterval(30_000)
        self._timer.timeout.connect(self.autosaveTick)
        self._timer.start()

    mediaDependencies = Property('QVariantMap', lambda self:self._media_dependencies.state,
                                 notify=mediaDependenciesChanged)

    @Slot(result=bool)
    def refreshMediaDependencies(self) -> bool:
        return self._media_dependencies.refresh({name:str(getattr(self._suite,name,name))
                                                for name in ('ffmpeg','ffprobe')})

    @Slot(str, result='QVariantMap')
    def exportDiagnostics(self, destination: str) -> dict:
        from PySide6.QtCore import QUrl
        from app.support_bundle import export_support_bundle
        from app.log_safety import redact_text
        try:
            path = QUrl(destination).toLocalFile() if destination.startswith('file:') else destination
            if not path:
                raise ValueError('Escolha um arquivo local .zip.')
            project = {}
            project_error = ''
            if self._current_project_id:
                try:
                    project = self._suite.get_project(self._current_project_id)
                except Exception as exc:
                    project_error = redact_text(str(exc))
                    get_logger('pvs').exception('support-export project summary unavailable')
            metadata = dict(operation='support-export', mediaDependencies=self._media_dependencies.state,
                projectError=project_error,
                project=dict(projectId=project.get('projectId'), revision=project.get('revision'),
                    activeSequenceId=project.get('activeSequenceId'), clipCount=len(project.get('clips', [])),
                    assetCount=len(project.get('assets', [])),
                    settings={k:project.get('settings', {}).get(k) for k in ('width','height','fps')}))
            get_logger('pvs').info('support-export project=%s revision=%s', project.get('projectId'), project.get('revision'))
            return export_support_bundle(self._suite.root, path, metadata)
        except Exception as exc:
            message = redact_text(str(exc))
            get_logger('pvs').exception('support-export failed: %s', message)
            return dict(ok=False, message=message)

    # -- recovery ---------------------------------------------------------
    def _detect_recovery(self) -> None:
        session = _read_session(self._session_file)
        pid = str(session.get("lastProjectId") or "")
        if session and session.get("cleanShutdown") is False and pid:
            try:
                project = self._suite.get_project(pid)
                self._recovery = {
                    "projectId": pid,
                    "name": str(project.get("name") or pid),
                    "savedAt": str(session.get("updatedAt") or ""),
                }
            except Exception:
                self._recovery = {}
                describe = getattr(self._suite, 'project_recovery_info', None)
                if callable(describe):
                    try:
                        info = describe(pid)
                        if info.get('available'):
                            self._recovery = {'projectId': pid,
                                'name': str(info.get('name') or pid),
                                'savedAt': str(info.get('savedAt') or '')}
                    except Exception:
                        pass
        self.recoveryChanged.emit()

    def _get_recovery(self) -> dict:
        return self._recovery

    recovery = Property("QVariantMap", _get_recovery, notify=recoveryChanged)

    @Slot(result=bool)
    def needsRecovery(self) -> bool:
        return bool(self._recovery)

    @Slot(result=str)
    def recoverProject(self) -> str:
        """Retorna o projectId recuperavel e limpa o estado."""
        pid = str(self._recovery.get("projectId") or "")
        self._recovery = {}
        self.recoveryChanged.emit()
        return pid

    @Slot()
    def discardRecovery(self) -> None:
        self._recovery = {}
        self.recoveryChanged.emit()
        self._write_heartbeat()

    # -- autosave (30 s, so quando ha projeto aberto) -----------------------
    @Slot(str)
    def setCurrentProject(self, project_id: str) -> None:
        self._current_project_id = str(project_id or "")
        self._write_heartbeat()

    @Slot()
    def autosaveTick(self) -> None:
        if self._current_project_id:
            self._write_heartbeat()

    def _write_heartbeat(self) -> None:
        self._persist_session(clean=False)

    @Slot()
    def markCleanShutdown(self) -> None:
        self._media_dependencies.shutdown()
        self._persist_session(clean=True)

    def _persist_session(self, *, clean: bool) -> None:
        try:
            _write_session(self._session_file, {
                "lastProjectId": self._current_project_id,
                "cleanShutdown": clean,
                "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
            })
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                message = "Sem espaço para gravar o registro de recuperação. Libere espaço na pasta de dados."
            else:
                message = ("Não foi possível gravar o registro de recuperação. "
                           "Verifique o espaço livre e a permissão da pasta de dados.")
            if message != self._session_failure:
                get_logger("pvs").error("Falha ao gravar sessão em %s: %s", self._session_file, exc)
                self.errorOccurred.emit(message)
            self._session_failure = message
        else:
            self._session_failure = ""
