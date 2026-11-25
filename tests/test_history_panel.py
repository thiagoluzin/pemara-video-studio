"""Item 294: o painel de Historico na UI REAL.

O nucleo (`TaskHistory.states`/`jump_to`) tem prova em `test_task_groups.py`;
este prova que o USUARIO TEM O PAINEL: a lista de acoes aparece, o estado
atual fica marcado e clicar num estado salta para ele (desfaz/refaz).

Mesmo padrao de `test_effects_browser_qml.py`: janela de verdade, itens
achados na arvore VISUAL e o manipulador acionado emitindo o proprio sinal.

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
QtQuick = pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

QQuickStyle.setStyle("Fusion")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.copilot_controller import CopilotController  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.grade_controller import GradeController  # noqa: E402
from desktop.controllers.jobs_controller import JobsController  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from desktop.controllers.multicam_controller import MulticamController  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.project_controller import ProjectController  # noqa: E402
from desktop.controllers.settings_controller import SettingsController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402


def _esperar(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _injetar_video(suite, project_id, apelido="vidhist", duration=6.0):
    asset_id = f"fake{apelido}".ljust(8, "0")
    caminho = suite.projects_root / project_id / "project.json"
    projeto = json.loads(caminho.read_text(encoding="utf-8"))
    projeto.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": "video", "duration": duration, "name": "fake.mp4"}
    )
    caminho.write_text(json.dumps(projeto), encoding="utf-8")
    return asset_id


@pytest.fixture()
def palco(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="HIST"))
    pid = projeto["projectId"]
    projects = ProjectController(suite)
    projects.openProject(pid)
    media = MediaController(suite)
    media.setProjectId(pid)
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    grade = GradeController(suite)
    grade.setProjectId(pid)

    asset = _injetar_video(suite, pid)
    # DUAS acoes: duas insercoes viram dois estados (mais o inicial).
    assert timeline.addClipFromAsset("video", asset, 0.0) is True
    assert timeline.addClipFromAsset("video", asset, 6.0) is True
    assert len(timeline.property("historyItems")) == 3

    engine = QtQml.QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("projectController", projects)
    ctx.setContextProperty("mediaController", media)
    ctx.setContextProperty("playerController", PlayerController())
    ctx.setContextProperty("timelineController", timeline)
    ctx.setContextProperty("gradeController", grade)
    ctx.setContextProperty("multicamController", MulticamController(suite))
    ctx.setContextProperty("exportController", ExportController(suite))
    ctx.setContextProperty("copilotController", CopilotController(suite))
    ctx.setContextProperty("jobsController", JobsController(suite))
    ctx.setContextProperty("settingsController", SettingsController())
    engine.load(str(REPO_ROOT / "desktop" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        shutdown_suite(suite)
        pytest.fail("Main.qml nao carregou (o painel de Historico quebrou o QML)")
    win = engine.rootObjects()[0]
    _esperar(900)
    dados = {"app": app, "suite": suite, "engine": engine, "win": win, "timeline": timeline}
    _abrir_historico(dados)
    yield dados
    shutdown_suite(suite)


# ---------------------------------------------------------------------------
# Arvore VISUAL (Repeater/ListView nao sao alcancados por findChildren).
# ---------------------------------------------------------------------------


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


def _avaliar(palco, item, expr):
    ctx = palco["engine"].rootContext()
    ctx.setContextProperty("__alvo", item)
    expressao = QtQml.QQmlExpression(ctx, item, expr)
    valor = expressao.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expressao.hasError(), expressao.error().toString()
    return valor


def _abrir_historico(palco):
    """A 8a aba do painel de Ferramentas. Sem isto o StackLayout nao a dispoe."""
    _avaliar(palco, palco["win"], "abaFerramentas = 7")
    _esperar(300)


def _linhas(palco):
    return [
        filho
        for filho in _visuais(palco["win"].contentItem())
        if filho.objectName() == "historicoItem"
    ]


def _linha_do_indice(palco, indice):
    prefixo = f"{indice}. "
    for linha in _linhas(palco):
        texto = str(linha.property("text"))
        if texto.startswith(prefixo):
            return linha
    return None


def _cliques_no_video(palco):
    return sum(
        len(t.get("clips", []))
        for t in palco["timeline"].property("tracks")
        if t["trackId"] == "video"
    )


# ---------------------------------------------------------------------------
# O painel existe e recebe as acoes
# ---------------------------------------------------------------------------


def test_o_painel_esta_na_janela(palco):
    assert _achar(palco, "painelHistorico") is not None
    assert _achar(palco, "historicoLista") is not None


def test_a_lista_traz_o_inicial_e_as_acoes(palco):
    lista = _achar(palco, "historicoLista")
    assert lista is not None
    assert lista.property("count") == 3, "faltam o estado inicial e/ou as acoes"
    # O estado atual e o ultimo (indice 2).
    assert palco["timeline"].property("historyIndex") == 2
    assert _linha_do_indice(palco, 0) is not None
    assert _linha_do_indice(palco, 2) is not None


def test_clicar_no_inicial_desfaz_tudo(palco):
    linha = _linha_do_indice(palco, 0)
    assert linha is not None
    _avaliar(palco, linha, "__alvo.clicked()")
    _esperar(300)
    assert _cliques_no_video(palco) == 0, "o estado inicial nao voltou"
    assert palco["timeline"].property("historyIndex") == 0


def test_clicar_no_ultimo_refaz_tudo(palco):
    _avaliar(palco, _linha_do_indice(palco, 0), "__alvo.clicked()")
    _esperar(250)
    assert _cliques_no_video(palco) == 0

    linha = _linha_do_indice(palco, 2)
    assert linha is not None
    _avaliar(palco, linha, "__alvo.clicked()")
    _esperar(300)
    assert _cliques_no_video(palco) == 2, "o refazer pelo painel nao voltou"
    assert palco["timeline"].property("historyIndex") == 2


def test_edicao_nova_limpa_o_futuro_na_lista(palco):
    """Depois de desfazer e editar de novo, o redo some da lista."""
    _avaliar(palco, _linha_do_indice(palco, 0), "__alvo.clicked()")
    _esperar(250)
    assert palco["timeline"].property("historyIndex") == 0
    assert len(palco["timeline"].property("historyItems")) == 3, "o futuro sumiu cedo"

    # Uma acao nova zera o "refazer": a lista volta a ter inicial + 1.
    assert palco["timeline"].addClipFromAsset("video", _injetar_asset(palco), 0.0) is True
    assert _cliques_no_video(palco) == 1
    itens = palco["timeline"].property("historyItems")
    assert len(itens) == 2, f"o redo nao foi cortado: {itens}"
    assert palco["timeline"].property("historyIndex") == 1
    _esperar(250)  # a lista do QML recria o delegate no proximo ciclo
    assert _linha_do_indice(palco, 1) is not None


def _injetar_asset(palco):
    """Asset ja gravado no projeto (o da fixture) para uma edicao nova."""
    return "fakevidhist"
