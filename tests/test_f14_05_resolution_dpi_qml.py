"""F14.05: matriz resolucao x escala DPI no Main.qml real (offscreen).

Cada celula roda em processo separado porque o Qt so le QT_SCALE_FACTOR na
criacao do QGuiApplication. A sonda tools/f14_05_probe.py carrega o Main.qml,
abre um projeto com clipe sintetico e mede os paineis na arvore visual.

E' um teste LENTO de proposito: 12 processos QML, com capturas de tela.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tools" / "f14_05_probe.py"
EVIDENCE_DIR = ROOT / "artifacts" / "f14_05"
RESOLUTIONS = ((1366, 768), (1920, 1080), (2560, 1440))
SCALES = (1.0, 1.25, 1.5, 2.0)
MINIMUMS = {"library": 320, "monitor": 260, "inspector": 260, "timeline": 180}


def _run_cell(width: int, height: int, scale: float, out_dir: Path) -> dict:
    label = str(scale).replace(".", "")
    out = out_dir / f"{width}x{height}_{label}.json"
    env = dict(os.environ)
    env.update({"QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": str(scale)})
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(ROOT), str(ROOT / "backend"), env.get("PYTHONPATH", "")])
    )
    cmd = [sys.executable, str(PROBE), str(width), str(height), str(out),
           str(out_dir.parent / "png")]
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, (cmd, proc.stdout[-1500:], proc.stderr[-1500:])
    print([line for line in proc.stdout.splitlines() if line.startswith("F14_PROBE=")][-1])
    assert out.exists(), out
    return json.loads(out.read_text(encoding="utf-8"))


def test_f14_05_matrix():
    evidence = Path(os.environ.get("PVS_F14_EVIDENCE_DIR", EVIDENCE_DIR))
    out_dir = evidence / "json"
    out_dir.mkdir(parents=True, exist_ok=True)
    cells = []
    for width, height in RESOLUTIONS:
        for scale in SCALES:
            data = _run_cell(width, height, scale, out_dir)
            assert data["ok"], (width, height, scale, data["belowMinimum"],
                                data["overlaps"], data["outsideWindow"], data["operable"])
            assert data["window"] == {"width": float(width), "height": float(height)}
            assert data["screen"]["dpr"] == pytest.approx(scale, abs=0.001)
            for key, minimum in MINIMUMS.items():
                assert data["measuredLogicalPx"][key] >= minimum, (key, data)
                assert key not in data["belowMinimum"], (key, data)
            assert not data["overlaps"], data
            assert not data["outsideWindow"], data
            assert all(data["operable"].values()), data
            assert data["dockedSizes"]["scale"] > 0
            cells.append({"resolution": f"{width}x{height}", "scale": scale,
                          "measured": data["measuredLogicalPx"],
                          "dockedSizes": data["dockedSizes"],
                          "screenshot": data.get("screenshot")})

    assert len(cells) == 12
    receipt = {
        "criterion": "F14.05",
        "measuredAt": datetime.now(timezone.utc).isoformat(),
        "mode": "Qt offscreen; escala Windows emulada por QT_SCALE_FACTOR",
        "minimumsLogicalPx": MINIMUMS,
        "note": "MIN_PANEL_PX e' DIP: nao se multiplica pelo DPR. Alem disso a sonda "
                "exige que timeline e monitores caibam dentro da janela.",
        "cells": cells,
    }
    destination = Path(os.environ.get("PVS_F14_EVIDENCE", evidence / "validacao.json"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print("F14_EVIDENCE=" + str(destination))
