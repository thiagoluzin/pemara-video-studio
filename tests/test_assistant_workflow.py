"""Regressoes da refatoracao; nenhum modelo, rede ou GPU real e utilizado."""
import concurrent.futures
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

import ai_bridge
from ai_bridge import PemaraEditorSuite
from config import AiSettings
from editor_suite import (
    AssistantAction, AssistantApply, AssistantCreate, CaptionCreate, EditorSuite,
    EditorSuiteError, PreviewCreate, ProjectCreate, ProjectPatch, create_editor_router,
)
from editor_core.job_service import JobService
from media_tools import JobManager


@pytest.fixture
def suite(tmp_path):
    instance = PemaraEditorSuite(tmp_path / "editor")
    yield instance
    instance.shutdown()


def project(suite):
    return suite.create_project(ProjectCreate(name="Teste", width=320, height=240))


def wait_job(suite, job):
    # Folga para rodar sob xdist (varios workers disputando CPU): o job de
    # verdade termina em ms; 4 s era apertado e virava flake no gate paralelo.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        current = suite.get_job(job["jobId"])
        if current["status"] in {"completed", "failed", "canceled", "interrupted"}:
            return current
        time.sleep(.01)
    pytest.fail("Worker nao terminou")


def test_tools_and_editor_share_persistence_and_cancel(suite):
    tools = JobManager(suite.job_service)
    job = tools.create("convert", "", "Convertendo")
    tools.update(job["jobId"], status="running", percent=30, stage="Lendo")
    assert suite.get_job(job["jobId"])["progress"] == 30
    suite.cancel_job(job["jobId"])
    late = tools.update(job["jobId"], status="completed", result={"file": "late"})
    assert late["status"] == "canceled" and late["result"] is None
    restarted = JobService(suite.jobs_root)
    assert restarted.get(job["jobId"])["status"] == "canceled"


def test_restart_marks_incomplete_jobs(tmp_path):
    first = JobService(tmp_path)
    job = first.create("", "convert", "Na fila")
    second = JobService(tmp_path)
    assert second.get(job["jobId"])["status"] == "interrupted"
    assert first.update(job["jobId"], status="completed")["status"] == "interrupted"


def test_selected_model_is_used_without_changing_settings(suite, monkeypatch):
    p = project(suite)
    config = SimpleNamespace(initialized=True, ai=AiSettings(mode="local", provider="local-openai", model="one"))
    calls = []
    class Provider:
        def __init__(self, settings):
            self.settings = settings
        def chat_json(self, messages):
            calls.append(self.settings.model)
            return {"reply": "Proponho renomear", "summary": "Nome", "actions": [{"type": "rename_project", "name": "Novo"}]}
    monkeypatch.setattr(ai_bridge, "load_config", lambda: config)
    monkeypatch.setattr(ai_bridge, "is_configured", lambda *args: True)
    monkeypatch.setattr(ai_bridge, "build_provider", Provider)
    suite._model_cache.update(models=["one", "two"], at=time.time())
    result = suite.assist(p["projectId"], AssistantCreate(expectedRevision=1, instruction="Mude o nome", model="two"))
    assert calls == ["two"] and result["model"] == "two"
    assert config.ai.model == "one"
    assert suite.get_project(p["projectId"])["name"] == "Teste"


def test_analysis_does_not_modify_timeline(suite, monkeypatch, tmp_path):
    p = project(suite)
    monkeypatch.setattr(suite, "_resolve_offline_whisper_model", lambda: tmp_path)
    monkeypatch.setattr(suite, "_caption_audio_clips", lambda p: [{}])
    monkeypatch.setattr(suite, "_prepare_caption_audio", lambda *args: True)
    monkeypatch.setattr(suite, "_probe", lambda *args: {"duration": 2})
    monkeypatch.setattr(suite, "_transcribe_cpu", lambda *args, **kwargs: {"language": "pt", "segments": [{"start": 0, "end": 2, "text": "Texto da fala"}]})
    before = suite._project_path(p["projectId"]).read_bytes()
    job = suite.start_captions(p["projectId"], CaptionCreate(expectedRevision=1, source="project", mode="analyze"))
    result = wait_job(suite, job)
    assert result["status"] == "completed", result
    assert suite._project_path(p["projectId"]).read_bytes() == before
    assert suite._project_context(p)["transcript"] == "Texto da fala"
    suite.patch_project(p["projectId"], ProjectPatch(expectedRevision=1, name="Outra revisao"))
    assert suite.project_analysis(p["projectId"]) == {"analysis": None, "stale": True}


