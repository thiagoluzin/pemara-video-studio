"""FASE 24 (rapida): autonomia — plano, execucao, observer e recovery.

Suite real (texto nao exige asset); propose injetada (deterministica).
Sem LLM, sem rede.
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
QtCore = pytest.importorskip("PySide6.QtCore")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.autonomous import build_plan, execute_plan, run_autonomous  # noqa: E402
from desktop.controllers.copilot_controller import CopilotController  # noqa: E402
from editor_suite import EditorSuiteError, ProjectCreate  # noqa: E402


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


@pytest.fixture()
def suite(tmp_path):
    _app()
    core = create_suite(tmp_path / "editor_suite")
    pid = core.create_project(ProjectCreate(name="AUTO"))["projectId"]
    yield core, pid
    shutdown_suite(core)


def _propose_two_cards(_suite, _pid, _instruction):
    return [
        {
            "tool": "timeline.add_clip",
            "args": {"track": "text", "text": "Um", "timelineStart": 0.0, "duration": 1.0},
        },
        {
            "tool": "timeline.add_clip",
            "args": {"track": "text", "text": "Dois", "timelineStart": 2.0, "duration": 1.0},
        },
    ]


def test_plano_valida_ferramentas():
    assert len(build_plan(_propose_two_cards(None, "", ""))) == 2
    with pytest.raises(EditorSuiteError) as exc:
        build_plan([{"tool": "timeline.voar", "args": {}}])
    assert exc.value.code == "UNKNOWN_TOOL"
    with pytest.raises(EditorSuiteError) as exc2:
        build_plan([])
    assert exc2.value.code == "EMPTY_PLAN"


def test_execute_observe_grupo_unico(suite):
    core, pid = suite
    result = run_autonomous(core, pid, "edite", propose=_propose_two_cards)
    assert result["ok"] is True and result["undone"] is False
    assert result["label"] == "AI TASK #1"
    assert result["observed"]["clipsAfter"] == 2
    assert len(core.get_project(pid)["clips"]) == 2


def test_recovery_restaura_tudo(suite):
    core, pid = suite

    def propose_bad(_suite, _pid, _instruction):
        # Ferramenta valida, mas o segundo passo falha em runtime:
        # Planner aprova, Executor quebra, Recovery restaura.
        return [
            {
                "tool": "timeline.add_clip",
                "args": {"track": "text", "text": "Ok", "timelineStart": 0.0, "duration": 1.0},
            },
            {"tool": "timeline.remove_clip", "args": {"clipId": "inexistente"}},
        ]

    result = run_autonomous(core, pid, "quebre", propose=propose_bad)
    assert result["ok"] is False and result["undone"] is True
    assert core.get_project(pid)["clips"] == []  # sem sujeira


def test_plano_rejeita_desconhecida_antes_de_mutar(suite):
    core, pid = suite

    def propose_unknown(_suite, _pid, _instruction):
        return [{"tool": "timeline.voar", "args": {}}]

    with pytest.raises(EditorSuiteError) as exc:
        run_autonomous(core, pid, "voe", propose=propose_unknown)
    assert exc.value.code == "UNKNOWN_TOOL"
    assert core.get_project(pid)["clips"] == []


def test_cancel_antes_do_primeiro_passo(suite):
    core, pid = suite
    result = run_autonomous(
        core, pid, "cancele", propose=_propose_two_cards, is_canceled=lambda: True
    )
    assert result["ok"] is False and result["undone"] is True
    assert core.get_project(pid)["clips"] == []


def test_controller_autonomo_ponta_a_ponta(suite, monkeypatch):
    from types import SimpleNamespace
    import ai_bridge
    monkeypatch.setattr(ai_bridge, 'load_config', lambda: SimpleNamespace(ai=SimpleNamespace(mode='local')))
    _app()
    core, pid = suite
    controller = CopilotController(core)
    controller.setProjectId(pid)
    controller.autonomous_propose = _propose_two_cards
    assert controller.setAutonomy("autonomo") is True
    externals: list = []
    controller.projectChangedExternally.connect(lambda: externals.append(True))
    assert controller.sendInstruction("edite esta aula") is True
    deadline = __import__("time").time() + 15
    while controller.property("busy") and __import__("time").time() < deadline:
        QtGui.QGuiApplication.processEvents()
        __import__("time").sleep(0.05)
    assert controller.property("busy") is False
    # Sinais cross-thread sao queued: garante entrega apos o termino.
    for _ in range(20):
        QtGui.QGuiApplication.processEvents()
        __import__("time").sleep(0.05)
        if externals:
            break
    assert externals == [True]
    texts = [m["text"] for m in controller.property("messages")]
    assert any("AI TASK #1" in t for t in texts)
    assert len(core.get_project(pid)["clips"]) == 2
    # Undo desfaz o grupo inteiro (secao 51).
    from copilot.task_groups import get_history

    get_history(core).undo(core, pid)
    assert core.get_project(pid)["clips"] == []


def test_autonomous_respects_review_required(suite, monkeypatch):
    core, pid = suite
    monkeypatch.setattr(core, 'assist', lambda *args: {
        'requiresReview': True,
        'proposal': {'actions': [{'type': 'rename_project', 'name': 'Changed'}]},
    })
    before = core.get_project(pid)
    with pytest.raises(EditorSuiteError, match='revisão'):
        run_autonomous(core, pid, 'renomear projeto para Changed')
    assert core.get_project(pid) == before
