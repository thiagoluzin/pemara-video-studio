"""Contrato completo da prévia, chamado explicitamente num processo nativo."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import pytest
from PySide6.QtCore import qVersion
from PySide6.QtGui import QGuiApplication
from tests import test_preview_desktop as preview_contract


@pytest.fixture()
def composed(tmp_path):
    yield from preview_contract.composed.__wrapped__(tmp_path)


@pytest.mark.ffmpeg
def test_native_composition_pixels_audio_and_paused_seek(composed):
    if sys.platform == "win32":
        assert QGuiApplication.platformName() == "windows"
    preview_contract._exercise_composed_matches_export_image_audio_and_paused_seek(composed)
    _, suite, pid, player, frames, errors, _, folder = composed
    target = Path(os.environ["PVS_NATIVE_PREVIEW_ARTIFACT"])
    target.mkdir(parents=True, exist_ok=False)
    saved = {}
    for name, source in (("preview", Path(player._composed_path)),
                         ("export", next((folder / "out").glob("*.mp4")))):
        path = target / (name + ".mp4")
        shutil.copy2(source, path)
        saved[name] = {"file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    assert frames[-1].save(str(target / "last-frame.png"))
    (target / "result.json").write_text(json.dumps({"platform": QGuiApplication.platformName(),
        "qt_version": qVersion(), "project_revision": suite.get_project(pid)["revision"],
        "preview_metadata": player._composed_meta, "errors": errors, "files": saved}, indent=2), encoding="utf-8")
