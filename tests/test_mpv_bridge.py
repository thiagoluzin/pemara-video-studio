"""FASE 5: libmpv in-process — SOMENTE descoberta (probe).

O transporte libmpv (`MpvBridge`) funciona, mas o par python-mpv 1.0.8 x
libmpv 0.41 da fastfail intermitente na thread de eventos dentro do
processo (provado em 5+ dumps, mesmo sem nenhum callback registrado).
Transporte real e provado em `tests/test_mpv_ipc.py` (out-of-process).
Quando o pairing estabilizar, os testes de transporte voltam para ca.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bootstrap import ensure_bin_on_path  # noqa: E402

ensure_bin_on_path()

from engines.player.mpv_bridge import probe_mpv  # noqa: E402


def test_probe_enxerga_dll():
    info = probe_mpv()
    assert set(info) == {"available", "dll", "mpvBinary", "pythonMpv", "backend"}
    assert info["available"] is True and info["dll"].endswith(".dll")
    assert info["pythonMpv"] is True
