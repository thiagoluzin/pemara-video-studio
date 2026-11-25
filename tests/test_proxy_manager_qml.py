"""Proxy Manager na UI REAL (plano Premiere, itens 247-251).

A Biblioteca ganha barra de proxy: toggle [ PROXY ]/[ ORIGINAL ], preset
padrao (540p/720p/1080p) e modo automatico; o cartao gera com o preset,
anexa proxy externo e desanexa. O player invalida os caminhos ao alternar.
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


def _texto_qml(nome: str) -> str:
    return (REPO_ROOT / "desktop" / "qml" / nome).read_text(encoding="utf-8")


def test_proxy_manager_tem_toggle_preset_auto_e_cartao():
    texto = _texto_qml("MediaBin.qml")
    # 250: toggle [ ORIGINAL ] <-> [ PROXY ] + invalida caminhos do player.
    assert "[ PROXY ]" in texto and "[ ORIGINAL ]" in texto
    assert "setProxyEnabled" in texto
    assert "invalidatePaths" in texto
    # 248: preset padrao usado na geracao do cartao.
    assert "540p" in texto and "1080p" in texto
    assert "createProxyWithPreset" in texto
    assert "setProxyPreset" in texto
    # 251: automatico no import.
    assert "setAutoProxy" in texto
    # 249: anexar externo + desanexar.
    assert "attachProxyFile" in texto
    assert "detachProxy" in texto
    # Regra secao 120.
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in texto


def test_proxy_manager_abre_na_janela_real(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    assert app is not None
    suite = create_suite(tmp_path / "editor_suite")
    try:
        projeto = suite.create_project(ProjectCreate(name="Proxy"))
        projects = ProjectController(suite)
        assert projects.openProject(projeto["projectId"]) is True
        media = MediaController(suite)
        media.setProjectId(projeto["projectId"])
        timeline = TimelineController(suite)
        timeline.setProjectId(projeto["projectId"])

        engine = QtQml.QQmlApplicationEngine()
        ctx = engine.rootContext()
        ctx.setContextProperty("projectController", projects)
        ctx.setContextProperty("mediaController", media)
        ctx.setContextProperty("playerController", PlayerController())
        ctx.setContextProperty("timelineController", timeline)
        ctx.setContextProperty("exportController", ExportController(suite))
        ctx.setContextProperty("copilotController", CopilotController(suite))
        ctx.setContextProperty("settingsController", SettingsController())
        from desktop.controllers.app_controller import AppController  # noqa: E402
        from desktop.controllers.audio_controller import AudioController  # noqa: E402
        from desktop.controllers.caption_controller import CaptionController  # noqa: E402
        from desktop.controllers.grade_controller import GradeController  # noqa: E402
        from desktop.controllers.jobs_controller import JobsController  # noqa: E402
        from desktop.controllers.multicam_controller import MulticamController  # noqa: E402
        ctx.setContextProperty("audioController", AudioController(suite))
        ctx.setContextProperty("captionController", CaptionController(suite))
        ctx.setContextProperty("gradeController", GradeController(suite))
        ctx.setContextProperty("jobsController", JobsController(suite))
        ctx.setContextProperty("multicamController", MulticamController(suite))
        ctx.setContextProperty("appController", AppController(suite, tmp_path))

        engine.load(str(REPO_ROOT / "desktop" / "qml" / "Main.qml"))
        assert engine.rootObjects(), "Main.qml nao carregou com o Proxy Manager"
    finally:
        shutdown_suite(suite)
