"""Fase 6: CopilotController — maquina de estados com suite fake (sem LLM).

O fluxo real (job async + proposta + apply atomico) e exercitado aqui de
forma determinista. Chamada viva ao provedor exige modelo local e fica
fora da suite rapida por decisao (rede/VRAM).
"""

from __future__ import annotations

import os
import sys
from threading import RLock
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

from desktop.controllers.copilot_controller import CopilotController  # noqa: E402


class FakeSuite:
    """Nucleo de mentira: job completa no 2o poll, apply ecoa revisao."""

    def __init__(self) -> None:
        self.lock = RLock()
        self.revision = 3
        self.jobs: dict = {}
        self.sent_specs: list = []
        self.applied: list = []
        self.canceled: list = []
        self.fail_next: str | None = None
        # Acoes que o "modelo" devolve. `None` = a proposta padrao; lista
        # vazia = o modelo respondeu so com texto (caso real e comum).
        self.acoes: list | None = None
        # Revisao de origem que o job devolve (o modelo pode devolver 0).
        self.source_revision: int | None = None

    def get_project(self, pid):
        return {"projectId": pid, "revision": self.revision}

    def start_assistant(self, pid, spec):
        assert spec.apply is False
        self.sent_specs.append(spec)
        self.jobs["job1"] = {
            "jobId": "job1",
            "status": "running",
            "polls": 0,
            "message": "Analisando.",
        }
        return {"jobId": "job1"}

    def get_job(self, job_id):
        job = self.jobs[job_id]
        if job_id in self.canceled:
            return {"jobId": job_id, "status": "canceled", "message": "Cancelado."}
        if self.fail_next:
            return {
                "jobId": job_id,
                "status": "failed",
                "message": self.fail_next,
                "error": {"message": self.fail_next},
            }
        job["polls"] += 1
        if job["polls"] >= 2:
            return {
                "jobId": job_id,
                "status": "completed",
                "message": "Pronta.",
                "result": {
                    "proposalId": "job1",
                    "sourceRevision": (
                        self.revision if self.source_revision is None else self.source_revision
                    ),
                    "proposal": {
                        "reply": "Vou adicionar um cartao.",
                        "actions": (
                            [{"type": "add_text", "text": "Oi", "start": 1.0, "duration": 2.0}]
                            if self.acoes is None
                            else list(self.acoes)
                        ),
                    },
                },
            }
        return {"jobId": job_id, "status": "running", "message": "Analisando."}

    def cancel_job(self, job_id):
        self.canceled.append(job_id)
        return {"ok": True}

    def apply_assistant_proposal(self, pid, spec):
        self.applied.append(spec)
        self.revision += 1
        return {"ok": True, "applied": True, "project": {"revision": self.revision}}

    def capabilities(self):
        return {
            "assistant": {
                "configured": True,
                "disabled": False,
                "providerLabel": "Fake",
                "model": "fake-1",
            }
        }


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def _wait_for(predicate, timeout_ms=8000):
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setInterval(100)
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timer.start()
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return predicate()


@pytest.fixture()
def ctl():
    _app()
    suite = FakeSuite()
    controller = CopilotController(suite)
    controller.setProjectId("proj1")
    return suite, controller


def test_propose_review_apply(ctl):
    suite, controller = ctl
    assert controller.sendInstruction("adiciona um cartao") is True
    assert controller.property("busy") is True
    assert _wait_for(lambda: not controller.property("busy"))
    proposal = controller.property("proposal")
    assert proposal["reply"] == "Vou adicionar um cartao."
    assert proposal["actions"][0]["type"] == "add_text"
    roles = [m["role"] for m in controller.property("messages")]
    assert roles == ["user", "copilot"]

    externals: list = []
    controller.projectChangedExternally.connect(lambda: externals.append(True))
    assert controller.applyProposal() is True
    assert externals == [True]
    assert controller.property("proposal") == {}
    assert len(suite.applied) == 1
    assert suite.applied[0].proposalId == "job1"
    texts = [m["text"] for m in controller.property("messages")]
    assert any("AI TASK #1" in t for t in texts)  # FASE 16: grupo unico


def test_proposta_sem_acoes_avisa_sem_erro_cru(ctl):
    """Modelo que responde so com texto: nada a aplicar, e EXPLICADO.

    Antes o `Aplicar` mandava lista vazia para o nucleo e o usuario recebia
    "1 validation error for AssistantApply ... List should have at least 1
    item" — erro de validador, sem instrucao nenhuma.
    """
    suite, controller = ctl
    suite.acoes = []
    erros: list[str] = []
    controller.errorOccurred.connect(erros.append)
    assert controller.sendInstruction("o que voce acha desse video?") is True
    assert _wait_for(lambda: not controller.property("busy"))
    assert controller.applyProposal() is False
    assert suite.applied == []
    assert erros and "nenhuma ação" in erros[-1]
    assert "validation error" not in erros[-1]
    assert controller.property("proposal") != {}  # o cartao continua na tela


