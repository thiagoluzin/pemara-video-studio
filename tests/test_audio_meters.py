"""Item 188: medidores de audio -- parser puro do `astats`."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from editor_core.audio_meters import db_to_linear, parse_astats  # noqa: E402

AMOSTRA = """
[Parsed_astats_0 @ 0x1] Channel: 1
[Parsed_astats_0 @ 0x1] Peak level dB: -6.000000
[Parsed_astats_0 @ 0x1] RMS level dB: -18.000000
[Parsed_astats_0 @ 0x1] Channel: 2
[Parsed_astats_0 @ 0x1] Peak level dB: -inf
[Parsed_astats_0 @ 0x1] RMS level dB: -inf
[Parsed_astats_0 @ 0x1] Overall
[Parsed_astats_0 @ 0x1] Peak level dB: -6.000000
[Parsed_astats_0 @ 0x1] RMS level dB: -18.000000
"""


def test_db_para_linear():
    assert db_to_linear(0.0) == 1.0
    assert abs(db_to_linear(-6.0) - 0.501187) < 1e-5
    assert db_to_linear("-inf") == 0.0
    assert db_to_linear(None) == 0.0


def test_parse_astats_por_canal_e_overall():
    info = parse_astats(AMOSTRA)
    assert info["count"] == 2
    assert info["channels"][0]["peakDb"] == -6.0
    assert abs(info["channels"][0]["peak"] - 0.501187) < 1e-5
    # Canal silencioso fica em 0.
    assert info["channels"][1]["peak"] == 0.0
    assert info["overall"]["peakDb"] == -6.0
    assert info["clipping"] is False


def test_astats_vazio_nao_quebra():
    info = parse_astats("")
    assert info["channels"] == []
    assert info["clipping"] is False


def test_pico_no_teto_marca_clipping():
    texto = (
        "Channel: 1\n"
        "Peak level dB: 0.000000\n"
        "RMS level dB: -1.000000\n"
    )
    info = parse_astats(texto)
    assert info["channels"][0]["peak"] == 1.0
    assert info["clipping"] is True
