"""Item 236: overlay de timecode (normalizacao e montagem do filtro, puro)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from editor_core.timecode_overlay import (  # noqa: E402
    normalize_timecode_overlay,
    timecode_filter,
)


def test_normaliza_desligado_por_padrao():
    cfg = normalize_timecode_overlay({})
    assert cfg["enabled"] is False
    assert cfg["position"] == "bottom-right"
    assert 0.01 <= cfg["fontSize"] <= 0.25


def test_posicao_e_tamanho_invalidos_caem_no_padrao():
    cfg = normalize_timecode_overlay({"position": "centro", "fontSize": 9.0})
    assert cfg["position"] == "bottom-right"
    assert cfg["fontSize"] == 0.25


def test_filtro_desligado_e_none():
    assert timecode_filter({}, width=1920, height=1080, fps=25, font_file="x.ttf") is None


def test_filtro_tem_timecode_e_canto():
    filtro = timecode_filter(
        {"enabled": True, "position": "top-left", "fontSize": 0.05},
        width=1920,
        height=1080,
        fps=30,
        font_file="C:/Windows/Fonts/arialbd.ttf",
        escape_path=lambda p: str(p),
    )
    assert filtro.startswith("drawtext=")
    assert "timecode='00" in filtro
    assert "rate=30" in filtro
    assert "x=22" in filtro  # margem = 2% de 1080 = 22
    assert "y=22" in filtro
    assert "fontsize=54" in filtro  # 5% de 1080


def test_canto_inferior_direito_usa_text_w_e_text_h():
    filtro = timecode_filter(
        {"enabled": True, "position": "bottom-right"},
        width=1280,
        height=720,
        fps=25,
        font_file="",
        escape_path=lambda p: str(p),
    )
    assert "x=w-text_w-" in filtro
    assert "y=h-text_h-" in filtro