def test_word_granularity_cria_um_clipe_por_palavra(suite, monkeypatch, tmp_path):
    """Item 120: karaoke -- apply com granularity="word" cria um clipe por
    palavra (ASR stubado; worker, clip model e persistencia sao de verdade)."""
    p = project(suite)
    monkeypatch.setattr(suite, "_resolve_offline_whisper_model", lambda: tmp_path)
    monkeypatch.setattr(suite, "_caption_audio_clips", lambda project: [{}])
    monkeypatch.setattr(suite, "_prepare_caption_audio", lambda *args: True)
    monkeypatch.setattr(suite, "_probe", lambda *args: {"duration": 2})
    monkeypatch.setattr(
        suite,
        "_transcribe_cpu",
        lambda *args, **kwargs: {
            "language": "pt",
            "segments": [
                {
                    "start": 0.0,
                    "end": 1.0,
                    "text": "Hello world",
                    "words": [
                        {"start": 0.0, "end": 0.4, "text": "Hello", "probability": 0.9},
                        {"start": 0.4, "end": 1.0, "text": "world", "probability": 0.8},
                    ],
                },
                {
                    "start": 1.0,
                    "end": 2.0,
                    "text": "Um dois",
                    "words": [
                        {"start": 1.0, "end": 1.5, "text": "Um", "probability": 0.9},
                        {"start": 1.5, "end": 2.0, "text": "dois", "probability": 0.9},
                    ],
                },
            ],
        },
    )
    job = suite.start_captions(
        p["projectId"],
        CaptionCreate(
            expectedRevision=1, source="project", mode="apply", granularity="word"
        ),
    )
    result = wait_job(suite, job)
    assert result["status"] == "completed", result
    clips = [
        c for c in suite.get_project(p["projectId"])["clips"] if c.get("track") == "caption"
    ]
    assert [c["text"] for c in clips] == ["Hello", "world", "Um", "dois"]
    assert clips[0]["timelineStart"] == 0.0 and clips[0]["duration"] == 0.4
    assert clips[1]["timelineStart"] == 0.4 and clips[1]["duration"] == 0.6
    assert clips[2]["timelineStart"] == 1.0
    assert clips[3]["timelineStart"] == 1.5
    assert all(c.get("generatedBy") == "offline_cpu_asr" for c in clips)
    assert all(c.get("captionStyle") for c in clips)


def test_segment_granularity_um_clipe_por_frase(suite, monkeypatch, tmp_path):
    """Item 120: o padrao continua uma frase por clipe."""
    p = project(suite)
    monkeypatch.setattr(suite, "_resolve_offline_whisper_model", lambda: tmp_path)
    monkeypatch.setattr(suite, "_caption_audio_clips", lambda project: [{}])
    monkeypatch.setattr(suite, "_prepare_caption_audio", lambda *args: True)
    monkeypatch.setattr(suite, "_probe", lambda *args: {"duration": 2})
    monkeypatch.setattr(
        suite,
        "_transcribe_cpu",
        lambda *args, **kwargs: {
            "language": "pt",
            "segments": [
                {
                    "start": 0.0,
                    "end": 1.0,
                    "text": "Hello world",
                    "words": [
                        {"start": 0.0, "end": 0.4, "text": "Hello", "probability": 0.9},
                        {"start": 0.4, "end": 1.0, "text": "world", "probability": 0.8},
                    ],
                },
            ],
        },
    )
    job = suite.start_captions(
        p["projectId"],
        CaptionCreate(expectedRevision=1, source="project", mode="apply"),
    )
    result = wait_job(suite, job)
    assert result["status"] == "completed", result
    clips = [
        c for c in suite.get_project(p["projectId"])["clips"] if c.get("track") == "caption"
    ]
    assert [c["text"] for c in clips] == ["Hello world"]


