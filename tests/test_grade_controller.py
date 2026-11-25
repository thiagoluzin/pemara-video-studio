"""GradeController — camada global de cor na ponte desktop (suite rapida).

Cobre o gap que existia antes: backend de cor (`grade_graph` +
`storage.set_grade`) pronto, mas nenhum controller/QML no desktop.
"""

from __future__ import annotations

import os
import sys
from threading import RLock
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")

from desktop.controllers.grade_controller import GradeController  # noqa: E402


class FakeSuite:
    """Suite minima: guarda `grade` e devolve revisao crescente."""

    def __init__(self):
        self.lock = RLock()
        self.projects = {"p1": {"projectId": "p1", "revision": 1, "grade": None}}
        self.calls: list = []

    def grade_options(self):
        # Formato real do core (campos/presets vem do backend).
        from editor_core.grade_graph import GRADE_DEFAULTS, grade_fields
        from editor_core.storage import GRADE_PRESET_LABELS, GRADE_PRESETS

        return {
            "fields": grade_fields(),
            "presets": [
                {"id": k, "label": GRADE_PRESET_LABELS.get(k, k), **v}
                for k, v in GRADE_PRESETS.items()
            ],
            "defaults": dict(GRADE_DEFAULTS),
        }

    def get_project(self, pid):
        return dict(self.projects[pid])

    def set_grade(self, pid, patch):
        self.calls.append(patch)
        current = self.projects[pid]["grade"] or {}
        from editor_core.grade_graph import GRADE_FIELD_KEYS, GRADE_PRESETS, normalize_grade

        updates = {}
        preset = str(patch.preset or "").strip().lower()
        if preset in GRADE_PRESETS:
            updates.update(GRADE_PRESETS[preset])
            updates["enabled"] = True
        for key in GRADE_FIELD_KEYS:
            value = getattr(patch, key)
            if value is not None:
                updates[key] = value
                updates["enabled"] = True
        if patch.enabled is not None:
            updates["enabled"] = bool(patch.enabled)
        self.projects[pid]["grade"] = normalize_grade({**current, **updates})
        self.projects[pid]["revision"] += 1
        return self.projects[pid]


def _app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


def test_sem_projeto_nao_quebra():
    _app()
    ctl = GradeController(FakeSuite())
    assert ctl.isNeutral() is True
    # Slider mexido sem projeto: erro limpo, sem excecao.
    assert ctl.setField("brightness", 30.0) is False


def test_slider_converte_escala_ui_para_ffmpeg():
    """A UI manda porcentagem; o core guarda a escala do FFmpeg."""
    _app()
    suite = FakeSuite()
    ctl = GradeController(suite)
    ctl.setProjectId("p1")
    assert ctl.setField("brightness", 100.0) is True
    # brightness UI 100 -> topo da faixa FFmpeg (1.0).
    assert suite.projects["p1"]["grade"]["brightness"] == pytest.approx(1.0)
    assert suite.projects["p1"]["grade"]["enabled"] is True
    # E o mapa da UI volta em porcentagem (ida e volta estavel).
    assert ctl.grade["brightness"] == pytest.approx(100.0, abs=0.01)


def test_preset_liga_camada_e_reset_volta_ao_neutro():
    _app()
    suite = FakeSuite()
    ctl = GradeController(suite)
    ctl.setProjectId("p1")
    assert ctl.applyPreset("cinema") is True
    assert suite.projects["p1"]["grade"]["enabled"] is True
    assert ctl.isNeutral() is False
    assert ctl.reset() is True
    assert ctl.isNeutral() is True


def test_desligar_preserva_valores():
    """`enabled=false` da o antes/depois sem perder o ajuste."""
    _app()
    suite = FakeSuite()
    ctl = GradeController(suite)
    ctl.setProjectId("p1")
    ctl.setField("contrast", 60.0)
    guardado = suite.projects["p1"]["grade"]["contrast"]
    assert ctl.setEnabled(False) is True
    assert suite.projects["p1"]["grade"]["enabled"] is False
    assert suite.projects["p1"]["grade"]["contrast"] == guardado


def test_campo_desconhecido_e_recusado():
    _app()
    ctl = GradeController(FakeSuite())
    ctl.setProjectId("p1")
    assert ctl.setField("nao_existe", 10.0) is False


def test_readonly_e_recusado_pelo_core():
    """`expectedRevision` sempre vem fresco: duas escritas seguidas passam."""
    _app()
    suite = FakeSuite()
    ctl = GradeController(suite)
    ctl.setProjectId("p1")
    assert ctl.setField("brightness", 10.0) is True
    assert ctl.setField("brightness", 20.0) is True
    assert len(suite.calls) == 2
    assert suite.calls[0].expectedRevision == 1
    assert suite.calls[1].expectedRevision == 2


def test_qml_painel_compila():
    """GradePanel/Inspector/Main precisam carregar: erro de QML derruba a janela."""
    _app()
    QtQml = pytest.importorskip("PySide6.QtQml")
    engine = QtQml.QQmlApplicationEngine()
    for name in ("GradePanel.qml", "Inspector.qml", "SourceMonitor.qml", "MulticamMonitor.qml", "QcPanel.qml", "SequencesPanel.qml", "VoicePanel.qml", "TrimMonitor.qml", "Main.qml"):
        path = REPO_ROOT / "desktop" / "qml" / name
        component = QtQml.QQmlComponent(engine, QtCore.QUrl.fromLocalFile(str(path)))
        errors = [e.toString() for e in component.errors()]
        assert component.status() == QtQml.QQmlComponent.Status.Ready, f"{name}: {errors}"


def test_qml_aguenta_controller_nulo():
    """Sem projeto, `controller.grade`/`.options` chegam nulos.

    Os bindings avaliam mesmo com o painel invisivel. Sem guarda, cada
    abertura do app registrava uma duzia de
    `TypeError: Cannot read property 'grade' of null` no log de diagnostico —
    que e justamente o canal usado para descobrir por que o app nao abre.
    """
    _app()
    QtQml = pytest.importorskip("PySide6.QtQml")
    QtQuick = pytest.importorskip("PySide6.QtQuick")

    avisos: list = []
    engine = QtQml.QQmlApplicationEngine()
    engine.warnings.connect(lambda lista: avisos.extend(w.toString() for w in lista))

    janela = QtQuick.QQuickWindow()
    janela.resize(360, 640)
    janela.show()

    for name in ("GradePanel.qml", "RecoveryDialog.qml"):
        path = REPO_ROOT / "desktop" / "qml" / name
        component = QtQml.QQmlComponent(engine, QtCore.QUrl.fromLocalFile(str(path)))
        assert component.status() == QtQml.QQmlComponent.Status.Ready, name
        obj = component.createWithInitialProperties({"controller": None, "projects": None})
        assert obj is not None, name
        obj.setProperty("parent", janela.contentItem())
        obj.setProperty("visible", True)
        # Deixa o binding reavaliar com o controller nulo.
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(150, loop.quit)
        loop.exec()
        obj.setProperty("visible", False)

    problemas = [a for a in avisos if "TypeError" in a or "Cannot read property" in a
                 or "Unable to assign" in a]
    assert problemas == [], problemas
    janela.close()
