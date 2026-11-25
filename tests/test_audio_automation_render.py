"""Item 344: a automacao de volume EXECUTADA pelo FFmpeg.

A expressao montada por `audio_automation.volume_filter` tem de ser aceita e
mudar o nivel de verdade. Um tom puro com rampa de volume 0.05 -> 1.0 mede a
primeira e a segunda metade com `volumedetect`: a segunda tem de soar mais.
"""

from __future__ import annotations

import re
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

from editor_core.audio_automation import volume_filter  # noqa: E402

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


def _tom(destino: Path, segundos: float = 2.0) -> None:
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"sine=frequency=1000:duration={segundos}",
            "-ac", "1", str(destino),
        ],
        check=True, timeout=60,
    )


def _aplica(filtro: str, origem: Path, destino: Path) -> None:
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(origem), "-af", filtro, "-ac", "1", str(destino),
        ],
        check=True, timeout=60,
    )


def _media_db(origem: Path, inicio: float, duracao: float = 0.7) -> float:
    saida = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-ss", f"{inicio}", "-t", f"{duracao}",
            "-i", str(origem), "-af", "volumedetect", "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=60,
    )
    achado = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", saida.stderr)
    assert achado, saida.stderr[-400:]
    return float(achado.group(1))


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_rampa_de_volume_sobe_o_nivel(tmp_path):
    filtro = volume_filter([{"t": 0.0, "v": 0.05}, {"t": 2.0, "v": 1.0}], duration=2.0)
    assert filtro
    origem = tmp_path / "tom.wav"
    saida = tmp_path / "auto.wav"
    _tom(origem)
    _aplica(filtro, origem, saida)
    inicio = _media_db(saida, 0.0)
    fim = _media_db(saida, 1.3)
    assert fim > inicio + 6.0, (inicio, fim)
