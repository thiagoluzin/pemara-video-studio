"""Itens 347/350: deteccao de quadros perdidos e de flash, com FFmpeg real.

Gera um video preto com um flash branco de 1 quadro e confere que:
- `detect_asset_flash_frames` acha o flash perto de 1 s;
- `detect_asset_dropped_frames` nao acusa falso positivo num video continuo.
Os parsers puros estao em `test_scene_detect.py`.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


def _flash_video(ffmpeg: str, destino: Path) -> None:
    subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=160x120:d=2:r=25",
            "-f", "lavfi", "-i", "color=c=white:s=160x120:d=2:r=25",
            "-filter_complex", "[0][1]overlay=enable='between(t,1.0,1.04)'",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", "2", str(destino),
        ],
        check=True, timeout=120,
    )


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_flash_e_dropped_com_video_real(tmp_path):
    suite = create_suite(tmp_path / "editor_suite")
    try:
        projeto = suite.create_project(ProjectCreate(name="QC"))
        pid = projeto["projectId"]
        arquivo = tmp_path / "flash.mp4"
        _flash_video(FFMPEG, arquivo)
        upload = SimpleNamespace(
            filename="flash.mp4",
            content_type="video/mp4",
            file=io.BytesIO(arquivo.read_bytes()),
        )
        asset = suite.add_upload(pid, upload)
        asset_id = asset["assetId"]

        flash = suite.detect_asset_flash_frames(pid, asset_id)
        assert flash["count"] >= 1
        assert any(abs(item["start"] - 1.0) < 0.25 for item in flash["flashFrames"])

        gaps = suite.detect_asset_dropped_frames(pid, asset_id)
        assert gaps["fps"] > 0.0
        assert gaps["count"] == 0
    finally:
        shutdown_suite(suite)


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_export_self_test(tmp_path):
    """Item 418: renderiza um clipe de teste e valida com FFprobe."""
    suite = create_suite(tmp_path / "editor_suite")
    try:
        info = suite.export_self_test()
        assert info["ok"] is True, info
        assert [passo["step"] for passo in info["steps"]] == ["encode", "probe"]
    finally:
        shutdown_suite(suite)
