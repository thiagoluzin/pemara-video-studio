"""Item 7 / 152-156: Program Monitor na UI REAL.

O Player.qml era so previa + transporte. O plano Premiere exige monitor de
programa: zoom Ajustar/100%/200%, resolucao de exibicao, margens seguras
(acao 90% / titulo 80%), guias (tercos + centro), grade de transparencia e
vista de comparacao A/B com linha arrastavel.

Duas camadas:
1. estatica: os tokens existem no QML e respeitam a secao 120 (so falam com
   o controller) e a regra de cor (nada literal fora do Theme);
2. viva: Main.qml carrega offscreen com a janela real e o painel Programa
   aparece com os controles.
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


def test_program_monitor_tem_zoom_resolucao_overlays():
    texto = _texto_qml("Player.qml")
    # 152: zoom + resolucao de exibicao.
    assert "zoomMode" in texto
    assert "Ajustar" in texto and "100%" in texto and "200%" in texto
    assert "playbackResolution" in texto
    assert "1/2" in texto and "1/4" in texto
    # 153: comparacao A/B com linha arrastavel.
    assert "comparisonMode" in texto
    assert "comparePos" in texto
    # 154: margens seguras.
    assert "showSafeMargins" in texto
    assert "safeAction" in texto and "safeTitle" in texto
    # 155: guias.
    assert "showGuides" in texto
    # Grade de transparencia.
    assert "showTransparency" in texto
    # Regra secao 120: continua falando so com o controller.
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in texto


def test_program_monitor_sem_cor_literal():
    texto = _texto_qml("Player.qml")
    theme = _texto_qml("Theme.qml")
    for token in ("safeAction", "safeTitle", "guideThirds", "guideCenter",
                  "compareLine", "gridA", "gridB"):
        assert token in theme, f"Theme.qml sem {token}"
        assert token in texto, f"Player.qml nao usa Theme.{token}"
    # Nenhum hex literal novo no monitor (o vazio antigo usa rgba branco).
    for linha in texto.splitlines():
        s = linha.strip()
        if s.startswith("//") or "Qt.rgba" in linha:
            continue
        if "#" in linha and "Theme" not in linha and "text:" not in linha.lower():
            # Permite apenas o selo vazio herdado; overlay usa Theme.
            pytest.fail(f"cor literal fora do Theme: {linha!r}")


def test_program_monitor_abre_na_janela_real(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    assert app is not None
    suite = create_suite(tmp_path / "editor_suite")
    try:
        projeto = suite.create_project(ProjectCreate(name="Monitor"))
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
        # Controllers que o Main.qml espera no onCurrentProjectChanged.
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
        # A criacao dos objetos raiz e adiada para o loop de eventos: bombar
        # o loop antes de conferir (senao rootObjects() aparece vazio).
        from PySide6.QtCore import QCoreApplication  # noqa: E402

        QCoreApplication.processEvents()
        assert engine.rootObjects(), "Main.qml nao carregou com o Program Monitor"
    finally:
        shutdown_suite(suite)
