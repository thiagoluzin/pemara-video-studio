"""Itens 416/417: diagnosticos de audio (parser) e de plugins (contagens)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from fastapi import FastAPI  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.diagnostics_tools import (  # noqa: E402
    parse_decoders,
    parse_dshow_devices,
)
from editor_suite import create_editor_router  # noqa: E402


def test_parse_dshow_devices():
    texto = (
        '[dshow @ 0x1] "Microfone (USB Audio)" (audio)\n'
        '[dshow @ 0x1]   Alternative name "@device_cm_..."\n'
        '[dshow @ 0x1] "Webcam HD" (video)\n'
        '[dshow @ 0x1] "Microfone (USB Audio)" (audio)\n'
    )
    achados = parse_dshow_devices(texto)
    assert {"name": "Microfone (USB Audio)", "kind": "audio"} in achados
    assert {"name": "Webcam HD", "kind": "video"} in achados
    assert len(achados) == 2  # o duplicado nao entra


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def test_plugin_diagnostics_conta_registros(suite):
    info = suite.plugin_diagnostics()
    assert info["ok"] is True
    assert info["videoEffects"] > 0
    assert info["transitions"] > 0
    assert info["audioEffects"] > 0
    assert info["count"] >= info["videoEffects"]


def test_audio_diagnostics_nao_derruba(suite):
    info = suite.audio_diagnostics()
    assert "ok" in info and "devices" in info
    assert isinstance(info["devices"], list)


def test_parse_decoders_le_as_linhas():
    texto = (
        "Decoders:\n"
        " V..... prores               Apple ProRes\n"
        " A..... aac                  AAC\n"
        " Not a decoder line\n"
    )
    nomes = parse_decoders(texto)
    assert "prores" in nomes and "aac" in nomes
    assert "Not" not in nomes


def test_camera_formats_relata_suporte(suite):
    info = suite.camera_formats()
    assert "formats" in info
    if not info.get("ok"):
        pytest.skip("FFmpeg ausente")
    codecs = {f["codec"] for f in info["formats"]}
    assert "prores" in codecs
    assert all(isinstance(f["supported"], bool) for f in info["formats"])


def test_rotas_de_diagnostico_respondem(suite):
    """O contrato HTTP das rotas novas (nao so o metodo do mixin)."""
    router = create_editor_router(
        suite,
        is_internal_request=lambda request: request.headers.get("x-internal") == "1",
        forbidden_response=lambda: JSONResponse(status_code=403, content={"ok": False}),
    )
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    interno = {"x-internal": "1"}

    audio = client.get("/api/editor/diagnostics/audio", headers=interno)
    assert audio.status_code == 200, audio.text
    assert "devices" in audio.json()

    plugins = client.get("/api/editor/diagnostics/plugins", headers=interno)
    assert plugins.status_code == 200, plugins.text
    assert plugins.json()["videoEffects"] > 0
