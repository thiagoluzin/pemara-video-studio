"""Itens 135-141: bins, smart bins, rotulos/notas, metadata e midia offline
(nucleo, sem FFmpeg). O relink (que usa ffprobe) e testado em
`test_export_desktop.py`.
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
pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    AssetMetadataPatch,
    BinCreate,
    BinPatch,
    CacheClear,
    ClipCreate,
    MediaRemoveUnused,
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
    return suite.create_project(ProjectCreate(name="ORG"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _inject(suite, pid, asset_id, **campos):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    base = {
        "assetId": asset_id,
        "kind": "video",
        "duration": 5.0,
        "width": 1920,
        "height": 1080,
        "name": f"{asset_id}.mp4",
        "relativePath": f"media/{asset_id}.mp4",
    }
    base.update(campos)
    project.setdefault("assets", []).append(base)
    path.write_text(json.dumps(project), encoding="utf-8")


def _asset(suite, pid, asset_id):
    return next(
        a for a in suite.get_project(pid)["assets"] if a["assetId"] == asset_id
    )


def test_bins_ciclo_completo(suite):
    pid = _pid(suite)
    criado = suite.create_bin(pid, BinCreate(expectedRevision=_rev(suite, pid), name="B-roll"))
    bin_id = criado["bin"]["binId"]
    _inject(suite, pid, "assetfake01")
    suite.set_asset_metadata(
        pid,
        "assetfake01",
        AssetMetadataPatch(expectedRevision=_rev(suite, pid), binId=bin_id),
    )
    lista = suite.list_bins(pid)
    assert lista["bins"][0]["assetCount"] == 1
    suite.rename_bin(
        pid, bin_id, BinPatch(expectedRevision=_rev(suite, pid), name="Cortes")
    )
    assert suite.list_bins(pid)["bins"][0]["name"] == "Cortes"
    suite.delete_bin(pid, bin_id, _rev(suite, pid))
    assert suite.list_bins(pid)["bins"] == []
    # O asset volta para a raiz (nao some).
    assert _asset(suite, pid, "assetfake01")["binId"] == ""


def test_metadata_rating_label_favorite(suite):
    pid = _pid(suite)
    _inject(suite, pid, "assetfake01")
    suite.set_asset_metadata(
        pid,
        "assetfake01",
        AssetMetadataPatch(
            expectedRevision=_rev(suite, pid),
            rating=4,
            favorite=True,
            label="vermelho",
            tags=["drone", "praia"],
        ),
    )
    meta = _asset(suite, pid, "assetfake01")
    assert meta["rating"] == 4 and meta["favorite"] is True
    assert meta["label"] == "vermelho"
    assert meta["tags"] == ["drone", "praia"]


def test_metadata_label_invalida_vira_none(suite):
    pid = _pid(suite)
    _inject(suite, pid, "assetfake01")
    suite.set_asset_metadata(
        pid,
        "assetfake01",
        AssetMetadataPatch(expectedRevision=_rev(suite, pid), label="neon"),
    )
    assert _asset(suite, pid, "assetfake01")["label"] == "none"


def test_metadata_bin_inexistente_recusa(suite):
    pid = _pid(suite)
    _inject(suite, pid, "assetfake01")
    with pytest.raises(EditorSuiteError) as caught:
        suite.set_asset_metadata(
            pid,
            "assetfake01",
            AssetMetadataPatch(expectedRevision=_rev(suite, pid), binId="naoexiste"),
        )
    assert caught.value.code == "BIN_NOT_FOUND"


def test_smart_bins_calculam(suite):
    pid = _pid(suite)
    _inject(suite, pid, "assetfake01", width=3840, height=2160, duration=700.0)
    _inject(suite, pid, "assetfake02", kind="audio", width=0, height=0, duration=10.0)
    _inject(suite, pid, "assetfake03", favorite=True)
    itens = {item["id"]: item for item in suite.list_smart_bins(pid)["items"]}
    assert itens["all_4k"]["count"] == 1
    assert itens["audio"]["count"] == 1
    assert "assetfake01" in itens["long"]["assetIds"]
    assert "assetfake03" in itens["favorite"]["assetIds"]
    # Sem clipes, todos estao "nao usados".
    assert itens["unused"]["count"] == 3


def test_search_media_por_metadata(suite):
    """Item 133: busca por nome/rotulo/tags/descricao."""
    pid = _pid(suite)
    _inject(suite, pid, "assetfake01", name="drone_praia.mp4")
    _inject(suite, pid, "assetfake02", name="entrevista.mp4")
    suite.set_asset_metadata(
        pid,
        "assetfake02",
        AssetMetadataPatch(
            expectedRevision=_rev(suite, pid), tags=["drone"], label="verde"
        ),
    )
    assert suite.search_media(pid, "praia")["assetIds"] == ["assetfake01"]
    assert suite.search_media(pid, "entrevista")["assetIds"] == ["assetfake02"]
    # "drone" bate no nome do 1 e nas tags do 2.
    assert suite.search_media(pid, "drone")["count"] == 2
    assert suite.search_media(pid, "")["count"] == 2


def test_offline_media_detecta_ausente(suite):
    pid = _pid(suite)
    _inject(suite, pid, "assetfake01")  # relativePath inexistente
    # Um asset com arquivo real na pasta media nao e offline.
    _inject(suite, pid, "assetfake02", relativePath="media/existe.mp4")
    (suite.projects_root / pid / "media" / "existe.mp4").write_bytes(b"x")
    info = suite.offline_media(pid)
    ids = {item["assetId"] for item in info["items"]}
    assert ids == {"assetfake01"}
    assert info["count"] == 1


def test_remove_unused_media_dry_run_e_remocao(suite):
    pid = _pid(suite)
    _inject(suite, pid, "assetusado01")
    _inject(suite, pid, "assetsobra01")
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId="assetusado01",
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    seco = suite.remove_unused_media(
        pid, MediaRemoveUnused(expectedRevision=_rev(suite, pid), dryRun=True)
    )
    assert seco["dryRun"] is True and seco["removed"] == ["assetsobra01"]
    cheio = suite.remove_unused_media(
        pid, MediaRemoveUnused(expectedRevision=_rev(suite, pid), dryRun=False)
    )
    assert cheio["count"] == 1
    ids = {a["assetId"] for a in suite.get_project(pid)["assets"]}
    assert ids == {"assetusado01"}


def test_reveal_in_project_acha_midia_e_bin(suite):
    pid = _pid(suite)
    bin_id = suite.create_bin(
        pid, BinCreate(expectedRevision=_rev(suite, pid), name="B-roll")
    )["bin"]["binId"]
    _inject(suite, pid, "assetreveal1")
    suite.set_asset_metadata(
        pid,
        "assetreveal1",
        AssetMetadataPatch(expectedRevision=_rev(suite, pid), binId=bin_id),
    )
    info = suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId="assetreveal1",
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    clip_id = next(
        c["clipId"] for c in info["clips"] if c.get("assetId") == "assetreveal1"
    )
    # Sem o arquivo no disco, a midia esta offline.
    achado = suite.reveal_in_project(pid, clip_id)
    assert achado["assetId"] == "assetreveal1"
    assert achado["binId"] == bin_id
    assert achado["binName"] == "B-roll"
    assert achado["offline"] is True

    # Com o arquivo, deixa de estar offline.
    destino = suite.projects_root / pid / "media" / "assetreveal1.mp4"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(b"x")
    assert suite.reveal_in_project(pid, clip_id)["offline"] is False


def test_reveal_in_project_recusa_clipe_desconhecido(suite):
    pid = _pid(suite)
    with pytest.raises(EditorSuiteError) as caught:
        suite.reveal_in_project(pid, "clipnaoexiste")
    assert caught.value.code == "CLIP_NOT_FOUND"


def test_cache_info_e_clear_por_escopo(suite):
    pid = _pid(suite)
    raiz = suite.root.parent / "cache"
    (raiz / "thumbnails").mkdir(parents=True, exist_ok=True)
    (raiz / "thumbnails" / "a.jpg").write_bytes(b"x")
    (raiz / "waveforms").mkdir(parents=True, exist_ok=True)
    (raiz / "waveforms" / "a.json").write_bytes(b"y")

    cache = suite.cache_info(pid)["cache"]
    assert cache["thumbnails"]["count"] == 1
    assert cache["waveforms"]["count"] == 1

    resultado = suite.clear_cache(
        pid, CacheClear(expectedRevision=_rev(suite, pid), scope="thumbnails")
    )
    assert resultado["removed"] == 1
    depois = suite.cache_info(pid)["cache"]
    assert depois["thumbnails"]["count"] == 0
    assert depois["waveforms"]["count"] == 1
