"""CopilotController — Copiloto como parte estrutural (Fase 6, secao 99).

Fluxo (secoes 33/48): USUARIO -> sendInstruction -> start_assistant (job
async, timeline preservada) -> proposta p/ REVISAO -> applyProposal
(atomico, origem validada) ou discardProposal. O agente nunca clica em
nada (secao 46): so emite acoes estruturadas via `apply_assistant_proposal`.

Autonomia (secoes 47-49): `assistido` propoe sempre; `automatico` aplica
direto o que for reversivel. `autonomo` usa job próprio, task group e relato
de recuperação. Propostas repetidas aguardam revisão, sem aplicar por surpresa.
"""

from __future__ import annotations

import copy
import threading
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from copilot.task_groups import get_history  # noqa: E402
from desktop.polling import poll_interval  # noqa: E402
from editor_suite import AssistantApply, AssistantCreate, EditorSuiteError  # noqa: E402

TERMINAL_STATES = {"completed", "failed", "canceled", "interrupted"}


class CopilotController(QObject):
    """Ponte QML <-> ai_bridge para o painel do Copiloto."""

    projectChanged = Signal()
    messagesChanged = Signal()
    proposalChanged = Signal()
    busyChanged = Signal()
    statusChanged = Signal()
    autonomyChanged = Signal()
    projectChangedExternally = Signal()  # timeline/bin dao refresh
    errorOccurred = Signal(str)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._autonomy = "assistido"
        self._busy = False
        self._status = ""
        self._job_id = ""
        self._request = None
        self._proposal: dict = {}
        self._messages: list[dict] = []
        self._poller = QTimer(self)
        self._poller.setInterval(poll_interval(1000))
        self._poller.timeout.connect(self._poll)

    # -- projeto / autonomia -------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            request=self._request;job_id=self._job_id
            if request is not None:request['cancel'].set()
            self._request=None;self._job_id='';self._poller.stop()
            self._project_id = value
            self._proposal = {}
            self._messages = []
            self._set_busy(False)
            if job_id:
                try:self._suite.cancel_job(job_id)
                except Exception:pass  # Detached result remains rejected even if cancellation fails.
            self.projectChanged.emit()
            self.proposalChanged.emit()
            self.messagesChanged.emit()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    def _get_autonomy(self) -> str:
        return self._autonomy

    autonomy = Property(str, _get_autonomy, notify=autonomyChanged)

    @Slot(str, result=bool)
    def setAutonomy(self, mode: str) -> bool:
        mode = str(mode or "").strip().lower()
        if mode not in ("assistido", "automatico", "autonomo"):
            self.errorOccurred.emit("Modo desconhecido: assistido, automatico ou autonomo.")
            return False
        if mode != self._autonomy:
            self._autonomy = mode
            self.autonomyChanged.emit()
        return True

    # -- leitura --------------------------------------------------------
    def _get_messages(self) -> list[dict]:
        return self._messages

    def _get_proposal(self) -> dict:
        return self._proposal

    def _get_busy(self) -> bool:
        return self._busy

    def _get_status(self) -> str:
        return self._status

    messages = Property("QVariantList", _get_messages, notify=messagesChanged)
    proposal = Property("QVariantMap", _get_proposal, notify=proposalChanged)
    busy = Property(bool, _get_busy, notify=busyChanged)
    statusText = Property(str, _get_status, notify=statusChanged)

    @Slot(result="QVariantMap")
    def assistantStatus(self) -> dict:
        """Configurado? (sem rede: usa o cache de modelos do ai_bridge)."""
        try:
            info = self._suite.capabilities().get("assistant", {})
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}
        disclosure=getattr(self._suite,'assistant_data_disclosure',lambda:{})()
        return {
            "configured": bool(info.get("configured")),
            "disabled": bool(info.get("disabled")),
            "providerLabel": str(info.get("providerLabel") or ""),
            "model": str(info.get("model") or info.get("defaultModel") or ""),
            "connectionState": str(info.get("connectionState") or "unknown"),
            "dataDisclosure": str(disclosure.get('message') or ''),
            "transportToken": str(disclosure.get('contextToken') or ''),
        }

    @Slot(str,result=bool)
    def attachReplay(self,job_id):
        try:
            if self._busy:
                raise ValueError('Conclua ou cancele o pedido atual antes de revisar outro.')
            job=self._suite.get_job(job_id)
            project=self._suite.get_project(self._project_id)
            if job.get('projectId')!=self._project_id or job.get('kind') not in ('assistant','assistant-autonomous'):
                raise ValueError('A proposta pertence a outro projeto.')
            if job.get('kind')=='assistant' and job.get('sourceRevision')!=project['revision']:
                raise ValueError('O projeto mudou. Gere outra proposta para revisar.')
            request=self._new_request();request['mode']='assistido'
            self._job_id=job_id;self._set_busy(True,'Acompanhando proposta repetida; aplicação exige revisão.')
            self._poller.start();self._poll()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False

    # -- escrita ----------------------------------------------------------
    def _say(self, role: str, text: str) -> None:
        self._messages.append({"role": role, "text": text})
        self.messagesChanged.emit()

    def _set_busy(self, value: bool, status: str = "") -> None:
        self._busy = value
        self._status = status
        self.busyChanged.emit()
        self.statusChanged.emit()

    def _new_request(self):
        request=dict(projectId=self._project_id,mode=self._autonomy,cancel=threading.Event())
        self._request=request
        return request

    def _current_request(self,request):
        return request is not None and self._request is request and request['projectId']==self._project_id

    def _finish_request(self,request):
        if self._current_request(request):
            self._poller.stop();self._job_id='';self._request=None;self._set_busy(False)

    @Slot(str, result=bool)
    @Slot(str,str,result=bool)
    def sendInstruction(self, instruction: str, provider_context_token='') -> bool:
        """Assistido/automatico: proposta via job. Autonomo: pipeline direto."""
        text = str(instruction or "").strip()
        if not text:
            return False
        if len(text)<2:
            self.errorOccurred.emit('Escreva um pedido com pelo menos dois caracteres.')
            return False
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto para usar o Copiloto.")
            return False
        if self._busy:
            self.errorOccurred.emit("Ja ha um pedido em andamento.")
            return False
        try:
            guard = getattr(self._suite, 'validate_assistant_enabled', None)
            if callable(guard):
                guard()
        except Exception as exc:
            code = getattr(exc, 'code', 'ERRO')
            self.errorOccurred.emit(f'Copiloto [{code}]: {exc}'[:300])
            return False
        if self._autonomy == "autonomo":
            return self._send_autonomous(text,provider_context_token)
        request=self._new_request();self._set_busy(True,"Pensando… a timeline sera preservada.")
        try:
            revision=int(self._suite.get_project(request['projectId']).get('revision') or 0)
            job=self._suite.start_assistant(request['projectId'],AssistantCreate(expectedRevision=revision,instruction=text[:4000],providerContextToken=provider_context_token or None))
        except Exception as exc:
            if self._current_request(request):
                self.errorOccurred.emit(f"Copiloto [{getattr(exc,'code','ERRO')}]: {exc}"[:300]);self._finish_request(request)
            return False
        if not self._current_request(request) or request['cancel'].is_set():
            try:self._suite.cancel_job(str(job.get('jobId') or ''))
            except Exception:pass
            self._finish_request(request)
            return False
        self._say('user',text)
        if not self._current_request(request):
            try:self._suite.cancel_job(str(job.get('jobId') or ''))
            except Exception:pass
            return False
        self._job_id=str(job.get('jobId') or '')
        self._poller.start()
        return True

    # -- autonomo (FASE 24: planner/executor/observer/recovery) --------------
    autonomous_propose = None  # injecao p/ testes (default: assist real)

    def _send_autonomous(self, text: str, provider_context_token='') -> bool:
        request=self._new_request()
        self._say('user',text)
        if not self._current_request(request):return False
        self._set_busy(True,'Planejando execucao autonoma…')
        if not self._current_request(request):return False
        try:
            revision=int(self._suite.get_project(request['projectId'])['revision'])
            job=self._suite.start_autonomous(request['projectId'],AssistantCreate(expectedRevision=revision,
                instruction=text[:4000],providerContextToken=provider_context_token or None),propose=self.autonomous_propose)
            if not self._current_request(request) or request['cancel'].is_set():
                try:self._suite.cancel_job(job['jobId'])
                except Exception:pass
                self._finish_request(request)
                return False
            self._job_id=job['jobId'];self._poller.start()
        except Exception as exc:
            self._finish_failed(f"[{getattr(exc,'code','ERRO')}] {exc}")
            return False
        return True

    @Slot(object,object)
    def _on_autonomous_finished(self,request,result):
        if not self._current_request(request):return
        if 'controllerError' in result:
            self.errorOccurred.emit(result['controllerError']);self._finish_request(request);return
        if result.get("ok"):
            observed = result.get("observed", {})
            self._say(
                "copilot",
                f"{result['label']} executado: {observed.get('steps', 0)} passos, "
                f"clipes {observed.get('clipsBefore')}→{observed.get('clipsAfter')}. "
                + ("Ctrl+Z desfaz tudo." if result.get("historyRecorded", True) else "Nenhuma alteração registrada."),
            )
            if self._current_request(request):self.projectChangedExternally.emit()
        else:
            if result.get('undone'):
                status=('O projeto foi preservado.' if result.get('rollbackStatus') in ('unchanged','not-started') else 'Alterações revertidas.')
                self._say('copilot',f"Tarefa interrompida ({result.get('error')}). {status}")
            else:
                message=f"Tarefa falhou ({result.get('error')}). Reversão automática não concluída: {result.get('rollbackError','confira o projeto.')}"
                self._say('copilot',message)
                if self._current_request(request):self.errorOccurred.emit(message[:600])
            if result.get('steps') or not result.get('undone') or result.get('rollbackStatus')=='restored':
                if self._current_request(request):self.projectChangedExternally.emit()
        self._finish_request(request)


    @Slot(result=bool)
    def cancelRequest(self) -> bool:
        if not self._busy:
            return False
        request=self._request
        if request is not None:request['cancel'].set()
        if not self._job_id:
            return True
        try:
            self._suite.cancel_job(self._job_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        return True

    def _recover_assisted(self,history,project_id,before,stack):
        try:
            current=self._suite.get_project(project_id)
            if int(current['revision'])==before['revision']:
                history.restore_stack(project_id,stack);return 'unchanged',''
            if int(current['revision'])!=before['revision']+1:
                return 'failed','[ROLLBACK_CONFLICT] Há alterações posteriores; reversão recusada para preservá-las.'
            history._restore(self._suite,project_id,copy.deepcopy(before))
            history.restore_stack(project_id,stack)
            return 'restored',''
        except Exception as exc:return 'failed',f"[{getattr(exc,'code','ERRO')}] {exc}"[:300]

    @Slot(result=bool)
    def applyProposal(self) -> bool:
        """Aplica EXATAMENTE as acoes revisadas (origem validada no core).

        Vira UM grupo ("AI TASK #n"): um CTRL+Z desfaz tudo (secao 51).
        """
        if not self._proposal or not self._project_id:
            self.errorOccurred.emit("Nenhuma proposta para aplicar.")
            return False
        project_id=self._project_id;proposal=copy.deepcopy(self._proposal)
        refresh_after_failure=False
        brutas = proposal.get("actions") or []
        if not brutas:
            # O modelo respondeu so com texto (pergunta, recusa, conversa).
            # Sem esta guarda o `AssistantApply` do nucleo recebia lista vazia
            # e o usuario via "1 validation error for AssistantApply ... List
            # should have at least 1 item" — erro de validador, nao instrucao.
            self.errorOccurred.emit(
                "O copiloto não propôs nenhuma ação. Peça uma edição concreta "
                "(ex.: \"corte os 3 primeiros segundos\")."
            )
            return False
        try:
            from editor_suite import AssistantAction  # noqa: E402

            validas = [AssistantAction.model_validate(bruta) for bruta in brutas]
            with self._suite.lock:
                history = get_history(self._suite)
                before = history.capture_task(self._suite, project_id)
                stack=history.capture_stack(project_id)
                try:
                    result = self._suite.apply_assistant_proposal(
                        project_id,
                        AssistantApply(
                            expectedRevision=int(proposal.get("sourceRevision") or 0),
                            proposalId=str(proposal.get("proposalId") or "") or None,
                            actions=validas,
                        ),
                    )
                    label=None;group={}
                    if result.get('applied',True):
                        label=history.next_ai_label(project_id)
                        group=history.commit(self._suite,project_id,label,copy.deepcopy(before))
                except Exception as exc:
                    recovery,detail=self._recover_assisted(history,project_id,before,stack)
                    if recovery=='unchanged':raise
                    refresh_after_failure=True
                    if recovery=='failed':
                        history.block(project_id,'A recuperação da tarefa falhou. Histórico preservado e bloqueado; confira o projeto e reabra o aplicativo.')
                    message=('Alterações revertidas; gere uma nova proposta.' if recovery=='restored'
                             else f'Reversão automática não concluída: {detail} Histórico preservado e bloqueado; confira o projeto e reabra o aplicativo.')
                    problem='Falha de validação ao concluir a tarefa' if 'validation error' in str(exc) else str(exc)
                    raise EditorSuiteError('ASSISTANT_COMMIT_FAILED',f'{problem}. {message}',500) from exc
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            detail = str(exc)
            if "validation error" in detail and code!='ASSISTANT_COMMIT_FAILED':
                # Pydantic cru nao e mensagem de UI.
                detail = "A proposta tem campos invalidos; peca outra edicao."
            if self._project_id==project_id:
                self.errorOccurred.emit(f"Aplicar [{code}]: {detail}"[:600])
                if refresh_after_failure:self.projectChangedExternally.emit()
            return False
        applied = result.get("project", {}).get("revision")
        tail="Ctrl+Z desfaz tudo." if group else "Nenhuma alteração registrada."
        if self._project_id==project_id:
            message=(f"{label} aplicado na revisao {applied}. {tail}" if result.get('applied',True)
                     else 'A proposta já corresponde ao projeto. Nenhuma alteração necessária.')
            self._say("copilot",message)
            if self._proposal==proposal:
                self._proposal={};self.proposalChanged.emit()
            if result.get('applied',True):self.projectChangedExternally.emit()
        return True

    @Slot()
    def discardProposal(self) -> None:
        if self._proposal:
            self._say("copilot", "Proposta descartada. Nada foi alterado.")
        self._proposal = {}
        self.proposalChanged.emit()

    # -- polling ----------------------------------------------------------
    @Slot()
    def _poll(self) -> None:
        request=self._request;job_id=self._job_id
        if not job_id or not self._current_request(request):
            self._poller.stop();return
        try:job=self._suite.get_job(job_id)
        except Exception as exc:
            if self._current_request(request) and self._job_id==job_id:self._finish_failed(str(exc)[:300])
            return
        if not self._current_request(request) or self._job_id!=job_id:return
        if job.get('projectId',request['projectId'])!=request['projectId']:
            self._finish_failed('O pedido pertence a outro projeto. Gere outra proposta.');return
        message = str(job.get("message") or "")
        if message != self._status:
            self._status = message
            self.statusChanged.emit()
        if not self._current_request(request) or self._job_id!=job_id:return
        status = str(job.get("status") or "")
        if status not in TERMINAL_STATES:
            return
        self._poller.stop()
        if job.get('kind')=='assistant-autonomous':
            outcome=job.get('autonomousResult') or dict(ok=False,undone=False,
                error=(job.get('error') or {}).get('message') or message,steps=[])
            if job.get('cancelTooLate'):
                self._say('copilot','O pedido já havia sido concluído antes do cancelamento. Use Desfazer para revertê-lo.')
            self._on_autonomous_finished(request,outcome)
            return
        if status == "completed" and request['cancel'].is_set():
            self._say('copilot','Pedido cancelado. Nada foi alterado.');self._finish_request(request);return
        if status == "completed":
            result = job.get("result") or {}
            proposal = result.get("proposal") or {}
            self._proposal = {
                "proposalId": str(result.get("proposalId") or ""),
                "sourceRevision": int(result.get("sourceRevision") or 0),
                "reply": str(proposal.get("reply") or ""),
                "actions": list(proposal.get("actions") or []),
                "requiresReview": bool(result.get("requiresReview")),
                "reviewMessage": str(result.get("reviewMessage") or ""),
            }
            self.proposalChanged.emit()
            if not self._current_request(request):return
            self._say("copilot", self._proposal["reply"] or "Proposta pronta para revisao.")
            if not self._current_request(request):return
            if (request["mode"] == "automatico" and self._autonomy == "automatico" and self._proposal["actions"]
                    and not self._proposal["requiresReview"]):
                self.applyProposal()
            self._finish_request(request)
        elif status == "canceled":
            self._say("copilot", "Pedido cancelado. Nada foi alterado.")
            self._finish_request(request)
        else:
            error = job.get("error") or {}
            code=f"[{error['code']}] " if error.get('code') else ''
            self._finish_failed(code+str(error.get("message") or message or status)[:300])

    def _finish_failed(self, message: str) -> None:
        request=self._request
        if not self._current_request(request):return
        self._poller.stop()
        self._say("copilot", f"Nao consegui: {message}")
        try:
            from app.logging_setup import get_logger

            get_logger("copilot").error("pedido falhou: %s", message)
        except Exception:
            pass
        if self._current_request(request):
            self.errorOccurred.emit(message);self._finish_request(request)
