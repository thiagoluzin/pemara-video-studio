"""Item 67: deteccao de batidas com audio real (cliques) e marcacao na timeline."""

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
from editor_suite import BeatMarkers, ClipCreate, ProjectCreate  # noqa: E402

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


def _cliques(destino: Path, cliques: float = 0.5, segundos: float = 2.0) -> None:
    # Um clique curto a cada `cliques` segundos (tom de 1 kHz).
    # A virgula dentro de `mod(...)` e separador de opcoes no parser de
    # filtros: precisa vir escapada.
    expr = f"0.9*sin(2*PI*1000*t)*lt(mod(t\\,{cliques})\\,0.03)"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"aevalsrc={expr}:d={segundos}:s=8000",
            "-ac", "1", str(destino),
        ],
        check=True, timeout=60,
    )


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_detecta_cliques_e_marca_a_timeline(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name="BEAT"))["projectId"]
    arquivo = tmp_path / "clicks.wav"
    _cliques(arquivo)
    upload = SimpleNamespace(
        filename="clicks.wav",
        content_type="audio/wav",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)

    beats = suite.detect_asset_beats(pid, asset["assetId"])
    assert beats["count"] >= 3
    for esperado in (0.0, 0.5, 1.0, 1.5):
        assert any(abs(b - esperado) < 0.12 for b in beats["beats"]), beats

    info = suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="voice",
            assetId=asset["assetId"],
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=1.0,
        ),
    )
    clip_id = next(c["clipId"] for c in info["clips"] if c["track"] == "voice")
    marcado = suite.add_beat_markers(
        pid, BeatMarkers(expectedRevision=_rev(suite, pid), clipId=clip_id)
    )
    assert marcado["count"] >= 3
    tempos = [m["time"] for m in marcado["markers"]]
    # Clipe comeca em 1,0 s: as batidas ficam em 1,0 / 1,5 / 2,0 ...
    for esperado in (1.0, 1.5, 2.0):
        assert any(abs(t - esperado) < 0.12 for t in tempos), tempos
