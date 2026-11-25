"""Testes da triagem Jev/fallback: sem rede, sem chave, sem GPU."""
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import pytest  # noqa: E402

import ai_bridge  # noqa: E402
from ai_bridge import PemaraEditorSuite  # noqa: E402
from config import AiSettings  # noqa: E402
from editor_suite import AssistantCreate, ProjectCreate  # noqa: E402
from jev import (  # noqa: E402
    budget_for,
    filter_hallucinated_actions,
    triage_edit_request,
)


def test_empty_short_circuits_without_llm():
    d = triage_edit_request("")
    assert d.short_circuit is True
    assert d.route == "clarify"
    assert d.via == "local-rules"


def test_trivial_gets_small_budget():
    d = triage_edit_request("renomear projeto para festa")
    assert d.complexity == "trivial"
    assert (d.temperature, d.max_tokens, d.max_actions) == budget_for("trivial")
    assert d.needs_transcript is False
    assert d.high_risk is False


def test_caption_needs_transcript_and_verify():
    d = triage_edit_request("colocar legenda no video")
    assert d.needs_transcript is True
    assert d.route == "transcribe_first"
    # Pedido claro + transcricao antes do LLM: o risco cai sem precisar de
    # guarda extra. Vago ("legenda ai") continuaria high_risk.
    assert d.high_risk is False
    assert triage_edit_request("legenda ai").high_risk is True


def test_destructive_is_high_risk_verify():
    d = triage_edit_request("deletar tudo e reconhecer pessoas na cena")
    assert d.high_risk is True
    assert d.route == "verify"
    assert d.max_actions == budget_for("architectural")[2]


def test_filter_drops_unknown_clip_ids():
    actions = [
        {"type": "set_volume", "clipId": "real-1", "volume": 0.5},
        {"type": "set_volume", "clipId": "inventado-xyz", "volume": 0.5},
        {"type": "add_text", "text": "oi", "start": 0, "duration": 2},
        {"type": "rename_project", "name": "Novo"},
    ]
    kept, dropped = filter_hallucinated_actions(actions, {"real-1"})
    assert dropped == 1
    assert len(kept) == 3
    assert all(
        a.get("clipId") in (None, "real-1") or a["type"] in ("add_text", "rename_project")
        for a in kept
    )


def test_local_rules_ignore_environment_key_and_never_call_network(monkeypatch):
    import urllib.request

    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only-not-a-credential")

    def forbidden(*args, **kwargs):
        raise AssertionError("a triagem local tentou acessar a rede")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    d = triage_edit_request("aumentar volume do clipe")
    assert d.via == "local-rules"
    assert d.reason == "local-rules"
    assert d.latency_ms == 0


@pytest.fixture
def suite(tmp_path):
    instance = PemaraEditorSuite(tmp_path / "editor")
    yield instance
    instance.shutdown()


def test_assist_barra_clipid_alucinado_e_registra_tev(tmp_path, suite, monkeypatch):
    """Prova do ganho anti-alucinacao de ponta a ponta no editor de video."""
    project = suite.create_project(ProjectCreate(name="Teste", width=320, height=240))
    config = SimpleNamespace(
        initialized=True,
        ai=AiSettings(mode="local", provider="local-openai", model="one"),
    )

    class FakeProvider:
        def __init__(self, settings):
            self.settings = settings

        def chat_json(self, messages):
            clips = suite.get_project(project["projectId"])["clips"]
            real = clips[0]["clipId"] if clips else "sem-clipe"
            return {
                "reply": "Proponho ajuste",
                "summary": "Volume",
                # 1 acao valida + 1 com clipId inventado pelo "LLM".
                "actions": [
                    {"type": "rename_project", "name": "Novo"},
                    {"type": "set_volume", "clipId": real, "volume": 0.5},
                    {"type": "set_volume", "clipId": "clip-inventado-xyz", "volume": 0.5},
                ],
            }

    monkeypatch.setattr(ai_bridge, "load_config", lambda: config)
    monkeypatch.setattr(ai_bridge, "is_configured", lambda *args: True)
    monkeypatch.setattr(ai_bridge, "build_provider", FakeProvider)
    suite._model_cache.update(models=["one"], at=time.time())

    result = suite.assist(
        project["projectId"],
        AssistantCreate(expectedRevision=1, instruction="aumentar volume do clipe", apply=True),
    )
    kept_ids = [a.get("clipId") for a in result["proposal"]["actions"]]
    assert "clip-inventado-xyz" not in kept_ids
    assert result["jev"]["dropped_invalid"] >= 1
    assert result["jev"]["via"] == "local-rules"
    assert result["requiresReview"] and not result["applied"]
    assert suite.get_project(project["projectId"])["name"] == "Teste"
    # Acoes sem clipId (rename) sempre sobrevivem ao filtro.
    assert any(a["type"] == "rename_project" for a in result["proposal"]["actions"])


def test_missing_clip_id_is_rejected():
    kept, dropped = filter_hallucinated_actions([{'type': 'delete_clip'}], {'real'})
    assert kept == [] and dropped == 1

