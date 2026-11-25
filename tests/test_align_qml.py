"""Item 31 na UI REAL: os botoes de alinhar/distribuir do Inspector.

O teste de controller prova que `alignSelection` grava; este prova que o
USUARIO TEM OS BOTOES. Sao encontrados na arvore VISUAL (a introspeccao do
Repeater mente: `itemAt()` devolve None) e acionados EMITINDO o proprio
sinal `clicked`, nao transcrevendo o corpo do manipulador -- se o QML
parar de chamar o controlador, o teste ve.

Requer 2+ clipes selecionados: com um, o bloco nem existe (como no Premiere).
"""

from __future__ import annotations

import json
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

ASSET = "fakelinha000"


@pytest.fixture()
def palco(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="AL"))
    pid = projeto["projectId"]
    # Asset injetado no JSON: o nucleo so le o dict, nunca sonda o disco.
    caminho = suite.projects_root / pid / "project.json"
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    dados.setdefault("assets", []).append(
        {"assetId": ASSET, "kind": "video", "duration": 10.0, "name": "linha"}
    )
    caminho.write_text(json.dumps(dados), encoding="utf-8")

    projects = ProjectController(suite)
    projects.openProject(pid)
    media = MediaController(suite)
    media.setProjectId(pid)
    controller = TimelineController(suite)
    controller.setProjectId(pid)

    ids = []
    for i in range(3):
        assert controller.addClipFromAsset("overlay", ASSET, float(i)) is True
        ids.append(
            next(
                t["clips"][-1]["clipId"]
                for t in controller.property("tracks")
                if t["trackId"] == "overlay"
            )
        )
    controller.clearSelection()
    for cid in ids:
        controller.addToSelection(cid)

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
        pytest.fail("Main.qml nao carregou (o bloco de alinhar quebrou o QML)")
    win = engine.rootObjects()[0]
    _esperar(900)
    yield {
        "app": app,
        "suite": suite,
        "engine": engine,
        "win": win,
        "controller": controller,
        "ids": ids,
        "pid": pid,
    }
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


def _tem_clicked(item):
    # Varre TODOS os metodos, nao de `methodOffset()` em diante: num tipo
    # declarado em QML (`PvsButton_QMLTYPE_12`) o `clicked()` ficou no
    # indice 91 com `methodOffset()` 119 -- comecar pelo offset perde o sinal
    # e o teste vira falso-verde.
    mo = item.metaObject()
    return any(
        bytes(mo.method(i).methodSignature()).decode(errors="replace").startswith("clicked(")
        for i in range(mo.methodCount())
    )


def _area_de_clique(alvo):
    """Quem emite `clicked`. `PvsButton` e um `Button`: o sinal esta no
    PROPRIO item, nao num MouseArea filho -- procurar so nos filhos devolve
    None e o teste vira falso-verde se o manipulador sumir."""
    if _tem_clicked(alvo):
        return alvo
    for filho in _visuais(alvo):
        if _tem_clicked(filho):
            return filho
    return None


def _visivel(item):
    """`visible` do item NAO basta: o pai invisivel esconde o filho sem
    avisar. `Repeater` tambem mantem o delegate na arvore."""
    while item is not None:
        try:
            if not item.isVisible():
                return False
        except RuntimeError:
            return False
        item = item.parentItem()
    return True


def _avaliar(palco, item, expr):
    ctx = palco["engine"].rootContext()
    ctx.setContextProperty("__alvo", item)
    expressao = QtQml.QQmlExpression(ctx, item, expr)
    valor = expressao.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expressao.hasError(), expressao.error().toString()
    return valor


def _clicar(palco, nome):
    alvo = _achar(palco, nome)
    assert alvo is not None, f"o botao {nome!r} nao esta na tela"
    area = _area_de_clique(alvo)
    assert area is not None, f"{nome!r} nao tem area de clique"
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(250)


def _valores(palco, campo):
    saida = {}
    for faixa in palco["controller"].property("tracks"):
        if faixa["trackId"] != "overlay":
            continue
        for c in faixa["clips"]:
            saida[c["clipId"]] = c[campo]
    return [saida[cid] for cid in palco["ids"]]


def test_botoes_de_alinhar_aparecem_com_a_selecao(palco):
    for nome in ("left", "center", "right", "top", "middle", "bottom"):
        assert _achar(palco, f"alinhar_{nome}") is not None, f"falta {nome}"
    assert _achar(palco, "alinhar_distribuir_h") is not None
    assert _achar(palco, "alinhar_distribuir_v") is not None


def test_botao_esquerda_encosta_todos_no_canto(palco):
    _clicar(palco, "alinhar_left")
    for valor in _valores(palco, "overlayX"):
        assert valor == pytest.approx(0.0)


def test_botao_base_encosta_embaixo(palco):
    _clicar(palco, "alinhar_bottom")
    for valor in _valores(palco, "overlayY"):
        assert valor == pytest.approx(1.0)


def test_distribuir_espicha_o_clipe_do_meio(palco):
    controller = palco["controller"]
    controller.setOverlayField(palco["ids"][0], "overlayX", 0.1)
    controller.setOverlayField(palco["ids"][2], "overlayX", 0.9)
    controller.setOverlayField(palco["ids"][1], "overlayX", 0.85)
    _esperar(250)
    _clicar(palco, "alinhar_distribuir_h")
    valores = _valores(palco, "overlayX")
    assert valores[0] == pytest.approx(0.1)
    assert valores[1] == pytest.approx(0.5, abs=1e-6)
    assert valores[2] == pytest.approx(0.9)


def test_um_clipe_alinha_ao_quadro_e_nao_habilita_distribuicao(palco):
    """Um clipe pode alinhar ao quadro; distribuição ainda exige três."""
    controller = palco["controller"]
    controller.clearSelection()
    controller.selectClip(palco["ids"][0])
    _esperar(350)
    alvo = _achar(palco, "alinhar_left")
    assert alvo is not None, "o bloco tem de existir (so muda de visibilidade)"
    assert _visivel(alvo) is True
    assert not _achar(palco, "alinhar_distribuir_h").property("enabled")
    _clicar(palco, "alinhar_left")
    assert _valores(palco, "overlayX")[0] == pytest.approx(0)
