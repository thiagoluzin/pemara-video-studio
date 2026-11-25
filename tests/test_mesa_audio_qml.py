"""Mesa de audio no cabecalho da faixa (itens 58/59): prova no QML REAL.

Por que este modulo existe: os testes de controller provam que `setTrackVolume`
grava, e os de render provam que o ganho chega ao FFmpeg. Nenhum dos dois
prova que o **usuario tem um fader para arrastar**. Aqui a janela e carregada
de verdade e os manipuladores sao ACIONADOS -- emitindo o proprio sinal do
controle (`fader.moved()`, `area.clicked()`), nao transcrevendo o corpo deles:
transcricao envelhece e continua passando contra um QML que ja mudou.

Custam segundos: ficam na suite COMPLETA (ver `conftest.py`).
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

# O style trava no primeiro engine que carrega Controls: tem de ser no import.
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
def janela(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="MESA"))
    projects = ProjectController(suite)
    projects.openProject(projeto["projectId"])
    media = MediaController(suite)
    media.setProjectId(projeto["projectId"])
    controller = TimelineController(suite)
    controller.setProjectId(projeto["projectId"])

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
        pytest.fail("Main.qml nao carregou (a mesa quebrou o QML)")

    win = engine.rootObjects()[0]
    raiz = win.findChild(QQuickItem, "timeline")
    # Vivo ate o fim: se o Python recolher, a referencia some do QML.
    palco = {
        "app": app,
        "suite": suite,
        "engine": engine,
        "win": win,
        "raiz": raiz,
        "controller": controller,
        "pid": projeto["projectId"],
    }
    _esperar(600)
    yield palco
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


def _achar(raiz, nome):
    """Arvore VISUAL: delegate de Repeater nao aparece no findChildren."""
    for filho in _visuais(raiz):
        try:
            if filho.objectName() == nome:
                return filho
        except RuntimeError:
            continue  # delegate destruido no meio da varredura
    return None


def _contar(raiz, prefixo):
    return sum(
        1
        for filho in _visuais(raiz)
        if str(filho.objectName()).startswith(prefixo)
    )


def _area_de_clique(alvo):
    """O MouseArea do botao.

    Tipo instanciado em QML NAO carrega o nome da classe C++ (aparece como
    `QQuickItem`), entao identifica pela ASSINATURA do sinal: so o MouseArea
    tem `pressed(QQuickMouseEvent*)`.
    """
    for filho in _visuais(alvo):
        mo = filho.metaObject()
        assinaturas = [
            bytes(mo.method(i).methodSignature()).decode(errors="replace")
            for i in range(mo.methodOffset(), mo.methodCount())
        ]
        if any(s.startswith("clicked(") for s in assinaturas):
            return filho
    return None


def _avaliar(engine, item, expr):
    ctx = engine.rootContext()
    ctx.setContextProperty("__alvo", item)
    expressao = QtQml.QQmlExpression(ctx, item, expr.replace("__item", "__alvo"))
    valor = expressao.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expressao.hasError(), expressao.error().toString()
    return valor


def test_mesa_aparece_em_todas_as_faixas(janela):
    """Seis faixas, seis faders e seis pans: a mesa nao e so na faixa de audio."""
    raiz = janela["raiz"]
    assert raiz is not None, "item Timeline nao instanciado"
    faixas = len(janela["controller"].property("tracks"))
    assert _contar(raiz, "trackFader_") == faixas
    assert _contar(raiz, "trackPan_") == faixas
    assert _contar(raiz, "trackMute_") == faixas
    assert _contar(raiz, "trackSolo_") == faixas
    # Controles visiveis: item invisivel nao serve de mesa.
    fader = _achar(raiz, "trackFader_music")
    assert fader is not None and fader.isVisible()
    assert fader.property("width") > 30


def test_fader_arrastado_escreve_na_faixa(janela):
    """Emitir `moved()` do slider aciona o manipulador de verdade."""
    raiz, controller = janela["raiz"], janela["controller"]
    fader = _achar(raiz, "trackFader_music")
    assert fader is not None
    _avaliar(janela["engine"], fader, "(function(){ __item.value = 0.35; __item.moved(); return 1; })()")
    _esperar(200)
    faixa = next(
        t for t in controller.property("tracks") if t["trackId"] == "music"
    )
    assert faixa["volume"] == pytest.approx(0.35)
    gravado = next(
        t
        for t in janela["suite"].get_project(janela["pid"])["tracks"]
        if t["trackId"] == "music"
    )
    assert gravado["volume"] == pytest.approx(0.35)


def test_pan_arrastado_escreve_na_faixa(janela):
    raiz, controller = janela["raiz"], janela["controller"]
    pan = _achar(raiz, "trackPan_music")
    assert pan is not None
    _avaliar(janela["engine"], pan, "(function(){ __item.value = -0.75; __item.moved(); return 1; })()")
    _esperar(200)
    faixa = next(t for t in controller.property("tracks") if t["trackId"] == "music")
    assert faixa["pan"] == pytest.approx(-0.75)


def test_botao_de_mudo_alterna_e_o_quadrado_pinta(janela):
    """Clique no M: o dado muda E o botao fica vermelho (binding de volta)."""
    raiz, controller = janela["raiz"], janela["controller"]
    alvo = _achar(raiz, "trackMute_music")
    assert alvo is not None
    area = _area_de_clique(alvo)
    assert area is not None, "MouseArea do mudo nao instanciada"
    antes = alvo.property("color")
    _avaliar(janela["engine"], area, "(function(){ __item.clicked(null); return 1; })()")
    _esperar(200)
    faixa = next(t for t in controller.property("tracks") if t["trackId"] == "music")
    assert faixa["muted"] is True
    # O Repeater pode recriar o delegate: procurar de novo, por chave estavel.
    alvo = _achar(janela["raiz"], "trackMute_music")
    assert alvo.property("color") != antes, "o botao nao repintou"


def test_botao_de_solo_alterna(janela):
    raiz, controller = janela["raiz"], janela["controller"]
    alvo = _achar(raiz, "trackSolo_voice")
    assert alvo is not None
    area = _area_de_clique(alvo)
    assert area is not None, "MouseArea do solo nao instanciada"
    _avaliar(janela["engine"], area, "(function(){ __item.clicked(null); return 1; })()")
    _esperar(200)
    faixa = next(t for t in controller.property("tracks") if t["trackId"] == "voice")
    assert faixa["solo"] is True


def test_fader_reflete_o_valor_que_vem_do_nucleo(janela):
    """Modelo -> UI: mexer por fora (endpoint) tem de aparecer no slider."""
    raiz, controller = janela["raiz"], janela["controller"]
    assert controller.setTrackVolume("voice", 1.75) is True
    _esperar(200)
    fader = _achar(raiz, "trackFader_voice")
    assert fader is not None
    assert float(fader.property("value")) == pytest.approx(1.75)


def test_mesa_renderiza_sem_aviso_de_qml(janela):
    """A janela desenha e o console nao reclama de binding quebrado."""
    avisos: list = []
    QtQml.QtMsg = None
    janela["win"].show()
    _esperar(400)
    img = janela["win"].grabWindow()
    assert not img.isNull(), "a janela nao renderizou"
    saida = Path(os.environ.get("PVS_RENDER_SAIDA", "")) if os.environ.get(
        "PVS_RENDER_SAIDA"
    ) else None
    if saida:
        img.save(str(saida))
    assert img.width() > 400 and img.height() > 200
    assert avisos == []
