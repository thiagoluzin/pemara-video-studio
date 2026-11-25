"""FASE 11: JobsController — painel sobre o JobService (suite rapida).

Render real aparecendo na lista e coberto em `test_export_desktop.py`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from desktop.controllers.jobs_controller import JobsController  # noqa: E402


class FakeJobs:
    def __init__(self) -> None:
        self.items = [
            {
                "jobId": "a",
                "kind": "render",
                "status": "running",
                "progress": 42,
                "message": "Exportando.",
            },
            {
                "jobId": "b",
                "kind": "assistant",
                "status": "completed",
                "progress": 100,
                "message": "Pronta.",
            },
        ]
        self.canceled: list = []

    def list_jobs(self, project_id, limit=50):
        assert project_id == "proj1"
        return [dict(job) for job in self.items]

    def cancel_job(self, job_id):
        self.canceled.append(job_id)
        for job in self.items:
            if job["jobId"] == job_id:
                job["status"] = "canceled"
        return {"ok": True}


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_lista_progresso_e_contador():
    _app()
    ctl = JobsController(FakeJobs())
    assert ctl.property("jobs") == [] and ctl.property("activeCount") == 0
    ctl.setProjectId("proj1")
    assert len(ctl.property("jobs")) == 2
    assert ctl.property("activeCount") == 1
    assert ctl.property("jobs")[0]["progress"] == 42


def test_cancel_atualiza():
    _app()
    fake = FakeJobs()
    ctl = JobsController(fake)
    ctl.setProjectId("proj1")
    assert ctl.cancelJob("a") is True
    assert fake.canceled == ["a"]
    assert ctl.property("activeCount") == 0


def test_sem_projeto_e_erro():
    _app()

    class Broken:
        def list_jobs(self, pid, limit=50):
            raise RuntimeError("disco sumiu")

    ctl = JobsController(Broken())
    errors: list = []
    ctl.errorOccurred.connect(errors.append)
    ctl.setProjectId("proj1")
    assert ctl.property("jobs") == [] and errors


def test_jobs_qml_existe_e_respeita_regra():
    qml = REPO_ROOT / "desktop" / "qml" / "JobsPanel.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "controller" in text and "ProgressBar" in text
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in text
    main = (REPO_ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert "JobsPanel" in main and "jobsController" in main
