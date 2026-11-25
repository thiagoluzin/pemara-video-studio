"""Ciclo de vida compartilhado dos trabalhos do editor e das ferramentas."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

from .common import (
    EditorSuiteError, TERMINAL_JOB_STATES, _atomic_json, _clone,
    _now_iso, _read_json, _safe_id,
)


class _MediaSlots(threading.BoundedSemaphore):
    def __init__(self,condition):
        super().__init__(2)
        self.queue_condition=condition

    def release(self,n=1):
        super().release(n)
        with self.queue_condition:self.queue_condition.notify_all()


class JobService:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else None
        self.lock = threading.RLock()
        self.process_lock = threading.RLock()
        self.processes = {}
        self._media_condition = threading.Condition()
        self._media_waiters = []
        self._closing = False
        self.media_slots = _MediaSlots(self._media_condition)
        self._memory = {}
        if self.root:
            self.root.mkdir(parents=True, exist_ok=True)
        self.mark_interrupted()

    def path(self, job_id):
        return self.root / f"{_safe_id(job_id, 'Job')}.json"

    def _read(self, job_id):
        _safe_id(job_id, "Job")
        if self.root:
            return _read_json(self.path(job_id))
        if job_id not in self._memory:
            raise EditorSuiteError("NOT_FOUND", "Tarefa nao encontrada.", 404)
        return _clone(self._memory[job_id])

    def _write(self, job):
        if self.root:
            _atomic_json(self.path(job["jobId"]), job)
        else:
            self._memory[job["jobId"]] = _clone(job)

    def create(self, project_id, kind, message):
        now = _now_iso()
        job = dict(jobId=uuid.uuid4().hex, projectId=project_id, kind=kind,
                   status="queued", progress=0, percent=0, message=message,
                   stage=message, createdAt=now, updatedAt=now,
                   cancelRequested=False, error=None, result=None)
        with self.lock:
            self._write(job)
        return _clone(job)

    def get(self, job_id):
        with self.lock:
            return self._read(job_id)

    def update(self, job_id, **changes):
        with self.lock:
            job = self._read(job_id)
            # Um worker atrasado nunca ressuscita um trabalho terminal.
            if job["status"] in TERMINAL_JOB_STATES:
                return job
            if job.get("cancelRequested") or job["status"] == "canceling":
                outcome=changes.get('autonomousResult')
                if job.get('kind')=='assistant-autonomous' and isinstance(outcome,dict):
                    # A committed task cannot be relabelled as undone by a late
                    # cancellation; failed recovery must remain visibly failed.
                    if outcome.get('ok'):
                        changes.update(status='completed',cancelTooLate=True)
                    elif outcome.get('undone'):
                        changes.update(status='canceled')
                    else:
                        changes.update(status='failed')
                elif changes.get("status") in TERMINAL_JOB_STATES:
                    changes.update(status="canceled", result=None, error=None,
                                   message="Tarefa cancelada.", progress=100)
                else:
                    changes.update(status="canceling", message="Cancelando...")
            if "percent" in changes and "progress" not in changes:
                changes["progress"] = changes["percent"]
            if "stage" in changes and "message" not in changes:
                changes["message"] = changes["stage"]
            job.update(changes)
            job["percent"] = job["progress"] = max(0, min(100, int(job.get("progress", 0))))
            job["stage"] = job["message"]
            job["updatedAt"] = _now_iso()
            self._write(job)
            return _clone(job)

    def list(self, project_id="", limit=50):
        with self.lock:
            if self.root:
                items = []
                for path in self.root.glob("*.json"):
                    try:
                        items.append(_read_json(path))
                    except EditorSuiteError:
                        continue
            else:
                items = list(self._memory.values())
            if project_id:
                items = [job for job in items if job.get("projectId") == project_id]
            items.sort(key=lambda job: job.get("createdAt", ""), reverse=True)
            return _clone(items if limit is None else items[:max(1, int(limit))])

    def mark_interrupted(self):
        for job in self.list(limit=None):
            if job["status"] not in TERMINAL_JOB_STATES:
                self.update(job["jobId"], status="interrupted", queuePosition=0, message="Interrompido ao reiniciar o editor.")

    def cancel(self, job_id):
        job = self.update(job_id, status="canceling", cancelRequested=True, message="Cancelando...")
        self.kill_process(job_id)
        with self._media_condition:self._media_condition.notify_all()
        # A chamada de IA pode estar em I/O sem processo cancelavel. Descartar
        # o resultado de imediato permite seguir editando sem esperar o timeout.
        if job.get("kind") == "assistant" and job["status"] == "canceling":
            job = self.update(job_id, status="canceled", progress=100, result=None)
        return job

    def is_canceled(self, job_id):
        job = self.get(job_id)
        return job.get("cancelRequested", False) or job["status"] in {"canceling", "canceled", "interrupted"}

    def register_process(self, job_id, process):
        with self.process_lock:
            self.processes[job_id] = process
        if self._closing or self.is_canceled(job_id):
            self.kill_process(job_id)

    def start_process(self, job_id, factory, *args, **kwargs):
        """Create and publish ownership under the shutdown collection lock.

        The factory preserves each worker's process class, flags and pipes.
        Cancellation can arrive while the OS creates the child; registration
        checks it again before releasing this lock.
        """
        with self.process_lock:
            job = self.get(job_id)
            if self._closing or job['status'] in TERMINAL_JOB_STATES or job.get('cancelRequested'):
                raise EditorSuiteError('JOB_INTERRUPTED', 'A tarefa foi encerrada antes de iniciar o processo.', 409)
            previous = self.processes.get(job_id)
            if previous is not None and previous.poll() is None:
                raise EditorSuiteError('JOB_PROCESS_ACTIVE', 'A tarefa ainda tem um processo ativo.', 409)
            process = factory(*args, **kwargs)
            try:
                self.register_process(job_id, process)
            except BaseException:
                # A storage/read error after Popen must not orphan the child.
                try:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=3)
                finally:
                    self.processes.pop(job_id, None)
                raise
            return process

    def unregister_process(self, job_id):
        with self.process_lock:
            self.processes.pop(job_id, None)

    def register_auxiliary_process(self,process):
        token='aux_'+uuid.uuid4().hex
        with self.process_lock:self.processes[token]=process
        if self._closing:self.kill_process(token)
        return token

    def kill_process(self, job_id):
        with self.process_lock:
            process = self.processes.get(job_id)
            if process is not None and process.poll() is None:
                try:
                    process.terminate()
                except (OSError, ValueError):
                    pass

    def finalize(self, job_id):
        try:
            job = self.get(job_id)
        except EditorSuiteError as exc:
            if exc.code == "NOT_FOUND":
                return  # O armazenamento pode ter sido removido apos o encerramento.
            raise
        if job["status"] not in TERMINAL_JOB_STATES:
            self.update(job_id, status="failed", progress=100,
                        message="O trabalho terminou sem resultado.",
                        error={"code": "JOB_ABORTED", "message": "Trabalho interrompido."})

    def enter_media(self, job_id):
        # FIFO of requests reaching this gate, shared by render and tools.
        # A worker keeps its ticket through timed waits; semaphore polling
        # alone can let a newer job repeatedly overtake an older one.
        with self._media_condition:
            self._media_waiters.append(job_id)
            try:
                while True:
                    if self._closing:
                        self.update(job_id,status='interrupted',queuePosition=0,message='Interrompido ao encerrar o editor.')
                        return False
                    if self.is_canceled(job_id):
                        self.update(job_id,queuePosition=0)
                        self.finalize(job_id)
                        return False
                    if self._media_waiters[0]==job_id and self.media_slots.acquire(blocking=False):
                        try:self.update(job_id,queuePosition=0)
                        except BaseException:
                            self.media_slots.release()
                            raise
                        return True
                    position=self._media_waiters.index(job_id)+1
                    if self.get(job_id).get('queuePosition')!=position:self.update(job_id,queuePosition=position)
                    self._media_condition.wait(.1)
            finally:
                self._media_waiters.remove(job_id)
                for index,waiting in enumerate(self._media_waiters):self.update(waiting,queuePosition=index+1)
                self._media_condition.notify_all()

    def shutdown(self, timeout=3.0):
        with self._media_condition:
            self._closing = True
            self._media_condition.notify_all()
        with self.process_lock:
            victims = list(self.processes.items())
        for job_id, _process in victims:
            self.kill_process(job_id)
        deadline = time.monotonic() + timeout
        for job_id, process in victims:
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except Exception:
                if process.poll() is None:
                    process.kill()
            self.unregister_process(job_id)
        self.mark_interrupted()
        return len(victims)