def test_acao_invalida_recusa_lote_inteiro_sem_alterar_proposta(ctl):
    """Aplicar mantém o lote revisado inteiro, sem descartar uma ação."""
    suite, controller = ctl
    suite.acoes = [
        {"type": "add_text", "text": "Oi", "start": 1.0, "duration": 2.0},
        {"type": "voar_sobre_o_video"},
    ]
    assert controller.sendInstruction("faz duas coisas") is True
    assert _wait_for(lambda: not controller.property("busy"))
    before=controller.property('proposal')
    assert controller.applyProposal() is False
    assert suite.applied == [] and controller.property('proposal')==before


def test_todas_as_acoes_invalidas_nao_aplicam(ctl):
    suite, controller = ctl
    suite.acoes = [{"type": "voar_sobre_o_video"}]
    erros: list[str] = []
    controller.errorOccurred.connect(erros.append)
    assert controller.sendInstruction("faz algo impossivel") is True
    assert _wait_for(lambda: not controller.property("busy"))
    assert controller.applyProposal() is False
    assert suite.applied == []
    assert erros and "campos invalidos" in erros[-1]
    assert "validation error" not in erros[-1]


def test_revisao_de_origem_invalida_nao_mostra_pydantic_cru(ctl):
    """A proposta vem com `sourceRevision` 0: o validador do nucleo recusa.

    O usuario nao pode ver "1 validation error for AssistantApply" — foi
    exatamente esse texto que apareceu na tela ao clicar em Aplicar.
    """
    suite, controller = ctl
    suite.source_revision = 0
    erros: list[str] = []
    controller.errorOccurred.connect(erros.append)
    assert controller.sendInstruction("renomeia o projeto") is True
    assert _wait_for(lambda: not controller.property("busy"))
    assert controller.applyProposal() is False
    assert suite.applied == []
    assert erros and "campos invalidos" in erros[-1]
    assert "validation error" not in erros[-1]


def test_discard_e_guards(ctl):
    _suite, controller = ctl
    assert controller.sendInstruction("  ") is False
    assert controller.applyProposal() is False  # sem proposta
    controller.discardProposal()  # sem proposta: no-op seguro
    assert controller.sendInstruction("faz algo") is True
    assert controller.sendInstruction("outra coisa") is False  # busy barra
    assert _wait_for(lambda: not controller.property("busy"))
    controller.discardProposal()
    assert controller.property("proposal") == {}
    assert controller.applyProposal() is False


def test_cancel(ctl):
    _suite, controller = ctl
    assert controller.sendInstruction("demora") is True
    assert controller.cancelRequest() is True
    assert _wait_for(lambda: not controller.property("busy"))
    assert controller.property("proposal") == {}
    assert controller.property("messages")[-1]["text"].startswith("Pedido cancelado")


def test_automatico_aplica_sozinho(ctl):
    suite, controller = ctl
    assert controller.setAutonomy("automatico") is True
    assert controller.property("autonomy") == "automatico"
    assert controller.sendInstruction("faz") is True
    assert _wait_for(lambda: not controller.property("busy"))
    assert len(suite.applied) == 1
    assert controller.property("proposal") == {}


def test_autonomia_invalida_e_status(ctl):
    _suite, controller = ctl
    assert controller.setAutonomy("autonomo") is True  # FASE 24: liberado
    assert controller.setAutonomy("turbo") is False
    assert controller.setAutonomy("assistido") is True
    assert controller.property("autonomy") == "assistido"
    status = controller.assistantStatus()
    assert status == {
        "configured": True,
        "disabled": False,
        "providerLabel": "Fake",
        "model": "fake-1",
    }


def test_falha_do_job_vira_mensagem():
    _app()
    suite = FakeSuite()
    suite.fail_next = "Modelo indisponivel"
    controller = CopilotController(suite)
    controller.setProjectId("proj1")
    errors: list = []
    controller.errorOccurred.connect(errors.append)
    assert controller.sendInstruction("vai falhar") is True
    assert _wait_for(lambda: not controller.property("busy"))
    assert errors and "Modelo indisponivel" in errors[0]
    assert controller.property("proposal") == {}


def test_sem_projeto():
    _app()
    controller = CopilotController(FakeSuite())
    errors: list = []
    controller.errorOccurred.connect(errors.append)
    assert controller.sendInstruction("oi") is False
    assert errors


def test_copilot_qml_existe_e_respeita_regra():
    qml = REPO_ROOT / "desktop" / "qml" / "CopilotPanel.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "controller" in text
    assert "proposal" in text  # revisao antes de aplicar (secao 48)
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in text


def test_automatic_requires_review_then_explicit_apply(ctl, monkeypatch):
    suite, controller = ctl
    original = suite.get_job
    def reviewed(job_id):
        result = original(job_id)
        if 'result' in result:
            result['result'].update(requiresReview=True, reviewMessage='Confira esta proposta.')
        return result
    monkeypatch.setattr(suite, 'get_job', reviewed)
    controller.setAutonomy('automatico')
    assert controller.sendInstruction('renomear projeto para Festa')
    assert _wait_for(lambda: not controller.property('busy'))
    assert not suite.applied
    assert controller.property('proposal')['requiresReview']
    assert controller.applyProposal()
    assert len(suite.applied) == 1
