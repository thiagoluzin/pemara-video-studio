"""FASE 21 (rapida): sandbox do creative mode — validacao pura, sem FFmpeg."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engines.hyperframes.creative import validate_composition  # noqa: E402


def _spec(**over):
    base = {
        "background": "navy",
        "elements": [{"kind": "text", "text": "Oi", "x": 60, "y": 60}],
    }
    base.update(over)
    return base


def test_valido_e_normalizado():
    clean = validate_composition(_spec(duration=2.0))
    assert clean["background"] == "navy" and len(clean["elements"]) == 1
    assert clean["elements"][0]["color"] == "0x4DA3FF"  # accent resolvido


def test_rejeicoes():
    with pytest.raises(ValueError):
        validate_composition("nao-e-dict")
    with pytest.raises(ValueError):
        validate_composition(_spec(background="rosa-choque"))
    with pytest.raises(ValueError):
        validate_composition(_spec(elements=[{"kind": "video"}]))
    with pytest.raises(ValueError):
        validate_composition(_spec(elements=[{"kind": "text", "text": "x", "color": "hotpink"}]))
    with pytest.raises(ValueError):
        validate_composition(_spec(elements=[{"kind": "text", "text": "   "}]))
    with pytest.raises(ValueError):
        validate_composition(_spec(elements=[{"kind": "rect", "x": 99999}]))
    with pytest.raises(ValueError):
        validate_composition(_spec(elements=[{"kind": "rect"}] * 21))
    with pytest.raises(ValueError):
        validate_composition(_spec(elements=[{"kind": "rect", "exec": "rm -rf"}]))
