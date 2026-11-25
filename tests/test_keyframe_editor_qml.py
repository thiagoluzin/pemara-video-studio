"""Item 17: o Editor de Curvas na UI REAL.

O nucleo puro esta em `test_keyframe_editor.py` e a ponte em
`test_timeline_keyframes.py`. Aqui se prova que O USUARIO TEM OS CONTROLES --
o painel existe na aba, a curva desenha os dados do clipe, o clique cria o
keyframe no tempo e valor clicados, o combo troca a interpolacao e o botao de
remover apaga. E o mesmo padrao de `test_effect_stack_qml.py`: janela de
verdade, controles na arvore VISUAL, manipuladores acionados EMITINDO os
proprios sinais.

Custa segundos: fica na suite COMPLETA.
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


@pytest.fixture()
def palco(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="CURVAS"))
    pid = projeto["projectId"]
    # Clipe de sobreposicao com asset FAKE: o painel so anima na V2.
    caminho = suite.projects_root / pid / "project.json"
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    dados.setdefault("assets", []).append(
        {"assetId": "imgfake01", "kind": "image", "duration": 10.0,
         "name": "imgfake01.png"}
    )
    caminho.write_text(json.dumps(dados), encoding="utf-8")
    projects = ProjectController(suite)
    projects.openProject(pid)
    media = MediaController(suite)
    media.setProjectId(pid)
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    assert controller.addClipFromAsset("overlay", "imgfake01", 0.0) is True
    clip_id = next(
        c["clipId"]
        for t in controller.property("tracks")
        if t["trackId"] == "overlay"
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
        pytest.fail("Main.qml nao carregou (o Editor de Curvas quebrou o QML)")
    win = engine.rootObjects()[0]
    _esperar(900)
    dados = {
        "app": app,
        "suite": suite,
        "engine": engine,
        "win": win,
        "controller": controller,
        "clip_id": clip_id,
        "pid": pid,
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
    """O MouseArea: tipo de QML nao carrega o nome da classe C++.

    Varrer `range(methodCount())` e nao a partir de `methodOffset()`: num tipo
    declarado em QML o sinal `clicked` pode estar ABAIXO do offset (armadilha
    nova, item 76). E o alvo as vezes E o item clicavel (Button), nao um pai.
    """
    for filho in [alvo, *_visuais(alvo)]:
        mo = filho.metaObject()
        assinaturas = [
            bytes(mo.method(i).methodSignature()).decode(errors="replace")
            for i in range(mo.methodCount())
        ]
        if any(s.startswith("clicked(") for s in assinaturas):
            return filho
    return None


def _pos(item, prop):
    """Posicao/tamanho de um item como numero (QML devolve tupla/funcao)."""
    valor = getattr(item, prop)
    if callable(valor):
        valor = valor()
    return float(valor)


def _avaliar(palco, item, expr):
    ctx = palco["engine"].rootContext()
    ctx.setContextProperty("__alvo", item)
    expressao = QtQml.QQmlExpression(ctx, item, expr)
    valor = expressao.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expressao.hasError(), expressao.error().toString()
    return valor


def _aba_curvas(palco):
    """Ativa a aba Curvas (o StackLayout so dimensiona a aba ativa)."""
    _avaliar(
        palco, palco["win"], "(function(){ __alvo.abaFerramentas = 4; return 1; })()"
    )
    _esperar(400)


def _clip(palco):
    return next(
        c
        for c in palco["suite"].get_project(palco["pid"])["clips"]
        if c["clipId"] == palco["clip_id"]
    )


def test_o_painel_existe_na_aba_curvas(palco):
    _aba_curvas(palco)
    assert _achar(palco, "editorDeCurvas") is not None
    assert _achar(palco, "curvaArea") is not None
    assert _achar(palco, "curvaMouse") is not None
    assert _achar(palco, "curvaLosango") is not None
    assert _achar(palco, "curvaLegenda") is not None
    assert _achar(palco, "curvaNotaTempo") is not None
    # Os botoes das cinco propriedades estao na tela.
    for prop in ("opacity", "x", "y", "scale", "rotation"):
        assert _achar(palco, f"curvaProp_{prop}") is not None


def test_o_grafico_desenha_a_curva_do_clipe(palco):
    controller = palco["controller"]
    # A duracao de SAIDA do clipe e medida no projeto: com asset FAKE a suite
    # pode nao dar os 10 s da ficha. Os keyframes usam a mesma duracao que o
    # painel vai usar.
    duracao = controller.property("keyframeGraph")["duracao"]
    assert duracao > 0
    controller.addKeyframe(0.0, 0.0)
    controller.addKeyframe(duracao / 2.0, 1.0)
    _aba_curvas(palco)
    _esperar(300)
    # As amostras da curva existem (a polilinha veio do nucleo).
    amostras = [
        f for f in _visuais(palco["win"].contentItem())
        if "curvaAmostra_" in (f.objectName() or "")
    ]
    assert len(amostras) >= 48
    # Os diamantes caem onde o DADO diz: o primeiro no canto inferior esquerdo
    # (t=0 da duracao de SAIDA, valor minimo) e o segundo no fim da largura.
    area = _achar(palco, "curvaArea")
    largura = _avaliar(palco, area, "__alvo.width")
    altura = _avaliar(palco, area, "__alvo.height")
    diamante = _achar(palco, "curvaPonto_0")
    assert diamante is not None
    canais = _pos(diamante, "x") / (largura - _pos(diamante, "width"))
    assert canais == pytest.approx(0.0, abs=1e-3)
    assert (1.0 - _pos(diamante, "y") / (altura - _pos(diamante, "height"))) == pytest.approx(
        0.0, abs=1e-3
    )
    diamante = _achar(palco, "curvaPonto_1")
    assert diamante is not None
    assert (_pos(diamante, "x") / (largura - _pos(diamante, "width"))) == pytest.approx(
        0.5, abs=1e-3
    )


def test_clique_na_area_cria_keyframe_no_tempo_e_valor(palco):
    _aba_curvas(palco)
    painel = _achar(palco, "editorDeCurvas")
    area = _achar(palco, "curvaArea")
    largura = _avaliar(palco, area, "__alvo.width")
    altura = _avaliar(palco, area, "__alvo.height")
    assert largura > 0 and altura > 0
    # Canto superior direito: fim do clipe, valor maximo (opacidade 1).
    duracao = palco["controller"].property("keyframeGraph")["duracao"]
    _avaliar(
        palco, painel, f"(function(){{ __alvo.clicarEm({largura}, 0); return 1; }})()"
    )
    _esperar(300)
    pontos = _clip(palco).get("keyframes", {}).get("opacity", [])
    assert len(pontos) == 1
    assert pontos[0]["t"] == pytest.approx(duracao, abs=0.01)
    assert pontos[0]["v"] == pytest.approx(1.0, abs=0.01)
    # O diamante apareceu na arvore visual, na borda direita do grafico.
    diamante = _achar(palco, "curvaPonto_0")
    assert diamante is not None
    assert (_pos(diamante, "x") / (largura - _pos(diamante, "width"))) == pytest.approx(
        1.0, abs=0.02
    )


def test_o_combo_de_interpolacao_troca_o_tipo(palco):
    controller = palco["controller"]
    controller.addKeyframe(1.0, 0.5)
    _aba_curvas(palco)
    _esperar(300)
    combo = _achar(palco, "curvaTipo_0")
    assert combo is not None
    # "ease-in" e o quarto nome da lista do item 17 (linear/hold/bezier/ease-in).
    _avaliar(
        palco, combo, "(function(){ __alvo.currentIndex = 3; __alvo.activated(3); return 1; })()"
    )
    _esperar(300)
    pontos = _clip(palco).get("keyframes", {}).get("opacity", [])
    assert pontos[0]["type"] == "ease-in"


def test_o_botao_de_remover_tira_o_ponto(palco):
    controller = palco["controller"]
    controller.addKeyframe(1.0, 0.5)
    controller.addKeyframe(2.0, 0.6)
    _aba_curvas(palco)
    _esperar(300)
    alvo = _achar(palco, "curvaRemove_0")
    assert alvo is not None
    area = _area_de_clique(alvo)
    assert area is not None
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    pontos = _clip(palco).get("keyframes", {}).get("opacity", [])
    assert len(pontos) == 1
    # A linha sumiu junto com o ponto.
    assert _achar(palco, "curvaValor_1") is None
    assert _achar(palco, "curvaValor_0") is not None