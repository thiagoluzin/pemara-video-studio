"""Item 55: Color Match entre clipes (mede a cor media e aplica ganhos).

Dois clipes de cor solida (vermelho e azul): casar o azul com o vermelho tem
de dar ganho de R > 1 e de B < 1. O efeito `color_match` entra na pilha do
clipe de destino e o render o executa.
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
from editor_suite import ClipColorMatch, ClipCreate, ProjectCreate  # noqa: E402

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


def _cor(destino: Path, cor: str) -> None:
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=c={cor}:s=160x120:d=2:r=25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", "2", str(destino),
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


def _sobe(suite, pid, nome, cor, tmp_path):
    arquivo = tmp_path / nome
    _cor(arquivo, cor)
    upload = SimpleNamespace(
        filename=nome, content_type="video/mp4", file=io.BytesIO(arquivo.read_bytes())
    )
    return suite.add_upload(pid, upload)["assetId"]


def _clipe(suite, pid, asset_id, inicio):
    info = suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset_id,
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=inicio,
        ),
    )
    return next(
        c["clipId"] for c in info["clips"] if c.get("assetId") == asset_id
    )


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_color_match_puxa_o_azul_para_o_vermelho(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name="MATCH", width=320, height=240))[
        "projectId"
    ]
    vermelho = _sobe(suite, pid, "vermelho.mp4", "red", tmp_path)
    azul = _sobe(suite, pid, "azul.mp4", "blue", tmp_path)
    clip_ref = _clipe(suite, pid, vermelho, 0.0)
    clip_alvo = _clipe(suite, pid, azul, 3.0)

    info = suite.color_match_clip(
        pid,
        clip_alvo,
        ClipColorMatch(expectedRevision=_rev(suite, pid), referenceClipId=clip_ref),
    )
    gains = info["gains"]
    assert gains["r"] > 1.0, gains
    assert gains["b"] < 1.0, gains

    alvo = next(
        c for c in suite.get_project(pid)["clips"] if c["clipId"] == clip_alvo
    )
    efeito = next(e for e in alvo["effects"] if e["type"] == "color_match")
    assert efeito["params"]["red"] > 1.0
    assert efeito["params"]["blue"] < 1.0


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_color_match_forca_zero_e_neutro(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name="MATCH0", width=320, height=240))[
        "projectId"
    ]
    vermelho = _sobe(suite, pid, "v.mp4", "red", tmp_path)
    azul = _sobe(suite, pid, "a.mp4", "blue", tmp_path)
    clip_ref = _clipe(suite, pid, vermelho, 0.0)
    clip_alvo = _clipe(suite, pid, azul, 3.0)
    info = suite.color_match_clip(
        pid,
        clip_alvo,
        ClipColorMatch(
            expectedRevision=_rev(suite, pid), referenceClipId=clip_ref, strength=0.0
        ),
    )
    assert all(abs(v - 1.0) < 1e-6 for v in info["gains"].values())
