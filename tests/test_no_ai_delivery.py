"""Manual mode must not enqueue model probes or advertise stale models."""
from types import SimpleNamespace
import pytest
from app.bootstrap import create_suite, shutdown_suite


def test_no_ai_returns_no_models_and_does_not_start_a_probe(tmp_path, monkeypatch):
    import ai_bridge
    suite = create_suite(tmp_path/'data')
    monkeypatch.setattr(ai_bridge, 'load_config', lambda: SimpleNamespace(ai=SimpleNamespace(mode='none')))
    suite._model_cache['models'] = ['stale-model-from-local-mode']
    def forbidden():
        raise AssertionError('A model probe was started in no-AI mode')
    monkeypatch.setattr(suite, '_refresh_models_async', forbidden)
    try:
        assert suite._ollama_models() == []
    finally:
        shutdown_suite(suite)


def test_no_ai_refusal_explains_the_choice_without_claiming_hardware_failure(tmp_path, monkeypatch):
    import ai_bridge
    from editor_suite import EditorSuiteError
    suite = create_suite(tmp_path/'data')
    monkeypatch.setattr(ai_bridge, 'load_config', lambda: SimpleNamespace(ai=SimpleNamespace(mode='none')))
    monkeypatch.setattr(ai_bridge, 'is_configured', lambda _cfg: True)
    try:
        with pytest.raises(EditorSuiteError) as caught:
            suite._provider()
        assert caught.value.code == 'AI_DISABLED'
        assert 'desligada' in str(caught.value) and 'coube' not in str(caught.value)
    finally:
        shutdown_suite(suite)


@pytest.mark.parametrize('autonomy', ['assistido','autonomo'])
def test_no_ai_refuses_controller_dispatch_without_jobs_or_worker(tmp_path, monkeypatch, autonomy):
    import ai_bridge
    from PySide6.QtGui import QGuiApplication
    from desktop.controllers.copilot_controller import CopilotController
    from editor_suite import ProjectCreate
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    suite = create_suite(tmp_path/'data')
    monkeypatch.setattr(ai_bridge, 'load_config', lambda: SimpleNamespace(ai=SimpleNamespace(mode='none')))
    pid = suite.create_project(ProjectCreate(name='Manual'))['projectId']
    controller = CopilotController(suite)
    controller.setProjectId(pid)
    controller.setAutonomy(autonomy)
    def forbidden(*args, **kwargs):
        raise AssertionError('Disabled AI dispatched work')
    monkeypatch.setattr(suite, '_create_job', forbidden)
    monkeypatch.setattr(controller, '_send_autonomous', forbidden)
    errors=[]
    controller.errorOccurred.connect(errors.append)
    try:
        assert not controller.sendInstruction('aumentar volume')
        assert errors and 'AI_DISABLED' in errors[0]
        assert not controller.busy and not controller.messages and not suite.list_jobs(pid)
    finally:
        controller._poller.stop()
        shutdown_suite(suite)


def test_no_ai_core_refuses_before_job_creation_or_triage(tmp_path, monkeypatch):
    import ai_bridge
    from editor_suite import AssistantCreate, EditorSuiteError, ProjectCreate
    suite = create_suite(tmp_path/'data')
    monkeypatch.setattr(ai_bridge, 'load_config', lambda: SimpleNamespace(ai=SimpleNamespace(mode='none')))
    pid = suite.create_project(ProjectCreate(name='Manual'))['projectId']
    spec = AssistantCreate(expectedRevision=suite.get_project(pid)['revision'], instruction='editar')
    def forbidden(*args, **kwargs):
        raise AssertionError('Disabled AI created a job or interpreted a prompt')
    monkeypatch.setattr(suite, '_create_job', forbidden)
    monkeypatch.setattr(ai_bridge, 'triage_edit_request', forbidden)
    try:
        with pytest.raises(EditorSuiteError) as queued:
            suite.start_assistant(pid,spec)
        assert queued.value.code == 'AI_DISABLED'
        with pytest.raises(EditorSuiteError) as direct:
            suite.assist(pid,spec)
        assert direct.value.code == 'AI_DISABLED' and not suite.list_jobs(pid)
    finally:
        shutdown_suite(suite)
