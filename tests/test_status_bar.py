"""Item 412: Status Bar na UI REAL.

O controlador (`StatusBarController`) já tem as fontes de dados; este prova
que a BARRA EXISTE na janela e que os rótulos exibem texto de verdade.

Mesmo padrão de `test_history_panel.py`: janela offscreen, itens achados na
árvore visual, bindings verificados via `QQmlExpression`.

Custa ~10s (QML offscreen + probe de GPU) → fica na suite COMPLETA.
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

from PySide6.QtCore import QEventLoop, QObject, QTimer  # noqa: E402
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
from desktop.controllers.status_bar_controller import StatusBarController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402


def _esperar(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _injetar_assets(suite, project_id: str) -> None:
    """Grava dois videos (um com proxy) sem passar pelo FFmpeg."""
    caminho = suite.projects_root / project_id / "project.json"
    projeto = json.loads(caminho.read_text(encoding="utf-8"))
    projeto["settings"] = {"width": 1920, "height": 1080, "fps": 24}
    projeto.setdefault("assets", []).extend(
        [
            {
                "assetId": "fake00001",
                "kind": "video",
                "duration": 6.0,
                "name": "a.mp4",
            },
            {
                "assetId": "fake00002",
                "kind": "video",
                "duration": 6.0,
                "name": "b.mp4",
                "proxyPath": "proxies/fake00002_720p.mp4",
            },
        ]
    )
    caminho.write_text(json.dumps(projeto), encoding="utf-8")


@pytest.fixture()
def palco(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="STATUS"))
    pid = projeto["projectId"]
    _injetar_assets(suite, pid)

    projects = ProjectController(suite)
    projects.openProject(pid)
    media = MediaController(suite)
    media.setProjectId(pid)
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    grade = GradeController(suite)
    grade.setProjectId(pid)
    status = StatusBarController(suite)
    status.setProjectId(pid)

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
    ctx.setContextProperty("statusBarController", status)
    engine.load(str(REPO_ROOT / "desktop" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        shutdown_suite(suite)
        pytest.fail("Main.qml nao carregou (a barra de estado quebrou o QML)")
    win = engine.rootObjects()[0]
    _esperar(700)
    dados = {
        "app": app,
        "suite": suite,
        "engine": engine,
        "win": win,
        "projects": projects,
        "status": status,
        "pid": pid,
    }
    yield dados
    shutdown_suite(suite)


# ---------------------------------------------------------------------------
# Arvore visual (mesmo helper de test_history_panel)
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


def _texto(palco, nome):
    alvo = _achar(palco, nome)
    assert alvo is not None, f"rotulo {nome} nao encontrado na arvore visual"
    return str(alvo.property("text"))


def _avaliar(palco, item, expressao):
    ctx = palco["engine"].rootContext()
    ctx.setContextProperty("__alvo", item)
    expr = QtQml.QQmlExpression(ctx, item, expressao)
    valor = expr.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expr.hasError(), expr.error().toString()
    return valor


# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------


def test_a_barra_esta_na_janela(palco):
    assert _achar(palco, "barraDeEstado") is not None


def test_os_rotulos_mostram_o_projeto(palco):
    resolucao = _texto(palco, "statusResolucao")
    assert "1920" in resolucao and "1080" in resolucao, resolucao
    fps = _texto(palco, "statusFps")
    assert "24" in fps and "fps" in fps, fps


def test_o_proxy_reflete_os_assets(palco):
    proxy = _texto(palco, "statusProxy")
    assert proxy.startswith("Proxy:"), proxy
    assert "1/2" in proxy, proxy  # um dos dois videos tem proxy


def test_o_estado_de_render_e_ocioso(palco):
    render = _texto(palco, "statusRender")
    assert "Render:" in render, render
    assert "ocioso" in render, render


def test_gpu_e_cache_tem_texto(palco):
    gpu = _texto(palco, "statusGpu")
    assert gpu.startswith("GPU:"), gpu
    assert len(gpu) > 4, gpu
    cache = _texto(palco, "statusCache")
    assert cache.startswith("Cache:"), cache


def test_controlador_publica_os_properties(palco):
    status = palco["status"]
    assert status.property("resolution") == "1920x1080"
    assert status.property("fps") == "24 fps"
    assert status.property("proxy") == "Proxy: 1/2"
    assert status.property("cache").startswith("Cache: ")
    assert status.property("gpu").startswith("GPU: ")


def test_qml_da_barra_nao_calcula(palco):
    """Seção 120: o QML só apresenta; toda fonte vem de Property."""
    qml = (REPO_ROOT / "desktop" / "qml" / "PvsStatusBar.qml").read_text(
        encoding="utf-8"
    )
    for needed in ("statusResolucao", "statusFps", "statusProxy", "statusRender",
                   "statusGpu", "statusCache", "controller", "exportCtl"):
        assert needed in qml, f"faltou {needed} no PvsStatusBar"


def test_exclusao_do_projeto_exige_nome_exato(palco):
    """O botão não deve apagar dados antes da confirmação explícita."""
    botao = _achar(palco, "btnExcluirProjeto")
    assert botao is not None
    _avaliar(palco, botao, "__alvo.clicked()")
    _esperar(150)

    dialogo = palco["win"].findChild(QObject, "deleteProjectDialog")
    assert dialogo is not None
    assert dialogo.property("visible") is True
    assert palco["suite"].get_project(palco["pid"])["name"] == "STATUS"
    assert dialogo.property("canConfirm") is False
    assert _avaliar(palco, dialogo, "__alvo.confirmDelete()") is False
    assert palco["suite"].get_project(palco["pid"])["name"] == "STATUS"

    campo = palco["win"].findChild(QObject, "confirmarExclusaoCampo")
    assert campo is not None
    campo.setProperty("text", "status")
    assert dialogo.property("canConfirm") is False
    assert _avaliar(palco, dialogo, "__alvo.confirmDelete()") is False
    assert palco["suite"].get_project(palco["pid"])["name"] == "STATUS"

    campo.setProperty("text", "STATUS")
    assert dialogo.property("canConfirm") is True
    assert _avaliar(palco, dialogo, "__alvo.confirmDelete()") is True
    assert palco["projects"].property("projects") == []
