"""FASE 23 (rapida): bridge de video IA — sonda honesta, sem geracao fake.

A sonda fala com portas/HTTP locais; aqui `_tcp_open`/`_http_json` sao
substituidos por funcoes deterministicas para o teste ser HERMETICO e
instantaneo (antes ele esperava timeouts de rede reais).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engines.ai import bridge  # noqa: E402
from engines.ai.bridge import probe_all, probe_comfyui, probe_custom  # noqa: E402

_ENDPOINTS = (
    "PVS_COMFYUI_ENDPOINT",
    "PVS_H3_ENDPOINT",
    "PVS_LTX_ENDPOINT",
    "PVS_WAN_ENDPOINT",
)


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch):
    monkeypatch.setattr(bridge, "_tcp_open", lambda *args, **kwargs: False)
    monkeypatch.setattr(bridge, "_http_json", lambda *args, **kwargs: None)
    for var in _ENDPOINTS:
        monkeypatch.delenv(var, raising=False)


def test_probe_all_estrutura():
    result = probe_all()
    assert set(result) == {"comfyui", "h3", "ltx", "wan"}
    for _name, info in result.items():
        assert set(info) >= {"available"}
        if not info["available"]:
            assert info.get("reason")


def test_comfyui_fechado_e_env(monkeypatch):
    info = probe_comfyui("http://127.0.0.1:9")
    assert info["available"] is False
    info = probe_custom("h3", "PVS_H3_TESTE_INEXISTENTE", (9,))
    assert info["available"] is False and "PVS_H3_TESTE_INEXISTENTE" in info["reason"]
    monkeypatch.setenv("PVS_H3_TESTE_INEXISTENTE", "http://127.0.0.1:9")
    info = probe_custom("h3", "PVS_H3_TESTE_INEXISTENTE", (9,))
    assert info["available"] is False  # endpoint nao responde
