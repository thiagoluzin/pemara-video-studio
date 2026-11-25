"""Item 67: deteccao de batidas (picos do envelope de energia, puro)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from editor_core.beat_detect import peak_frames  # noqa: E402


def test_peak_frames_acha_os_picos():
    envelope = [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0]
    assert peak_frames(envelope, sensitivity=1.0, min_gap_frames=1) == [2, 6]


def test_peak_frames_respeita_a_separacao_minima():
    # Dois picos colados (indices 2 e 3): fica o mais forte.
    envelope = [0.0, 0.5, 1.0, 1.4, 0.0, 0.0, 0.0, 0.0, 0.0]
    assert peak_frames(envelope, sensitivity=1.0, min_gap_frames=5) == [3]


def test_estrutura_plana_nao_inventa_pico():
    assert peak_frames([0.5] * 10, sensitivity=1.0, min_gap_frames=2) == []
    assert peak_frames([], sensitivity=1.5) == []


def test_sensibilidade_alta_exige_pico_mais_forte():
    envelope = [0.0] * 20
    envelope[2] = 1.0
    envelope[10] = 3.0
    assert peak_frames(envelope, sensitivity=0.5, min_gap_frames=1) == [2, 10]
    assert peak_frames(envelope, sensitivity=3.0, min_gap_frames=1) == [10]
