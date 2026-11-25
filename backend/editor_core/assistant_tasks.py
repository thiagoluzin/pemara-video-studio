"""Orquestracao assincrona de analise e propostas, sem editar por surpresa."""

from __future__ import annotations

import threading

from .common import AssistantAction, EditorSuiteError, _read_json


class AssistantTasksMixin:
    def start_autonomous(self,project_id,spec,propose=None):
        guard=getattr(self,'validate_assistant_enabled',None)
        if callable(guard):
            config=guard()
            seal=getattr(self,'_seal_assistant_request',None)
            if callable(seal):spec=seal(spec,config)
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            if any(j['kind'] in ('assistant','assistant-autonomous') and j['status'] in ('queued','running','canceling')
                   for j in self.job_service.list(project_id,None)):
                raise EditorSuiteError('ASSISTANT_BUSY','Já existe um pedido em processamento.',409)
            disclosure=getattr(self,'assistant_data_disclosure',lambda *args:None)(spec.providerContextToken)
            job=self._create_job(project_id,'assistant-autonomous','Planejamento autônomo na fila.')
            job=self._update_job(job['jobId'],sourceRevision=spec.expectedRevision)
            job=self._capture_job_request(job,project,spec.model_dump(exclude_none=True),disclosure)
        try:
            threading.Thread(target=self._autonomous_job_worker,args=(job['jobId'],project_id,spec,propose),
                             name='pemara-autonomous-'+job['jobId'][:8],daemon=True).start()
        except RuntimeError:
            self._update_job(job['jobId'],status='failed',message='Não foi possível iniciar a tarefa autônoma.',
                error={'code':'WORKER_START_FAILED','message':'Não foi possível iniciar a tarefa autônoma.'})
            raise
        return job

    def _autonomous_job_worker(self,jid,pid,spec,propose):
        from functools import partial
        from copilot.autonomous import default_propose,run_autonomous
        try:
            if self.job_service.is_canceled(jid):
                outcome=dict(ok=False,undone=True,rollbackStatus='unchanged',error='[TASK_CANCELED] Tarefa cancelada antes de iniciar.',steps=[])
            else:
                self._update_job(jid,status='running',progress=10,message='Planejando tarefa autônoma.')
                planner=propose or partial(default_propose,provider_context_token=spec.providerContextToken,expected_revision=spec.expectedRevision)
                def plan(*args):
                    actions=planner(*args)
                    self._update_job(jid,progress=60,message='Plano pronto; aplicando e conferindo a tarefa.')
                    return actions
                outcome=run_autonomous(self,pid,spec.instruction,propose=plan,is_canceled=lambda:self.job_service.is_canceled(jid),expected_revision=spec.expectedRevision)
        except Exception as exc:
            from app.log_safety import redact_text
            try:unchanged=self.get_project(pid)['revision']==spec.expectedRevision
            except Exception:unchanged=False
            # Exceptions escaping run_autonomous precede tool execution; tool
            # and recovery failures are returned as explicit outcomes there.
            outcome=dict(ok=False,undone=True,rollbackStatus='unchanged' if unchanged else 'not-started',
                taskNotStarted=True,
                error=redact_text(f"[{getattr(exc,'code','ERRO')}] {exc}")[:500],steps=[])
        from app.log_safety import redact_metadata
        outcome=redact_metadata(outcome)
        self._update_job(jid,status='completed' if outcome.get('ok') else 'failed',progress=100,
            message='Tarefa autônoma concluída.' if outcome.get('ok') else str(outcome.get('error') or 'Tarefa interrompida.'),
            autonomousResult=outcome,result=outcome if outcome.get('ok') else None,
            error=None if outcome.get('ok') else {'code':'AUTONOMOUS_FAILED','message':outcome.get('error'),
                'details':outcome.get('rollbackError') or outcome.get('rollbackStatus')})
        self._finalize_job(jid)

    def project_analysis(self, project_id, *, project=None):
        with self.lock:
            project = project if project is not None else self._load_project(project_id)
            records = []
            for path in (self._project_dir(project_id) / "analysis").glob("*.json"):
                try:
                    records.append(_read_json(path))
                except EditorSuiteError:
                    continue
            records.sort(key=lambda item: item.get("createdAt", ""), reverse=True)
            current = next((item for item in records if item.get("sourceRevision") == project.get("revision")
                            and item.get("source") == "project"), None)
            return {"analysis": current, "stale": bool(records) and current is None}

    def start_assistant(self, project_id, spec):
        if spec.apply:
            raise EditorSuiteError("REVIEW_REQUIRED", "Gere a proposta e revise antes de aplicar.")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            active = next((job for job in self.job_service.list(project_id,None)
                           if job["kind"] in {"assistant","assistant-autonomous"} and job["status"] in {"queued", "running","canceling"}), None)
            if active:
                raise EditorSuiteError("ASSISTANT_BUSY", "Ja existe uma proposta em processamento. Aguarde ou cancele.", 409)
            disclosure=getattr(self,'assistant_data_disclosure',lambda *args:None)(spec.providerContextToken)
            job = self._create_job(project_id, "assistant", "Preparando proposta de edicao.")
            job = self._update_job(job["jobId"], sourceRevision=spec.expectedRevision)
            job=self._capture_job_request(job,project,spec.model_dump(exclude_none=True),disclosure)
        try:
            threading.Thread(target=self._assistant_worker,args=(job['jobId'],project_id,spec),
                             name=f"pemara-assistant-{job['jobId'][:8]}",daemon=True).start()
        except RuntimeError:
            self._update_job(job['jobId'],status='failed',progress=100,message='Não foi possível iniciar o assistente.',
                             error={'code':'WORKER_START_FAILED','message':'Não foi possível iniciar o assistente.'})
            raise
        return job

    def _assistant_worker(self, job_id, project_id, spec):
        try:
            if self.job_service.is_canceled(job_id):
                return
            self._update_job(job_id, status="running", progress=10, message="Analisando o pedido. A timeline sera preservada.")
            response = self.assist(project_id, spec, job_id=job_id)
            with self.lock:
                if self.job_service.is_canceled(job_id):
                    return
                self._check_revision(self._load_project(project_id), spec.expectedRevision)
                response.update(proposalId=job_id, sourceRevision=spec.expectedRevision)
                self._update_job(job_id, status="completed", progress=100,
                                 message="Proposta pronta para revisao. Nada foi alterado.", result=response)
        except EditorSuiteError as exc:
            from app.log_safety import redact_metadata,redact_text
            self._update_job(job_id, status="failed", progress=100, message=redact_text(exc),
                             error={"code": exc.code, "message": redact_text(exc),"details":redact_metadata(exc.details)})
        except Exception:
            self._update_job(job_id, status="failed", progress=100, message="Nao foi possivel gerar a proposta.",
                             error={"code": "ASSISTANT_FAILED", "message": "Falha no assistente. Tente novamente."})
        finally:
            self._finalize_job(job_id)

    def validate_proposal_origin(self, project_id, spec):
        if not spec.proposalId:
            return
        job = self.get_job(spec.proposalId)
        if job["status"] != "completed" or job["kind"] != "assistant" or job["projectId"] != project_id:
            raise EditorSuiteError("INVALID_PROPOSAL", "Esta proposta nao esta disponivel para este projeto.", 409)
        result = job.get("result") or {}
        if result.get("sourceRevision") != spec.expectedRevision:
            raise EditorSuiteError("STALE_PROPOSAL", "O projeto mudou. Gere uma nova proposta antes de aplicar.", 409)
        stored = [AssistantAction.model_validate(action).model_dump(exclude_none=True)
                  for action in result.get("proposal", {}).get("actions", [])]
        requested = [action.model_dump(exclude_none=True) for action in spec.actions]
        if stored != requested:
            raise EditorSuiteError("INVALID_PROPOSAL", "As acoes diferem da proposta revisada.", 409)
