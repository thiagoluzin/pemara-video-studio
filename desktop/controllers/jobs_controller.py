"""JobsController — JobService existente na interface Qt (FASE 11).

Mostra queued/running/completed/failed/canceled com progresso real e
permite cancelar e repetir pedidos capturados. Todos os ativos permanecem
visíveis; os terminais têm paginação. Polling enquanto houver trabalho ativo.
Revisão/contexto/execução ficam no núcleo; aqui há apresentação e sinais Qt.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from desktop.polling import poll_interval
from app.log_safety import redact_text
from editor_core.job_replay import SUPPORTED, REPLAY_STATES

ACTIVE_STATES = {"queued", "running", "canceling"}


class JobsController(QObject):
    """Ponte QML <-> JobService para o painel de tarefas."""

    projectChanged = Signal()
    jobsChanged = Signal()
    errorOccurred = Signal(str)
    assistantJobSelected = Signal(str)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._jobs: list[dict] = []
        self._terminal_limit = 50
        self._older_count = 0
        self._poller = QTimer(self)
        self._poller.setInterval(poll_interval(1000))
        self._poller.timeout.connect(self.refresh)

    # -- projeto ------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            self._project_id = value
            self._terminal_limit = 50
            self.projectChanged.emit()
            self.refresh()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    # -- leitura ------------------------------------------------------
    def _get_jobs(self) -> list[dict]:
        return self._jobs

    def _get_active_count(self) -> int:
        return sum(1 for job in self._jobs if job.get("status") in ACTIVE_STATES)

    jobs = Property("QVariantList", _get_jobs, notify=jobsChanged)
    activeCount = Property(int, _get_active_count, notify=jobsChanged)
    olderCount = Property(int,lambda self:self._older_count,notify=jobsChanged)

    @Slot()
    def loadMore(self):
        self._terminal_limit += 50
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        """Rele `list_jobs`; liga/desliga o polling por atividade."""
        if not self._project_id:
            self._jobs = []
            self._older_count = 0
            self.jobsChanged.emit()
            self._poller.stop()
            return
        try:
            service=getattr(self._suite,'job_service',None)
            raw = service.list(self._project_id,None) if service else self._suite.list_jobs(self._project_id,50)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            self._poller.stop()
            return
        items = raw if isinstance(raw, list) else raw.get("jobs", [])
        replayed={j.get('replayOf'):j['jobId'] for j in items if j.get('replayOf')}
        active=[j for j in items if j.get('status') in ACTIVE_STATES]
        terminal=[j for j in items if j.get('status') not in ACTIVE_STATES]
        self._older_count=max(0,len(terminal)-self._terminal_limit)
        items=active+terminal[:self._terminal_limit]
        self._jobs = [
            {
                "jobId": str(job.get("jobId", "")),
                "kind": str(job.get("kind", "")),
                "status": str(job.get("status", "")),
                "progress": int(job.get("progress") or 0),
                "message": str(job.get("message") or ""),
                "queuePosition": int(job.get('queuePosition') or 0),
                "errorCode": redact_text((job.get('error') or {}).get('code') or ''),
                "errorMessage": redact_text((job.get('error') or {}).get('message') or ''),
                "errorDetails": redact_text((job.get('error') or {}).get('details') or '')[:1200],
                "dataDisclosure": str((job.get('dataDisclosure') or {}).get('message') or ''),
                "canRetry": bool(job.get('status') in REPLAY_STATES and job.get('kind') in SUPPORTED
                                 and job.get('retryRequest') and job['jobId'] not in replayed),
                "retryReason": ('Pedido já repetido: '+replayed[job['jobId']] if job['jobId'] in replayed else
                    'Sem pedido capturado; repita no painel que criou a tarefa.' if job.get('status') in REPLAY_STATES and not job.get('retryRequest') else ''),
                "canReview": (job.get('kind')=='assistant' and job.get('status')=='completed') or
                    (job.get('kind')=='assistant-autonomous' and job.get('status') not in ACTIVE_STATES),
            }
            for job in items
        ]
        self.jobsChanged.emit()
        if self._get_active_count() > 0:
            if not self._poller.isActive():
                self._poller.start()
        else:
            self._poller.stop()

    @Slot(str, result=bool)
    def cancelJob(self, job_id: str) -> bool:
        try:
            job=self._suite.get_job(job_id) if hasattr(self._suite,'get_job') else None
            if job is not None and job.get('projectId')!=self._project_id:
                raise ValueError('A tarefa pertence a outro projeto.')
            self._suite.cancel_job(job_id)
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(str,result=bool)
    def retryJob(self,job_id):
        try:
            job=self._suite.retry_job(self._project_id,job_id)
            self.refresh()
            if job.get('kind') in ('assistant','assistant-autonomous'):self.assistantJobSelected.emit(job['jobId'])
            return True
        except Exception as exc:
            self.errorOccurred.emit(redact_text(f"[{getattr(exc,'code','ERRO')}] {exc}")[:500])
            return False

    @Slot(str,result=bool)
    def reviewJob(self,job_id):
        try:
            job=self._suite.get_job(job_id)
            if job.get('projectId')!=self._project_id or job.get('kind') not in ('assistant','assistant-autonomous') or job.get('status') in ACTIVE_STATES:
                raise ValueError('A proposta não está disponível neste projeto.')
            self.assistantJobSelected.emit(job_id)
            return True
        except Exception as exc:
            self.errorOccurred.emit(redact_text(exc)[:300]);return False