def test_canceled_assistant_discards_late_result(suite, monkeypatch):
    p = project(suite)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    def assist(*args, **kwargs):
        entered.set()
        release.wait(15)
        return {"proposal": {"actions": []}}
    original = suite._finalize_job
    def finalize(job_id):
        original(job_id)
        finished.set()
    monkeypatch.setattr(suite, "assist", assist)
    monkeypatch.setattr(suite, "_finalize_job", finalize)
    job = suite.start_assistant(p["projectId"], AssistantCreate(expectedRevision=1, instruction="Teste"))
    try:
        assert entered.wait(10)
        suite.cancel_job(job["jobId"])
        assert suite.get_job(job["jobId"])["status"] == "canceled"
    finally:
        release.set()
        assert finished.wait(10)
    assert suite.get_job(job["jobId"])["result"] is None


def test_stored_proposal_is_bound_to_revision(suite, monkeypatch):
    monkeypatch.setattr(ai_bridge, "load_config", lambda: SimpleNamespace(ai=SimpleNamespace(mode="local")))
    p = project(suite)
    action = {"type": "rename_project", "name": "Proposta"}
    monkeypatch.setattr(suite, "assist", lambda *args, **kwargs: {"proposal": {"actions": [action]}})
    job = wait_job(suite, suite.start_assistant(p["projectId"], AssistantCreate(expectedRevision=1, instruction="Renomeie")))
    assert job["status"] == "completed"
    suite.patch_project(p["projectId"], ProjectPatch(expectedRevision=1, name="Edicao manual"))
    with pytest.raises(EditorSuiteError, match="projeto mudou"):
        suite.apply_assistant_proposal(p["projectId"], AssistantApply(expectedRevision=2, proposalId=job["jobId"], actions=[AssistantAction(**action)]))
    assert suite.get_project(p["projectId"])["name"] == "Edicao manual"


def test_preview_deduplicates_same_revision(suite, monkeypatch):
    p = project(suite)
    monkeypatch.setattr(threading.Thread, "start", lambda self: None)
    first = suite.start_preview(p["projectId"], PreviewCreate(expectedRevision=1))
    second = suite.start_preview(p["projectId"], PreviewCreate(expectedRevision=1))
    assert first["jobId"] == second["jobId"]
    suite.patch_project(p["projectId"], ProjectPatch(expectedRevision=1, name="Nova revisao"))
    third = suite.start_preview(p["projectId"], PreviewCreate(expectedRevision=2))
    assert third["jobId"] != first["jobId"]
    assert suite.get_job(first["jobId"])["status"] == "canceling"


def test_slow_legacy_assistant_does_not_block_other_routes(suite, monkeypatch):
    p = project(suite)
    entered, release = threading.Event(), threading.Event()
    def slow(*args):
        entered.set()
        release.wait(15)
        return {"ok": True}
    monkeypatch.setattr(suite, "assist", slow)
    app = FastAPI()
    app.include_router(create_editor_router(suite, is_internal_request=lambda request: True,
                                          forbidden_response=lambda: JSONResponse({}, status_code=403)))
    with TestClient(app) as client, concurrent.futures.ThreadPoolExecutor(2) as pool:
        future = pool.submit(client.post, f"/api/editor/projects/{p['projectId']}/assistant", json={"expectedRevision": 1, "instruction": "Teste"})
        try:
            assert entered.wait(10)
            response = pool.submit(client.get, f"/api/editor/projects/{p['projectId']}").result(timeout=1)
            assert response.status_code == 200
        finally:
            release.set()
            assert future.result(timeout=2).status_code == 200


def test_local_triage_does_not_hold_project_lock(suite, monkeypatch):
    from jev import JevDecision
    entered, release = threading.Event(), threading.Event()
    p = project(suite)
    def triage(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return JevDecision()
    monkeypatch.setattr(ai_bridge, 'triage_edit_request', triage)
    with concurrent.futures.ThreadPoolExecutor() as executor:
        future = executor.submit(suite.assist, p['projectId'],
                                 AssistantCreate(expectedRevision=1, instruction='renomear projeto para Novo'))
        try:
            assert entered.wait(5)
            assert suite.lock.acquire(timeout=1), 'Rede está segurando o lock do projeto'
            try:
                suite.patch_project(p['projectId'], ProjectPatch(expectedRevision=1, name='Editado durante consulta'))
            finally:
                suite.lock.release()
        finally:
            release.set()
        with pytest.raises(EditorSuiteError) as error:
            future.result(timeout=5)
        assert error.value.code == 'REVISION_CONFLICT'
