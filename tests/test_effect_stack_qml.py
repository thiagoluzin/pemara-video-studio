"""Itens 77/79: a pilha de efeitos na UI REAL.

Os testes de controller provam que `addEffect` grava; este prova que o
USUARIO TEM OS CONTROLES -- o delegate existe, o slider escreve, o botao de
ligar/desligar alterna e o de remover tira da pilha. Eh o mesmo padrao de
`test_mesa_audio_qml.py`: janela de verdade, controles achados na arvore
VISUAL, manipuladores acionados EMITINDO os proprios sinais.

Custa segundos: fica na suite COMPLETA.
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
QtGui = pytest.importorskip("PySide6.QtGui")
QtQml = pytest.importorskip("PySide6.QtQml")
QtQuick = pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

QQuickStyle.setStyle("Fusion")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.copilot_controller import CopilotController  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.project_controller import ProjectController  # noqa: E402
from desktop.controllers.settings_controller import SettingsController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402


@pytest.fixture()
def palco(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="FX"))
    projects = ProjectController(suite)
    projects.openProject(projeto["projectId"])
    media = MediaController(suite)
    media.setProjectId(projeto["projectId"])
    controller = TimelineController(suite)
    controller.setProjectId(projeto["projectId"])
    assert controller.addTextClip("Oi", 5.0, 2.0) is True
    clip_id = next(
        c["clipId"]
        for t in controller.property("tracks")
        if t["trackId"] == "text"
        for c in t["clips"]
    )
    controller.selectClip(clip_id)

    engine = QtQml.QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("projectController", projects)
    ctx.setContextProperty("mediaController", media)
    ctx.setContextProperty("playerController", PlayerController())
    ctx.setContextProperty("timelineController", controller)
    ctx.setContextProperty("exportController", ExportController(suite))
    ctx.setContextProperty("copilotController", CopilotController(suite))
    ctx.setContextProperty("settingsController", SettingsController())
    engine.load(str(REPO_ROOT / "desktop" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        shutdown_suite(suite)
        pytest.fail("Main.qml nao carregou (a pilha de efeitos quebrou o QML)")
    win = engine.rootObjects()[0]
    _esperar(900)
    dados = {
        "app": app,
        "suite": suite,
        "engine": engine,
        "win": win,
        "controller": controller,
        "clip_id": clip_id,
        "pid": projeto["projectId"],
    }
    yield dados
    shutdown_suite(suite)


def _esperar(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _visuais(item):
    achados = []
    try:
        filhos = item.childItems()
    except AttributeError:
        return achados
    for filho in filhos:
        achados.append(filho)
        achados.extend(_visuais(filho))
    return achados


def _achar(palco, nome):
    for filho in _visuais(palco["win"].contentItem()):
        try:
            if filho.objectName() == nome:
                return filho
        except RuntimeError:
            continue
    return None


def _area_de_clique(alvo):
    """O MouseArea: tipo de QML nao carrega o nome da classe C++."""
    for filho in _visuais(alvo):
        mo = filho.metaObject()
        assinaturas = [
            bytes(mo.method(i).methodSignature()).decode(errors="replace")
            for i in range(mo.methodOffset(), mo.methodCount())
        ]
        if any(s.startswith("clicked(") for s in assinaturas):
            return filho
    return None


def _avaliar(palco, item, expr):
    ctx = palco["engine"].rootContext()
    ctx.setContextProperty("__alvo", item)
    expressao = QtQml.QQmlExpression(ctx, item, expr)
    valor = expressao.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expressao.hasError(), expressao.error().toString()
    return valor


def test_controles_da_pilha_aparecem_para_cada_efeito(palco):
    controller = palco["controller"]
    assert controller.addEffect(palco["clip_id"], "brightness", 0.3) is True
    assert controller.addEffect(palco["clip_id"], "blur", 1.2) is True
    _esperar(300)
    pilha = controller.effectStack(palco["clip_id"])
    assert len(pilha) == 2
    for efeito in pilha:
        assert _achar(palco, f"efeitoValor_{efeito['id']}") is not None
        assert _achar(palco, f"efeitoLiga_{efeito['id']}") is not None
        assert _achar(palco, f"efeitoRemove_{efeito['id']}") is not None


def test_slider_do_efeito_escreve_no_clipe(palco):
    controller = palco["controller"]
    controller.addEffect(palco["clip_id"], "brightness", 0.3)
    _esperar(300)
    eid = controller.effectStack(palco["clip_id"])[0]["id"]
    slider = _achar(palco, f"efeitoValor_{eid}")
    assert slider is not None
    _avaliar(palco, slider, "(function(){ __alvo.value = -0.4; __alvo.moved(); return 1; })()")
    _esperar(250)
    assert controller.effectStack(palco["clip_id"])[0]["value"] == pytest.approx(-0.4)


def test_botao_de_ligar_desliga_sem_remover(palco):
    controller = palco["controller"]
    controller.addEffect(palco["clip_id"], "brightness", 0.3)
    _esperar(300)
    eid = controller.effectStack(palco["clip_id"])[0]["id"]
    alvo = _achar(palco, f"efeitoLiga_{eid}")
    area = _area_de_clique(alvo)
    assert area is not None
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(250)
    efeito = controller.effectStack(palco["clip_id"])[0]
    assert efeito["enabled"] is False
    # Continua na pilha, com o valor: desligar nao e remover.
    assert efeito["value"] == pytest.approx(0.3)


def test_botao_de_remover_tira_da_pilha(palco):
    controller = palco["controller"]
    controller.addEffect(palco["clip_id"], "brightness", 0.3)
    controller.addEffect(palco["clip_id"], "blur", 1.2)
    _esperar(300)
    eid = controller.effectStack(palco["clip_id"])[0]["id"]
    alvo = _achar(palco, f"efeitoRemove_{eid}")
    area = _area_de_clique(alvo)
    assert area is not None
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    assert [e["type"] for e in controller.effectStack(palco["clip_id"])] == ["blur"]
    # O delegate sumiu junto.
    assert _achar(palco, f"efeitoValor_{eid}") is None


def test_combo_de_adicionar_existe_quando_ha_vaga(palco):
    assert _achar(palco, "efeitoNovo") is not None
