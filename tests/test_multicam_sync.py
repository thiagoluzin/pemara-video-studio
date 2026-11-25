"""Item 20: integracao FFmpeg da sincronia de audio do multicam.

Gera WAVs sinteticos com envelope aperiodico (ruido branco em degraus) e
confere que a correlacao acha o atraso conhecido. Os testes puros de
envelope/correlacao estao em `test_multicam.py`.
"""

from __future__ import annotations

import os
import random
import shutil
import struct
import sys
import wave
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from editor_core.multicam_sync import (  # noqa: E402
    FRAME_SAMPLES,
    audio_sync_points,
)

SAMPLE_RATE = 8000
TEM_FFMPEG = shutil.which("ffmpeg") is not None


def _burst_samples(seed: int, segundos: float) -> list[int]:
    """Ruido branco com envelope em degraus aperiodicos (100 ms)."""
    rng = random.Random(seed)
    total = int(SAMPLE_RATE * segundos)
    frames = max(1, total // FRAME_SAMPLES)
    degraus = max(1, frames // 2)
    envelope = [rng.uniform(0.05, 0.9) for _ in range(degraus)]
    amostras: list[int] = []
    for indice in range(total):
        nivel = envelope[min(degraus - 1, indice // (FRAME_SAMPLES * 2))]
        ruido = rng.uniform(-1.0, 1.0) * nivel
        amostras.append(max(-32767, min(32767, int(ruido * 32767))))
    return amostras


def _write_wav(path: Path, amostras: list[int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as arquivo:
        arquivo.setnchannels(1)
        arquivo.setsampwidth(2)
        arquivo.setframerate(SAMPLE_RATE)
        arquivo.writeframes(b"".join(struct.pack("<h", s) for s in amostras))


@pytest.mark.ffmpeg
@pytest.mark.skipif(not TEM_FFMPEG, reason="FFmpeg ausente")
def test_audio_sync_points_detecta_atraso(tmp_path):
    base = _burst_samples(7, 3.0)
    ref = tmp_path / "ref.wav"
    atrasado = tmp_path / "atrasado.wav"
    _write_wav(ref, base)
    _write_wav(atrasado, [0] * SAMPLE_RATE + base)  # 1 s de silencio antes

    pontos = audio_sync_points("ffmpeg", [ref, atrasado], seconds=4.0)
    assert pontos[0] == 0.0
    assert abs(pontos[1] - 1.0) <= 0.1


@pytest.mark.ffmpeg
@pytest.mark.skipif(not TEM_FFMPEG, reason="FFmpeg ausente")
def test_audio_sync_points_iguais_ficam_em_zero(tmp_path):
    base = _burst_samples(11, 3.0)
    a = tmp_path / "a.wav"
    b = tmp_path / "b.wav"
    _write_wav(a, base)
    _write_wav(b, base)
    pontos = audio_sync_points("ffmpeg", [a, b], seconds=4.0)
    assert pontos == [0.0, 0.0]
