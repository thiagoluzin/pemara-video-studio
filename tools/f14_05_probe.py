"""Sonda F14.05: uma combinacao resolucao x escala DPI no Main.qml real.

Uso (processo separado por combinacao, porque o Qt so le QT_SCALE_FACTOR
na criacao do QGuiApplication):

    QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=1.25 python tools/f14_05_probe.py \
        1366 768 saida.json pasta_png

O processo carrega o Main.qml de verdade, abre um projeto com um clipe
sintetico, aplica a geometria e mede os paineis na arvore visual. Nao usa
findChild para delegates: a introspeccao do Repeater mente.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT, ROOT / "backend"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QPointF, QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

import config  # noqa: E402
from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.app_controller import AppController  # noqa: E402
from desktop.controllers.audio_controller import AudioController  # noqa: E402
from desktop.controllers.caption_controller import CaptionController  # noqa: E402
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
from desktop.controllers.voice_controller import VoiceController  # noqa: E402
from desktop.controllers.workspace_controller import MIN_PANEL_PX  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

ASSET_ID = "f14asset000"


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def visual_items(item):
    found = []
    try:
        children = item.childItems()
    except AttributeError:
        return found
    for child in children:
        found.append(child)
        found.extend(visual_items(child))
    return found


def find_visual(root, name):
    for item in visual_items(root):
        try:
            if item.objectName() == name:
                return item
        except RuntimeError:
            continue
    return None


def rect_in(item, target) -> dict:
    pos = item.mapToItem(target, QPointF(0, 0))
    return {"x": round(pos.x(), 1), "y": round(pos.y(), 1),
            "width": round(float(item.width()), 1), "height": round(float(item.height()), 1)}


def overlaps(a: dict, b: dict) -> bool:
    return (a["x"] < b["x"] + b["width"] - 1 and b["x"] < a["x"] + a["width"] - 1
            and a["y"] < b["y"] + b["height"] - 1 and b["y"] < a["y"] + a["height"] - 1)


def evaluate(engine, win, source):
    expr = QQmlExpression(QQmlEngine.contextForObject(win), win, source)
    value = expr.evaluate()
    assert not expr.hasError(), expr.error().toString()
    if isinstance(value, tuple):
        value = value[0]
    if hasattr(value, "toVariant"):
        value = value.toVariant()
    return value


def main() -> None:
    if len(sys.argv) < 4:
        raise SystemExit("uso: f14_05_probe.py LARGURA ALTURA JSON [PNG_DIR]")
    width, height = int(sys.argv[1]), int(sys.argv[2])
    out = Path(sys.argv[3])
    png_dir = Path(sys.argv[4]) if len(sys.argv) > 4 else None

    QQuickStyle.setStyle("Fusion")
    work = out.parent / (".qt_" + str(width) + "x" + str(height)
                         + "_dpr" + os.environ.get("QT_SCALE_FACTOR", "1"))
    work.mkdir(parents=True, exist_ok=True)
    config.CONFIG_PATH = work / "config.json"
    config.CONFIG_PATH.write_text(json.dumps({"ai": {"mode": "none"}}), encoding="utf-8")
    QGuiApplication.instance() or QGuiApplication([])

    suite = create_suite(work / "editor_suite")
    controllers = {
        name + "Controller": cls(suite) for name, cls in {
            "project": ProjectController, "timeline": TimelineController,
            "media": MediaController, "export": ExportController,
            "copilot": CopilotController, "grade": GradeController,
            "jobs": JobsController, "caption": CaptionController,
            "audio": AudioController, "multicam": MulticamController,
            "statusBar": StatusBarController, "voice": VoiceController,
        }.items()
    }
    controllers.update(playerController=PlayerController(),
                       settingsController=SettingsController(),
                       appController=AppController(suite, suite.root))
    controllers["playerController"].bindSuite(suite)

    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda rows: warnings.extend(r.toString() for r in rows))
    for name, ctl in controllers.items():
        engine.rootContext().setContextProperty(name, ctl)
    engine.load(str(ROOT / "desktop/qml/Main.qml"))
    if not engine.rootObjects():
        raise SystemExit("Main.qml nao carregou: " + " | ".join(warnings[:4]))
    win = engine.rootObjects()[0]
    source_player = find_visual(win.contentItem(), "sourceMediaPlayer")
    if source_player is not None:
        audio = source_player.property("audioOutput")
        if audio:
            audio.setProperty("volume", 0.0)
            audio.setProperty("muted", True)

    evaluate(engine, win, "setupWizard.close()")
    pid = suite.create_project(ProjectCreate(name="F14.05"))["projectId"]
    path = suite.projects_root / pid / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("assets", []).append(
        {"assetId": ASSET_ID, "kind": "video", "duration": 10.0, "name": "sintetico"})
    path.write_text(json.dumps(data), encoding="utf-8")
    controllers["projectController"].openProject(pid)
    controllers["timelineController"].setProjectId(pid)
    added = controllers["timelineController"].addClipFromAsset("overlay", ASSET_ID, 0.0)

    win.show()
    win.resize(width, height)
    wait(900)

    content = win.contentItem()
    names = ("libraryHost", "monitorsHost", "toolsHost", "timelineHost",
             "editorSplit", "workspaceSplit", "timeline", "sourceMonitor")
    boxes = {}
    for name in names:
        item = find_visual(content, name)
        boxes[name] = rect_in(item, content) if item is not None else None

    dpi_probe = evaluate(engine, win, "({dpr: Screen.devicePixelRatio, pd: Screen.pixelDensity, dpi: Screen.pixelDensity*25.4})")
    dpr = float(dpi_probe["dpr"] or 1.0)
    app_dpi = max(float(dpi_probe["dpi"] or 0.0), 96.0 * dpr)
    scale = min(4.0, max(1.0, app_dpi / 96.0))
    # Contrato F14.05: MIN_PANEL_PX já está em pixels lógicos (DIP), por isso
    # não se multiplica pelo DPR. O valor escalado do controlador é registrado
    # à parte como evidência da adaptação P405.
    minimums = dict(MIN_PANEL_PX)
    controller_minimums = {key: round(value * scale, 1) for key, value in MIN_PANEL_PX.items()}
    docked = controllers["projectController"].workspace.dockedSizes(width, height, app_dpi)
    measured = {
        "library": boxes["libraryHost"]["width"] if boxes["libraryHost"] else 0,
        "monitor": boxes["monitorsHost"]["width"] if boxes["monitorsHost"] else 0,
        "inspector": boxes["toolsHost"]["width"] if boxes["toolsHost"] else 0,
        "timeline": boxes["timelineHost"]["height"] if boxes["timelineHost"] else 0,
    }
    below = {key: {"measured": measured[key], "minimum": minimums[key]}
             for key in minimums if measured[key] < minimums[key] - 0.6}

    side = [boxes[key] for key in ("libraryHost", "monitorsHost", "toolsHost") if boxes[key]]
    overlaps_found = []
    for i in range(len(side)):
        for j in range(i + 1, len(side)):
            if overlaps(side[i], side[j]):
                overlaps_found.append([i, j])
    timeline = boxes["timelineHost"]
    workspace = boxes["workspaceSplit"]
    if timeline and workspace and overlaps(timeline, workspace):
        overlaps_found.append(["timeline", "workspace"])
    # F14.05: nao basta existir -- a timeline e os monitores tem de caber
    # dentro da janela, sem ficar cortados abaixo da area visivel.
    offscreen_boxes = []
    for name in ("monitorsHost", "timelineHost", "timeline", "sourceMonitor"):
        box = boxes[name]
        if box and (box["x"] < -1 or box["y"] < -1
                    or box["x"] + box["width"] > width + 1
                    or box["y"] + box["height"] > height + 1):
            offscreen_boxes.append(name)

    clips = controllers["timelineController"].property("tracks")
    clip_count = sum(len(t.get("clips", [])) for t in clips) if isinstance(clips, list) else -1
    sequence = {
        "projectOpen": bool(controllers["projectController"].property("currentProjectId")),
        "clipAdded": bool(added),
        "clipCount": clip_count,
        "timelineVisible": bool(boxes["timelineHost"] and boxes["timelineHost"]["height"] > 0),
        "monitorVisible": bool(boxes["monitorsHost"] and boxes["monitorsHost"]["width"] > 0
                               and boxes["monitorsHost"]["height"] > 0),
        "sourceMonitorVisible": bool(boxes["sourceMonitor"] and boxes["sourceMonitor"]["width"] > 0),
    }
    result = {
        "requested": {"width": width, "height": height,
                      "qtScaleFactor": os.environ.get("QT_SCALE_FACTOR", "1")},
        "window": {"width": round(float(win.width()), 1), "height": round(float(win.height()), 1)},
        "screen": {"dpr": dpi_probe["dpr"], "pixelDensity": round(float(dpi_probe["pd"]), 4),
                   "appDpi": round(app_dpi, 2), "scaleUsed": round(scale, 4)},
        "minimumsLogicalPx": minimums,
        "controllerScaledMinimumsPx": controller_minimums,
        "dockedSizes": docked,
        "measuredLogicalPx": measured,
        "belowMinimum": below,
        "boxes": boxes,
        "overlaps": overlaps_found,
        "outsideWindow": offscreen_boxes,
        "operable": sequence,
        "warnings": warnings[:10],
        "ok": (not below and not overlaps_found and not offscreen_boxes
               and all(sequence.values())),
    }
    if png_dir:
        png_dir.mkdir(parents=True, exist_ok=True)
        shot = png_dir / f"{width}x{height}_dpr{dpi_probe['dpr']}.png"
        result["screenshot"] = str(shot)
        win.grabWindow().save(str(shot))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("F14_PROBE=" + json.dumps({"ok": result["ok"], "window": result["window"],
                                    "scale": result["screen"]["scaleUsed"],
                                    "measured": measured, "minimums": minimums,
                                    "overlaps": overlaps_found,
                                    "outsideWindow": offscreen_boxes,
                                    "operable": sequence}))
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    controllers["multicamController"].shutdown()
    controllers["mediaController"].shutdown()
    controllers["projectController"].shutdown()
    win.close()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    controllers["playerController"].preview.shutdown()
    controllers["playerController"].pauseSequence()
    shutdown_suite(suite)


if __name__ == "__main__":
    main()
