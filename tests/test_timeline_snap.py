"""Snap / ima da timeline (secao 21) — calculo de interface no controller.

O snap nao toca o core nem o projeto salvo: decide para onde o clipe cai
quando o usuario solta o mouse. A tolerancia e em PIXELS de tela, entao o
resultado DEPENDE do zoom — por isso os testes cobrem dois zooms.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from threading import RLock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from desktop.controllers.timeline_controller import TimelineController  # noqa: E402


class FakeSuite:
    """Clipes em 5.0 (dur 4 -> fim 9.0) e 12.0 (dur 3)."""

    def __init__(self):
        self.lock = RLock()
        self.project = {
            "projectId": "p1",
            "revision": 1,
            "duration": 20.0,
            "clips": [
                {
                    "clipId": "A",
                    "track": "music",
                    "assetId": "a",
                    "order": 0,
                    "timelineStart": 5.0,
                    "duration": 4.0,
                    "sourceStart": 0.0,
                    "volume": 1.0,
                    "muted": False,
                    "speed": 1.0,
                    "label": "",
                },
                {
                    "clipId": "B",
                    "track": "voice",
                    "assetId": "b",
                    "order": 0,
                    "timelineStart": 12.0,
                    "duration": 3.0,
                    "sourceStart": 0.0,
                    "volume": 1.0,
                    "muted": False,
                    "speed": 1.0,
                    "label": "",
                },
            ],
        }

    def get_project(self, _pid):
        return self.project

    def patch_clip(self, _pid, clip_id, patch):
        data = patch.model_dump(exclude_none=True)
        data.pop("expectedRevision", None)
        for clip in self.project["clips"]:
            if clip["clipId"] == clip_id:
                clip.update(data)
        self.project["revision"] += 1
        return self.project


def _ctl(px_per_second: float = 100.0):
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication()
    suite = FakeSuite()
    ctl = TimelineController(suite)
    ctl.setProjectId("p1")
    ctl.setPxPerSecond(px_per_second)  # 100 px/s -> 10 px = 0.1 s
    return suite, ctl


def test_ima_ligado_por_padrao():
    _suite, ctl = _ctl()
    assert ctl.snapEnabled is True


def test_encaixa_no_inicio_e_no_fim_de_outro_clipe():
    _suite, ctl = _ctl()
    # Inicio de A (5.0).
    assert ctl.snapValue(5.05, "B") == pytest.approx(5.0)
    # Fim de A (5.0 + 4.0 = 9.0).
    assert ctl.snapValue(8.97, "B") == pytest.approx(9.0)


def test_encaixa_no_playhead_e_no_zero():
    _suite, ctl = _ctl()
    ctl.setPlayhead(9.0)
    assert ctl.snapValue(9.04, "B") == pytest.approx(9.0)
    assert ctl.snapValue(0.02, "B") == pytest.approx(0.0)


def test_longe_de_tudo_nao_move():
    """Fora da tolerancia o tempo passa intacto: ima nao e grude."""
    _suite, ctl = _ctl()
    assert ctl.snapValue(15.5, "B") == pytest.approx(15.5)


def test_tolerancia_depende_do_zoom():
    """10 px de ima viram 0.1 s a 100 px/s e 1.0 s a 10 px/s."""
    _suite, ctl = _ctl(px_per_second=100.0)
    # 5.5 esta a 0.5 s da borda 5.0: fora dos 0.1 s -> nao encaixa.
    assert ctl.snapValue(5.5, "B") == pytest.approx(5.5)
    ctl.setPxPerSecond(10.0)  # 10 px = 1.0 s
    assert ctl.snapValue(5.5, "B") == pytest.approx(5.0)


def test_desligar_snap_devolve_tempo_cru():
    _suite, ctl = _ctl()
    ctl.setSnapEnabled(False)
    assert ctl.snapValue(5.05, "B") == pytest.approx(5.05)
    ctl.setSnapEnabled(True)
    assert ctl.snapValue(5.05, "B") == pytest.approx(5.0)


def test_moveClipSnapped_grava_o_valor_magnetizado():
    suite, ctl = _ctl()
    # 12.05 esta perto do proprio inicio (12.0); usar A para testar borda alheia.
    assert ctl.moveClipSnapped("B", 5.05) is True
    gravado = next(c for c in suite.project["clips"] if c["clipId"] == "B")
    assert gravado["timelineStart"] == pytest.approx(5.0)


def test_clipe_nao_gruda_em_si_mesmo():
    """Arrastar B para perto da posicao atual de B nao deve travar em 12.0."""
    _suite, ctl = _ctl()
    # 12.05 seria o proprio inicio de B; como B e ignorado, fica cru.
    assert ctl.snapValue(12.05, "B") == pytest.approx(12.05)


def test_zoom_invalido_nao_quebra():
    """Zoom 0 nao pode gerar tolerancia infinita (ima grudando em tudo)."""
    _suite, ctl = _ctl()
    ctl.setPxPerSecond(0.0)  # cai no piso de 15 px/s: 10 px = 0.667 s
    # 5.5 esta a 0.5 s da borda 5.0, dentro dos 0.667 s -> encaixa (nao e lixo
    # nem "gruda em tudo"); 15.5 esta longe e continua cru.
    assert ctl.snapValue(5.5, "B") == pytest.approx(5.0)
    assert ctl.snapValue(15.5, "B") == pytest.approx(15.5)


def test_zoom_negativo_tambem_cai_no_piso():
    _suite, ctl = _ctl()
    ctl.setPxPerSecond(-50.0)
    assert ctl.snapValue(15.5, "B") == pytest.approx(15.5)
