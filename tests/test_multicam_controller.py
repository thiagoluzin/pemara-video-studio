"""Item 20: MulticamController (ponte QML, suite falsa).

Sem FFmpeg: confere a criacao da fonte, a grade de angulos, a gravacao
sequencial de cortes e a aplicacao na timeline.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")

from PySide6.QtCore import QCoreApplication  # noqa: E402

from desktop.controllers.multicam_controller import MulticamController  # noqa: E402


class FakeSuite:
    def __init__(self) -> None:
        import threading
        self.lock=threading.RLock()
        self.drafts={}
        self.revision = 1
        self.calls: list = []
        self.multicams: dict[str, list] = {}

    def load_multicam_draft(self,pid):return self.drafts.get(pid,{})

    def save_multicam_draft(self,pid,data):self.drafts[pid]=data

    def get_project(self, project_id: str) -> dict:
        return {"revision": self.revision}

    def list_multicam(self, project_id: str) -> dict:
        return {"items": [dict(mc) for mc in self.multicams.get(project_id, [])]}

    def create_multicam(self, project_id: str, spec) -> dict:
        self.calls.append(("create", spec))
        angles = [
            {
                "angleId": f"ang{indice}",
                "assetId": asset_id,
                "name": asset_id,
                "offset": 0.0,
                "inPoint": 0.0,
                "outPoint": 5.0,
            }
            for indice, asset_id in enumerate(spec.assetIds)
        ]
        mc = {
            "multicamId": "mc1",
            "name": spec.name or "MC",
            "sync": spec.sync,
            "angles": angles,
        }
        self.multicams.setdefault(project_id, []).append(mc)
        self.revision += 1
        return {"multicam": mc, "revision": self.revision}

    def multicam_cut(self, project_id: str, spec) -> dict:
        self.calls.append(("cut", spec))
        return {"project": {"clips": []}, "cuts": len(spec.cuts)}


@pytest.fixture()
def ctl():
    QCoreApplication.instance() or QCoreApplication([])
    suite = FakeSuite()
    controller = MulticamController(suite)
    controller.setProjectId("p1")
    return controller, suite


def test_create_exige_dois_angulos(ctl):
    controller, _suite = ctl
    assert controller.createMulticam(["a"], "So um") is False
    assert controller.lastError != ""


def test_create_seleciona_fonte_e_angulos(ctl):
    controller, suite = ctl
    assert controller.createMulticam(["a", "b"], "Entrevista", "inpoint") is True
    assert len(controller.sources) == 1
    assert controller.sourceId == "mc1"
    assert [a["angleId"] for a in controller.angles] == ["ang0", "ang1"]
    assert controller.activeAngleId == "ang0"
    assert suite.calls[0][0] == "create"


def test_troca_de_angulo(ctl):
    controller, _suite = ctl
    controller.createMulticam(["a", "b"])
    controller.activateAngleIndex(1)
    assert controller.activeAngleId == "ang1"
    controller.activateAngle("naoexiste")
    assert controller.activeAngleId == "ang1"


def test_cortes_sequenciais(ctl):
    controller, _suite = ctl
    controller.createMulticam(["a", "b"])
    controller.activateAngle("ang0")
    assert controller.recordCut(2.0) is True
    controller.activateAngle("ang1")
    assert controller.recordCut(3.0) is True
    assert controller.cuts == [
        {"angleId": "ang0", "start": 0.0, "duration": 2.0},
        {"angleId": "ang1", "start": 2.0, "duration": 3.0},
    ]
    controller.removeLastCut()
    assert len(controller.cuts) == 1
    controller.clearCuts()
    assert controller.cuts == []


def test_apply_manda_os_cortes_e_limpa(ctl):
    controller, suite = ctl
    controller.createMulticam(["a", "b"])
    controller.recordCut(1.5)
    controller.activateAngleIndex(1)
    controller.recordCut(2.5)
    emitido: list = []
    controller.projectChangedExternally.connect(lambda: emitido.append(True))
    assert controller.applyCuts() is True
    assert emitido == [True]
    assert controller.cuts == []
    tipo, spec = suite.calls[-1]
    assert tipo == "cut"
    assert [c.angleId for c in spec.cuts] == ["ang0", "ang1"]
    assert spec.cuts[0].start == 0.0 and spec.cuts[1].start == 1.5


def test_apply_sem_cortes_falha(ctl):
    controller, _suite = ctl
    controller.createMulticam(["a", "b"])
    assert controller.applyCuts() is False
    assert controller.lastError != ""


def _texto_qml(nome: str) -> str:
    return (REPO_ROOT / "desktop" / "qml" / nome).read_text(encoding="utf-8")


def test_multicam_monitor_tem_grade_e_troca_ao_vivo():
    texto = _texto_qml("MulticamMonitor.qml")
    assert "required property var controller" in texto
    assert "required property var media" in texto
    assert "Repeater" in texto  # grade de angulos
    assert "activateAngle" in texto and "multicam.angle_" in _texto_qml("Main.qml")  # catálogo comum
    assert "recordCut" in texto and "applyCuts" in texto
    # Camera View / Live Switching: previa do angulo ativo.
    assert "MediaPlayer" in texto and "VideoOutput" in texto
    assert "sourcePlayableUrl" in texto
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in texto


def test_multicam_no_main_com_aba():
    main = _texto_qml("Main.qml")
    assert "MulticamMonitor" in main
    assert "multicamController" in main
    assert "Multicam" in main
