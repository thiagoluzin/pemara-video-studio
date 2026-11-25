"""Item 20: multicam (nucleo, sem FFmpeg).

Cria uma fonte com 2+ angulos, sincroniza por in/out point, timecode, marker e
correlacao de envelope de audio, e aplica cortes de camera na timeline. Assets
sao injetados direto no JSON. A integracao FFmpeg da sincronia por audio esta
em `test_multicam_sync.py`.
"""

from __future__ import annotations

import json
import os
import struct
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_core.multicam_sync import (  # noqa: E402
    FRAME_SAMPLES,
    best_lag,
    energy_envelope,
)
from editor_suite import (  # noqa: E402
    ClipCreate,
    MulticamAngleCut,
    MulticamCreate,
    MulticamCut,
    ProjectCreate,
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="MC"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _inject_asset(suite, pid, asset_id, kind, duration):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": kind, "duration": duration, "name": f"{asset_id}.mp4"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")


def _multicam_dois_angulos(suite, dur1=10.0, dur2=6.0, sync="inpoint"):
    pid = _pid(suite)
    _inject_asset(suite, pid, "camfake01", "video", dur1)
    _inject_asset(suite, pid, "camfake02", "video", dur2)
    info = suite.create_multicam(
        pid,
        MulticamCreate(
            expectedRevision=_rev(suite, pid),
            assetIds=["camfake01", "camfake02"],
            sync=sync,
        ),
    )
    return pid, info["multicam"]


def test_criar_multicam_inpoint(suite):
    _pid_, multicam = _multicam_dois_angulos(suite, sync="inpoint")
    assert multicam["sync"] == "inpoint"
    assert len(multicam["angles"]) == 2
    assert all(angle["offset"] == 0.0 for angle in multicam["angles"])


def test_multicam_outpoint_alinha_os_fins(suite):
    _pid_, multicam = _multicam_dois_angulos(suite, dur1=10.0, dur2=6.0, sync="outpoint")
    offsets = [angle["offset"] for angle in multicam["angles"]]
    assert offsets == [0.0, 4.0]


def test_multicam_cut_vira_clipes(suite):
    pid, multicam = _multicam_dois_angulos(suite, dur1=10.0, dur2=6.0, sync="outpoint")
    a0, a1 = (angle["angleId"] for angle in multicam["angles"])
    resultado = suite.multicam_cut(
        pid,
        MulticamCut(
            expectedRevision=_rev(suite, pid),
            multicamId=multicam["multicamId"],
            cuts=[
                MulticamAngleCut(angleId=a0, start=0.0, duration=2.0),
                MulticamAngleCut(angleId=a1, start=4.0, duration=1.5),
            ],
        ),
    )
    clips = [c for c in resultado["project"]["clips"] if c["track"] == "video"]
    assert len(clips) == 2
    assert [c["timelineStart"] for c in clips] == [0.0, 4.0]
    # O 2o ângulo inicia no tempo global 4: fonte 0, sem clamp.
    assert clips[1]["assetId"] == "camfake02"
    assert clips[1]["sourceStart"] == 0.0
    assert all(c["multicamId"] == multicam["multicamId"] for c in clips)
    assert {c["angleId"] for c in clips} == {a0, a1}


def test_multicam_cut_substitui_o_que_colide(suite):
    pid, multicam = _multicam_dois_angulos(suite, dur1=10.0, dur2=6.0)
    a0 = multicam["angles"][0]["angleId"]
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId="camfake01",
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    resultado = suite.multicam_cut(
        pid,
        MulticamCut(
            expectedRevision=_rev(suite, pid),
            multicamId=multicam["multicamId"],
            cuts=[MulticamAngleCut(angleId=a0, start=0.0, duration=2.0)],
        ),
    )
    clips = [c for c in resultado["project"]["clips"] if c["track"] == "video"]
    assert len(clips) == 1
    assert clips[0]["multicamId"] == multicam["multicamId"]


def test_energy_envelope_conta_energia():
    alto = struct.pack("<" + "h" * FRAME_SAMPLES, *([20000] * FRAME_SAMPLES))
    baixo = struct.pack("<" + "h" * FRAME_SAMPLES, *([1000] * FRAME_SAMPLES))
    envelope = energy_envelope(alto + baixo)
    assert len(envelope) == 2
    assert envelope[0] > envelope[1] > 0


def test_best_lag_acha_atraso_conhecido():
    base = [0.0] * 5 + [1.0, 0.2, 0.9, 0.0] * 4 + [0.0] * 5
    atrasado = [0.0] * 3 + base
    assert best_lag(base, atrasado, 8) == 3
    assert best_lag(base, base, 8) == 0


def test_multicam_timecode_alinha_pelo_timecode_inicial(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "camfake01", "video", 10.0)
    _inject_asset(suite, pid, "camfake02", "video", 10.0)
    info = suite.create_multicam(
        pid,
        MulticamCreate(
            expectedRevision=_rev(suite, pid),
            assetIds=["camfake01", "camfake02"],
            sync="timecode",
            syncPoints={"camfake01": 3600.0, "camfake02": 3597.5},
        ),
    )
    offsets = [angle["offset"] for angle in info["multicam"]["angles"]]
    assert offsets == [2.5, 0.0]


def test_multicam_marker_exige_ponto_por_angulo(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "camfake01", "video", 10.0)
    _inject_asset(suite, pid, "camfake02", "video", 10.0)
    with pytest.raises(EditorSuiteError) as caught:
        suite.create_multicam(
            pid,
            MulticamCreate(
                expectedRevision=_rev(suite, pid),
                assetIds=["camfake01", "camfake02"],
                sync="marker",
                syncPoints={"camfake01": 1.0},
            ),
        )
    assert caught.value.code == "SYNC_POINT_MISSING"


def test_multicam_marker_alinha_os_pontos(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "camfake01", "video", 10.0)
    _inject_asset(suite, pid, "camfake02", "video", 10.0)
    info = suite.create_multicam(
        pid,
        MulticamCreate(
            expectedRevision=_rev(suite, pid),
            assetIds=["camfake01", "camfake02"],
            sync="marker",
            syncPoints={"camfake01": 1.0, "camfake02": 1.25},
        ),
    )
    byasset = {a["assetId"]: a for a in info["multicam"]["angles"]}
    assert byasset["camfake01"]["offset"] == 0.25
    assert byasset["camfake02"]["offset"] == 0.0
    assert byasset["camfake01"]["syncPoint"] == 1.0


def test_multicam_cut_angulo_invalido(suite):
    pid, multicam = _multicam_dois_angulos(suite)
    with pytest.raises(EditorSuiteError) as caught:
        suite.multicam_cut(
            pid,
            MulticamCut(
                expectedRevision=_rev(suite, pid),
                multicamId=multicam["multicamId"],
                cuts=[MulticamAngleCut(angleId="naoexiste", start=0.0, duration=1.0)],
            ),
        )
    assert caught.value.code == "ANGLE_NOT_FOUND"
