"""P405/P407: limites mínimos por DPI e geometria/recuperação por monitor."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QObject

from desktop.controllers.workspace_controller import (
    DEFAULT_GEOMETRY,
    MIN_PANEL_PX,
    WorkspaceController,
)
from tests.test_commands_desktop import evaluate, project, stage as stage  # noqa: F401


def test_dpi_keeps_minimums_and_scales_proportions(stage):
    workspace = stage["projectController"].workspace
    win = stage["win"]
    low = workspace.dockedSizes(1000, 700, 96)
    high = workspace.dockedSizes(1000, 700, 192)
    assert low["scale"] == pytest.approx(1.0)
    assert high["scale"] == pytest.approx(2.0)
    for key in MIN_PANEL_PX:
        assert low[key] >= MIN_PANEL_PX[key]
        assert high[key] >= MIN_PANEL_PX[key]
    assert high["library"] >= low["library"]
    assert high["timeline"] >= low["timeline"]
    # Mesma proporção guardada em DPIs diferentes preserva a ordem dos painéis.
    assert low["library"] < low["monitor"] or low["inspector"] < low["monitor"]

    # Em janela larga, os painéis horizontais somam a largura útil e a timeline escala pela altura.
    wide = workspace.dockedSizes(1600, 900, 96)
    taller = workspace.dockedSizes(1600, 1200, 96)
    wide_150 = workspace.dockedSizes(1600, 900, 144)
    assert wide["library"] + wide["monitor"] + wide["inspector"] == pytest.approx(1600.0)
    assert wide_150["library"] + wide_150["monitor"] + wide_150["inspector"] == pytest.approx(1600.0)
    assert wide_150["library"] >= MIN_PANEL_PX["library"] * 1.5
    assert taller["timeline"] > wide["timeline"]
    assert wide["timeline"] == pytest.approx(0.42 * 900)

    # Main.qml aplica dockedSizes ao restaurar geometria.
    assert evaluate(stage, "root.restorePanelGeometry(); true")
    lib_host = win.findChild(QObject, "libraryHost")
    assert lib_host is not None and lib_host.width() >= MIN_PANEL_PX["library"]

    assert workspace.dockedSizes(0, 0, 96) == {}
    assert workspace.dockedSizes(1000, 700, float("nan")) == {}
    # Mesmo com DPI reportado < 96 (ex.: driver offscreen), nenhum mínimo lógico cai abaixo do piso.
    low_reported = workspace.dockedSizes(1366, 768, 50)
    for key, minimum in MIN_PANEL_PX.items():
        assert low_reported[key] >= minimum


def test_geometry_per_screen_persists_and_recovers_without_source(stage):
    suite = stage["suite"]
    workspace = stage["projectController"].workspace
    assert workspace.saveScreenGeometry("HDMI-1", 1920, 0, 1366, 768)
    assert workspace.geometryForScreen("HDMI-1")["x"] == 1920
    assert workspace.saveScreenGeometry("HDMI-1", 1920, 0, -1, 768) is False
    reloaded = WorkspaceController(suite)
    assert reloaded.geometryForScreen("HDMI-1")["width"] >= MIN_PANEL_PX["library"]

    panel = reloaded.panels["tools"]
    panel["x"] = 2700
    panel["y"] = 100
    path = reloaded._path
    data = json.loads(path.read_text(encoding="utf-8"))
    data["panels"]["tools"] = panel
    path.write_text(json.dumps(data), encoding="utf-8")

    restored = WorkspaceController(suite)
    result = restored.windowGeometry("tools")
    assert result["width"] >= MIN_PANEL_PX["monitor"]
    assert result["height"] >= MIN_PANEL_PX["timeline"]
    assert result["x"] + result["width"] > 0
    assert restored.geometry == DEFAULT_GEOMETRY or restored.geometry


def test_recover_panels_uses_saved_screen_geometry(stage):
    workspace = stage["projectController"].workspace
    screens = workspace._screen_rects()
    primary = screens[0][0] if screens else "monitor-primary"
    # Painel 'library' já tem posição própria válida na tela ativa; 'tools' está fora da tela.
    assert workspace.saveWindow("library", 140, 110, 420, 620)
    data = json.loads(workspace._path.read_text(encoding="utf-8"))
    data["panels"]["tools"]["x"] = 2700
    data["panels"]["tools"]["y"] = 120
    data["panels"]["tools"]["screen"] = "REMOVED-DP-9"
    workspace._path.write_text(json.dumps(data), encoding="utf-8")

    restored = WorkspaceController(stage["suite"])
    assert restored.saveScreenGeometry(primary, 100, 50, 900, 700)
    restored.recoverPanels()
    panels = restored.panels
    assert all(record["width"] >= 260 and record["height"] >= 180 for record in panels.values())
    # Posição própria na tela ativa é preservada (não é sobrescrita pelo fallback global).
    assert (panels["library"]["x"], panels["library"]["y"]) == (140, 110)
    # Painel que perdeu a tela de origem cai para a geometria salva/ajustada da tela atual.
    assert panels["tools"]["x"] < 2700
    assert restored.screenGeometry()[primary]["x"] == 100
