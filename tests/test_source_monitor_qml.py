"""Item 6 / 145-151: Source Monitor na UI REAL.

Viewer separado do Programa: abre o asset ANTES da timeline, marca In/Out
e manda o trecho via Insert/Overwrite com recorte (insertAssetRange /
overwriteAssetRange). Lift/Extract operam na selecao da timeline.

Duas camadas:
1. estatica: controles existem e respeitam a secao 120 + regra de cor;
2. viva: Main.qml carrega offscreen e a aba Fonte aparece.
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


def test_source_monitor_tem_in_out_insert_overwrite_lift_extract():
    texto = _texto_qml("SourceMonitor.qml")
    # 145: viewer separado com player proprio (nao rouba o do Programa).
    assert "MediaPlayer" in texto
    assert "VideoOutput" in texto
    # 146: In/Out + recorte.
    assert "sourceIn" in texto and "sourceOut" in texto
    assert "marcarIn" in texto and "marcarOut" in texto
    assert "insertAssetRange" in texto and "overwriteAssetRange" in texto
    # 147/148: Insert + Overwrite.
    assert "Inserir" in texto and "Sobrescrever" in texto
    # 149/150: Lift + Extract via selecao.
    assert "deleteSelected" in texto and "rippleDeleteSelected" in texto
    # Regra secao 120.
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in texto


def test_source_monitor_no_main_com_aba_fonte():
    main = _texto_qml("Main.qml")
    assert "SourceMonitor" in main
    assert "abaMonitor" in main
    assert "Fonte" in main and "Programa" in main


def test_source_monitor_abre_na_janela_real(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    assert app is not None
    suite = create_suite(tmp_path / "editor_suite")
    try:
        projeto = suite.create_project(ProjectCreate(name="Fonte"))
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
        assert engine.rootObjects(), "Main.qml nao carregou com o Source Monitor"
    finally:
        shutdown_suite(suite)
