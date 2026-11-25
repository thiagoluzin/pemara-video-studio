"""FASE 9 (lento): SAVE/OPEN em 10 passos literais.

1 criar / 2 importar 3 videos / 3 montar timeline / 4 cortar / 5 mover /
6 volume / 7 salvar / 8 fechar app / 9 abrir app / 10 abrir projeto com a
timeline IDENTICA (comparacao campo a campo dos clipes).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ClipCreate, ProjectCreate  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _video(path: Path, seconds: int = 2) -> None:
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=320x240:rate=10",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-shortest", str(path)],
        check=True,
    )


def _clip_key(clip: dict) -> dict:
    return {
        "track": clip.get("track"),
        "order": clip.get("order"),
        "timelineStart": clip.get("timelineStart"),
        "duration": clip.get("duration"),
        "sourceStart": clip.get("sourceStart"),
        "volume": clip.get("volume"),
        "assetId": clip.get("assetId"),
    }


def test_save_open_10_passos(tmp_path):
    root = tmp_path / "data"
    media = tmp_path / "origens"
    media.mkdir()
    for name in ("a.mp4", "b.mp4", "c.mp4"):
        _video(media / name)

    # 1-7: app instancia 1.
    suite = create_suite(root / "editor_suite")
    try:
        project = suite.create_project(ProjectCreate(name="SaveOpen"))  # 1
        pid = project["projectId"]
        assets = [suite.add_local_file(pid, media / n) for n in ("a.mp4", "b.mp4", "c.mp4")]  # 2
        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        for asset in assets:  # 3
            assert timeline.addClipFromAsset("video", asset["assetId"], 0.0) is True
        clips = suite.get_project(pid)["clips"]
        first_id = clips[0]["clipId"]
        assert timeline.splitClip(first_id, 1.0) is True  # 4 cortar
        rest = [c for c in suite.get_project(pid)["clips"] if c["clipId"] != first_id]
        assert timeline.moveClip(rest[0]["clipId"], 999.0) is True  # 5 mover
        target = suite.get_project(pid)["clips"][0]["clipId"]
        assert timeline.setClipVolume(target, 0.5) is True  # 6 volume
        before = [_clip_key(c) for c in suite.get_project(pid)["clips"]]  # 7 salvar (cada op salva)
        assert (suite.projects_root / pid / "project.json").is_file()
    finally:
        shutdown_suite(suite)  # 8 fechar app

    suite2 = create_suite(root / "editor_suite")  # 9 abrir app
    try:
        reopened = suite2.get_project(pid)  # 10 abrir projeto
        after = [_clip_key(c) for c in reopened["clips"]]
        assert after == before  # timeline IDENTICA
        assert len(after) == 4  # 3 videos, 1 dividido
    finally:
        shutdown_suite(suite2)
