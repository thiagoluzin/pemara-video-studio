"""Itens 344/345: nucleo PURO da automacao (Off/Read/Write/Latch/Touch)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.automation import (  # noqa: E402
    AUTOMATION_MODES,
    apply_automation,
    automation_records,
    normalize_automation_mode,
)


def test_modos_validos_e_fallback():
    assert AUTOMATION_MODES == ("off", "read", "write", "latch", "touch")
    assert normalize_automation_mode("WRITE") == "write"
    assert normalize_automation_mode(" Latch ") == "latch"
    assert normalize_automation_mode("qualquer") == "off"
    assert normalize_automation_mode(None) == "off"


def test_quem_grava():
    assert automation_records("write") is True
    assert automation_records("latch") is True
    assert automation_records("touch") is True
    assert automation_records("read") is False
    assert automation_records("off") is False


def test_off_e_read_nao_mexem():
    base = {"opacity": [{"t": 0.0, "v": 0.5, "type": "linear"}]}
    amostras = [{"t": 1.0, "v": 0.9}]
    assert apply_automation(base, "opacity", amostras, "off") == base
    assert apply_automation(base, "opacity", amostras, "read") == base


def test_write_substitui_a_faixa_toda_e_preserva_outras():
    base = {
        "opacity": [{"t": 0.0, "v": 0.1, "type": "linear"}],
        "x": [{"t": 0.0, "v": 0.2, "type": "linear"}],
    }
    novo = apply_automation(
        base,
        "opacity",
        [{"t": 0.5, "v": 0.6}, {"t": 1.0, "v": 0.4}],
        "write",
    )
    assert [p["t"] for p in novo["opacity"]] == [0.5, 1.0]
    assert novo["x"] == base["x"]


def test_touch_preserva_fora_e_troca_dentro():
    base = {
        "opacity": [
            {"t": 0.0, "v": 0.1, "type": "linear"},
            {"t": 0.5, "v": 0.5, "type": "linear"},
            {"t": 1.0, "v": 0.9, "type": "linear"},
        ]
    }
    novo = apply_automation(base, "opacity", [{"t": 0.4, "v": 0.8}], "touch")
    assert [p["t"] for p in novo["opacity"]] == [0.0, 0.4, 0.5, 1.0]
    assert novo["opacity"][1]["v"] == 0.8


def test_amostras_clamp_e_dedupe():
    base = {"opacity": []}
    novo = apply_automation(
        base,
        "opacity",
        [
            {"t": -3.0, "v": 5.0},  # tempo e valor fora da faixa
            {"t": 0.005, "v": 0.5},  # dentro do gap de 20 ms -> colapsa
            {"t": 0.01, "v": 0.6},
        ],
        "write",
    )
    pontos = novo["opacity"]
    # Os tres caem na mesma janela de 20 ms: fica o primeiro instante (0 s,
    # ja clamped) com o ULTIMO valor capturado.
    assert [round(p["t"], 2) for p in pontos] == [0.0]
    assert pontos[0]["v"] == 0.6


def test_sem_amostras_nao_muda():
    base = {"opacity": [{"t": 0.0, "v": 0.3, "type": "linear"}]}
    assert apply_automation(base, "opacity", [], "write") == base


def test_amostra_invalida_e_ignorada():
    base = {"opacity": []}
    novo = apply_automation(
        base,
        "opacity",
        [{"t": "x", "v": 0.5}, {"t": 0.2, "v": None}, {"t": 0.3, "v": 0.7}],
        "write",
    )
    assert [round(p["t"], 2) for p in novo["opacity"]] == [0.3]

