"""Adaptador do nucleo para o servico unico de tarefas."""


class JobsMixin:
    def _capture_job_request(self, job, project, request, disclosure=None):
        from .job_replay import capture
        return capture(self,job,project,request,disclosure)

    def retry_job(self, project_id, job_id):
        from .job_replay import replay
        return replay(self,project_id,job_id)

    def _job_path(self, job_id):
        return self.job_service.path(job_id)

    def _mark_interrupted_jobs(self):
        self.job_service.mark_interrupted()

    def _create_job(self, project_id, kind, message):
        return self.job_service.create(project_id, kind, message)

    def _update_job(self, job_id, **changes):
        return self.job_service.update(job_id, **changes)

    def _finalize_job(self, job_id):
        self.job_service.finalize(job_id)

    def get_job(self, job_id):
        return self.job_service.get(job_id)

    def list_jobs(self, project_id="", limit=50):
        return self.job_service.list(project_id, min(200, limit))

    def cancel_job(self, job_id):
        job = self.job_service.cancel(job_id)
        child = job.get("childJobId")
        if child:
            self.job_service.cancel(child)
        return job

    def _kill_process(self, job_id):
        self.job_service.kill_process(job_id)

    def register_process(self, job_id, process):
        self.job_service.register_process(job_id, process)

    def start_process(self, job_id, factory, *args, **kwargs):
        return self.job_service.start_process(job_id, factory, *args, **kwargs)

    def unregister_process(self, job_id):
        self.job_service.unregister_process(job_id)

    def shutdown(self, timeout=3.0):
        return self.job_service.shutdown(timeout)
