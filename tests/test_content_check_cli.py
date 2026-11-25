"""Jornada de busca acima do limite de listagem, pelo mesmo codigo do EXE.

Roda o modo `--content-check` do aplicativo em processo (offscreen, sem tela e
sem microfone): semeia 600 cenas, procura a cena depois do limite, confere que
o registro continua legivel e que o controlador abre o trecho no tempo certo.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for caminho in (ROOT, ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.main import _cmd_content_check  # noqa: E402


def test_modo_content_check_encontra_e_abre_resultado_acima_de_500_cenas(tmp_path, capsys):
    args = argparse.Namespace(data_dir=str(tmp_path / "dados"), ollama_url="http://127.0.0.1:11434")
    codigo = _cmd_content_check(args)
    saida = capsys.readouterr().out
    assert codigo == 0, saida
    relatorio = json.loads(saida)
    assert relatorio["ok"] is True
    assert relatorio["indexedScenes"] > 500
    assert relatorio["found"] == 1
    assert relatorio["foundStart"] == 590.0
    assert relatorio["readable"] is True
    assert relatorio["similar"] > 0
    assert relatorio["similarBeyondLimit"] is True
    assert relatorio["controllerOpened"] is True
    assert relatorio["openedStart"] == 590.0
    assert relatorio["physical_ui_approved"] is False
    assert relatorio["microphone_opened"] is False
    # A parafrase depende do modelo local: sem ele no ar, o passo e pulado.
    assert relatorio["semanticSkipped"] in (True, False)
    if not relatorio["semanticSkipped"]:
        assert relatorio["semanticFound"] == 1
        assert relatorio["semanticStart"] == 10.0
