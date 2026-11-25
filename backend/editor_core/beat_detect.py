"""Deteccao de batidas (item 67) -- envelope de energia + picos.

Reusa a decodificacao e o envelope de energia do multicam (PCM mono 8 kHz em
janelas de 50 ms). As batidas sao os PICOS locais acima de `media +
sensibilidade * desvio`, com uma separacao minima para nao contar o mesmo
transiente varias vezes.

`peak_frames` e puro e testavel sem FFmpeg; `detect_beats` so acrescenta a
decodificacao.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence

from .multicam_sync import FRAME_SAMPLES, SAMPLE_RATE, _decode, energy_envelope

__all__ = ["FRAME_SECONDS", "detect_beats", "peak_frames"]

FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE  # 0,05 s


def peak_frames(
    envelope: Sequence[float],
    *,
    sensitivity: float = 1.5,
    min_gap_frames: int = 5,
) -> List[int]:
    """Indices dos picos locais acima do limiar (separacao minima)."""
    valores = [float(v) for v in envelope]
    n = len(valores)
    if n == 0:
        return []
    media = sum(valores) / n
    variancia = sum((v - media) ** 2 for v in valores) / n
    desvio = variancia ** 0.5
    # Sinal constante (silencio/DC) nao tem batida: sem desvio nao ha limiar
    # acima da media e todo indice viraria "pico".
    if desvio <= 1e-9:
        return []
    limiar = media + max(0.0, float(sensitivity)) * desvio
    picos: List[int] = []
    for i, valor in enumerate(valores):
        if valor < limiar:
            continue
        esquerda = valores[i - 1] if i > 0 else -1.0
        direita = valores[i + 1] if i + 1 < n else -1.0
        if valor < esquerda or valor < direita:
            continue
        if picos and i - picos[-1] < max(1, int(min_gap_frames)):
            # Perto do anterior: fica o mais forte dos dois.
            if valor > valores[picos[-1]]:
                picos[-1] = i
            continue
        picos.append(i)
    return picos


def detect_beats(
    ffmpeg: str,
    path: Path,
    *,
    seconds: float = 60.0,
    sensitivity: float = 1.5,
    min_gap_seconds: float = 0.25,
) -> Dict[str, Any]:
    """Batidas (em segundos da fonte) detectadas no audio do arquivo."""
    amostras = _decode(ffmpeg, path, seconds)
    envelope = energy_envelope(amostras)
    gap = max(1, round(max(0.0, min_gap_seconds) / FRAME_SECONDS))
    picos = peak_frames(envelope, sensitivity=sensitivity, min_gap_frames=gap)
    batidas = [round(indice * FRAME_SECONDS, 3) for indice in picos]
    return {
        "beats": batidas,
        "count": len(batidas),
        "frameSeconds": FRAME_SECONDS,
        "sensitivity": float(sensitivity),
    }
