"""Item 341: Merge External Audio (offset por waveform, sem FFmpeg no teste).

A sincronia real e a mesma do multicam (`multicam_sync`); aqui se prova a
COLOCACAO (timelineStart) com o offset injetado.
"""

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
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    MergeExternalAudio,
    ProjectCreate,
)


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _asset(suite, pid, asset_id, kind, **campos):
    destino = suite.projects_root / pid / "media" / f"{asset_id}.bin"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(b"x")
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    asset = {
        "assetId": asset_id,
        "kind": kind,
        "duration": 10.0,
        "name": f"{asset_id}.bin",
        "relativePath": f"media/{asset_id}.bin",
    }
    asset.update(campos)
    project.setdefault("assets", []).append(asset)
    path.write_text(json.dumps(project), encoding="utf-8")


def _clip_video(suite, pid, asset_id):
    info = suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset_id,
            sourceStart=0.0,
            sourceEnd=5.0,
            timelineStart=1.0,
        ),
    )
    return next(
        c["clipId"] for c in info["clips"] if c["track"] == "video"
    )


def test_merge_external_audio_desloca_pelo_offset(suite, monkeypatch):
    import editor_core.multicam_sync as sync

    monkeypatch.setattr(sync, "audio_sync_points", lambda *a, **k: [0.0, 0.5])
    pid = suite.create_project(ProjectCreate(name="MERGE"))["projectId"]
    _asset(suite, pid, "vidcamera01", "video", hasAudio=True)
    _asset(suite, pid, "audext001", "audio", hasAudio=True)
    clip_id = _clip_video(suite, pid, "vidcamera01")

    info = suite.merge_external_audio(
        pid,
        MergeExternalAudio(
            expectedRevision=_rev(suite, pid), clipId=clip_id, assetId="audext001"
        ),
    )
    assert info["offset"] == 0.5
    novo = next(c for c in info["project"]["clips"] if c["clipId"] == info["clipId"])
    # Video em 1.0 s; o audio externo atrasado 0.5 s comeca em 0.5 s.
    assert abs(novo["timelineStart"] - 0.5) < 1e-6
    assert novo["track"] == "voice"


def test_merge_external_recusa_video_sem_audio(suite):
    pid = suite.create_project(ProjectCreate(name="MERGE2"))["projectId"]
    _asset(suite, pid, "vidsemaudio1", "video", hasAudio=False)
    _asset(suite, pid, "audext001", "audio", hasAudio=True)
    clip_id = _clip_video(suite, pid, "vidsemaudio1")
    with pytest.raises(EditorSuiteError) as caught:
        suite.merge_external_audio(
            pid,
            MergeExternalAudio(
                expectedRevision=_rev(suite, pid), clipId=clip_id, assetId="audext001"
            ),
        )
    assert caught.value.code == "VIDEO_HAS_NO_AUDIO"
