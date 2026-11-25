"""Item 351: painel de QC. Helpers puros + uma passada pela suite."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.qc import (  # noqa: E402
    hot_gain_clips,
    missing_fonts,
    size_mismatches,
    timeline_gaps,
)
from editor_suite import ClipCreate, ProjectCreate  # noqa: E402


def test_timeline_gaps_acha_buracos_e_cauda():
    clips = [
        {"track": "video", "timelineStart": 0.0, "duration": 2.0},
        {"track": "video", "timelineStart": 3.0, "duration": 2.0},
        {"track": "audio", "timelineStart": 0.0, "duration": 3.0},
    ]
    buracos = timeline_gaps(clips, 6.0)
    assert buracos == [
        {"start": 2.0, "end": 3.0},
        {"start": 5.0, "end": 6.0},
    ]


def test_timeline_gaps_com_velocidade():
    clips = [{"track": "video", "timelineStart": 0.0, "duration": 4.0, "speed": 2.0}]
    # 4 s de fonte a 2x ocupam 2 s; sobra de 2 s ate o fim.
    assert timeline_gaps(clips, 3.0) == [{"start": 2.0, "end": 3.0}]


def test_size_mismatches():
    project = {
        "width": 1920,
        "height": 1080,
        "assets": [
            {"assetId": "assetok1", "width": 1920, "height": 1080},
            {"assetId": "assetpeq1", "width": 1280, "height": 720},
        ],
        "clips": [
            {"clipId": "c1", "track": "video", "assetId": "assetok1"},
            {"clipId": "c2", "track": "video", "assetId": "assetpeq1"},
        ],
    }
    achados = size_mismatches(project)
    assert [item["clipId"] for item in achados] == ["c2"]


def test_hot_gain_clips():
    project = {
        "clips": [
            {"clipId": "c1", "volume": 1.0},
            {"clipId": "c2", "volume": 1.8},
        ]
    }
    assert [item["clipId"] for item in hot_gain_clips(project)] == ["c2"]


def test_missing_fonts():
    project = {
        "captionStyle": {"font": "C:/naoexiste.ttf"},
        "clips": [
            {"captionStyle": {"font": "C:/ok.ttf"}},
            {"captionStyle": {}},
        ],
    }
    faltando = missing_fonts(project, lambda p: p.endswith("ok.ttf"))
    assert faltando == ["C:/naoexiste.ttf"]


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _inject_asset(suite, pid, asset_id, kind, duration, **extra):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    asset = {
        "assetId": asset_id,
        "kind": kind,
        "duration": duration,
        "name": f"{asset_id}.mp4",
        "relativePath": "media/naoexiste.mp4",
    }
    asset.update(extra)
    project.setdefault("assets", []).append(asset)
    path.write_text(json.dumps(project), encoding="utf-8")


def test_media_controller_delega_qc():
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.instance() or QCoreApplication([])
    from desktop.controllers.media_controller import MediaController

    class FakeSuite:
        def get_proxy_settings(self, _pid):
            return {}

        def run_quality_check(self, _pid, deep=False):
            return {"ok": True, "deep": deep, "counts": {}, "findings": {}}

    ctl = MediaController(FakeSuite())
    ctl.setProjectId("p1")
    assert ctl.runQualityCheck(False)["ok"] is True


def test_quality_check_na_suite(suite):
    pid = suite.create_project(
        ProjectCreate(name="QC", width=1920, height=1080)
    )["projectId"]
    _inject_asset(suite, pid, "assetpeq1", "video", 5.0, width=640, height=480)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=1,
            track="video",
            assetId="assetpeq1",
            sourceStart=0.0,
            sourceEnd=1.0,
            timelineStart=0.5,
        ),
    )
    relatorio = suite.run_quality_check(pid)
    assert relatorio["deep"] is False
    assert relatorio["counts"]["offlineMedia"] == 1
    assert relatorio["counts"]["wrongSequenceSize"] == 1
    assert relatorio["counts"]["blackGaps"] >= 1
    assert relatorio["ok"] is False


def test_preflight_export_bloqueia_offline(suite):
    pid = suite.create_project(ProjectCreate(name="PF"))["projectId"]
    _inject_asset(suite, pid, "assetfake01", "video", 5.0)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=1,
            track="video",
            assetId="assetfake01",
            sourceStart=0.0,
            sourceEnd=1.0,
            timelineStart=0.0,
        ),
    )
    info = suite.preflight_export(pid)
    assert info["ok"] is False
    assert "OFFLINE_MEDIA" in {b["code"] for b in info["blockers"]}


def test_preflight_export_bloqueia_sequencia_vazia(suite):
    pid = suite.create_project(ProjectCreate(name="PF2"))["projectId"]
    info = suite.preflight_export(pid)
    assert info["ok"] is False
    assert "NO_CONTENT" in {b["code"] for b in info["blockers"]}
