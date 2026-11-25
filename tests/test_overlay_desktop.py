"""Overlay por clipe (Onda 6) — slots na ponte desktop.

O backend sempre soube sobrepor (`overlay_graph` + campos no `ClipPatch`),
mas nao havia NENHUM caminho na UI: os ajustes eram inalcancaveis.
Cobre os slots `overlayFields`/`setOverlayField`/`setOverlayAnimation`.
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
    """Suite minima: um clipe de video e um de sobreposicao."""

    def __init__(self):
        self.lock = RLock()
        self.project = {
            "projectId": "p1",
            "revision": 1,
            "duration": 4.0,
            "clips": [
                {
                    "clipId": "c-video",
                    "track": "video",
                    "assetId": "a1",
                    "order": 0,
                    "timelineStart": 0.0,
                    "duration": 2.0,
                    "sourceStart": 0.0,
                    "volume": 1.0,
                    "muted": False,
                    "speed": 1.0,
                    "label": "",
                },
                {
                    "clipId": "c-ov",
                    "track": "overlay",
                    "assetId": "a2",
                    "order": 0,
                    "timelineStart": 0.5,
                    "duration": 1.5,
                    "sourceStart": 0.0,
                    "volume": 1.0,
                    "muted": False,
                    "speed": 1.0,
                    "label": "",
                    "overlayX": 0.03,
                    "overlayY": 0.03,
                    "overlayScale": 0.18,
                    "overlayOpacity": 1.0,
                    "overlayRotation": 0.0,
                    "overlayAnimation": "none",
                },
            ],
        }
        self.patched: list = []

    def get_project(self, _pid):
        return self.project

    def patch_clip(self, _pid, clip_id, patch):
        self.patched.append(patch)
        # Pydantic exclui None: so os campos enviados chegam.
        data = patch.model_dump(exclude_none=True)
        data.pop("expectedRevision", None)
        for clip in self.project["clips"]:
            if clip["clipId"] == clip_id:
                clip.update(data)
        self.project["revision"] += 1
        return self.project


def _app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication()


def _ctl():
    _app()
    suite = FakeSuite()
    ctl = TimelineController(suite)
    ctl.setProjectId("p1")
    return suite, ctl


def test_campos_e_faixas_vem_do_backend():
    _suite, ctl = _ctl()
    info = ctl.overlayFields("c-ov")
    assert info["animations"] == ["none", "fade", "slide"]
    keys = [f["key"] for f in info["fields"]]
    assert keys == [
        "overlayX",
        "overlayY",
        "overlayScale",
        "overlayOpacity",
        "overlayRotation",
    ]
    # Faixa real do backend, nao um limite chutado na UI.
    scale = next(f for f in info["fields"] if f["key"] == "overlayScale")
    assert (scale["min"], scale["max"]) == (0.02, 2.0)


def test_ajustar_campo_grava_no_clipe():
    suite, ctl = _ctl()
    assert ctl.setOverlayField("c-ov", "overlayX", 0.5) is True
    assert ctl.setOverlayField("c-ov", "overlayScale", 0.4) is True
    clip = next(c for c in suite.project["clips"] if c["clipId"] == "c-ov")
    assert clip["overlayX"] == pytest.approx(0.5)
    assert clip["overlayScale"] == pytest.approx(0.4)
    # O clipe de video nao foi tocado.
    video = next(c for c in suite.project["clips"] if c["clipId"] == "c-video")
    assert "overlayX" not in video


def test_valor_fora_de_faixa_e_trazido_para_dentro():
    """Slider nao pode mandar valor que o FFmpeg recusaria."""
    suite, ctl = _ctl()
    assert ctl.setOverlayField("c-ov", "overlayOpacity", 5.0) is True
    clip = next(c for c in suite.project["clips"] if c["clipId"] == "c-ov")
    assert clip["overlayOpacity"] == pytest.approx(1.0)


def test_animacao_valida_e_invalida():
    suite, ctl = _ctl()
    assert ctl.setOverlayAnimation("c-ov", "fade") is True
    clip = next(c for c in suite.project["clips"] if c["clipId"] == "c-ov")
    assert clip["overlayAnimation"] == "fade"
    assert ctl.setOverlayAnimation("c-ov", "explosao") is False


def test_guards_recusam_clipe_errado_e_campo_errado():
    _suite, ctl = _ctl()
    # Clipe de outra trilha: overlay so vale na V2.
    assert ctl.setOverlayField("c-video", "overlayX", 0.5) is False
    assert ctl.setOverlayAnimation("c-video", "fade") is False
    # Campo e clipe inexistentes.
    assert ctl.setOverlayField("c-ov", "nao_existe", 1.0) is False
    assert ctl.setOverlayField("nao-existe", "overlayX", 0.5) is False


def test_revisao_fresca_entre_escritas():
    suite, ctl = _ctl()
    ctl.setOverlayField("c-ov", "overlayX", 0.10)
    ctl.setOverlayField("c-ov", "overlayX", 0.20)
    assert [p.expectedRevision for p in suite.patched] == [1, 2]
