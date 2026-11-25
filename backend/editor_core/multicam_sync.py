"""Sincronia de audio para multicam (item 20).

Decodifica 2+ fontes em PCM mono 8 kHz via FFmpeg, calcula o envelope de
energia em janelas de 50 ms e acha o atraso de cada angulo por cross-correlacao
(normalizada). Sem numpy: `array` + correlacao em Python.

Convencao (igual ao resto do multicam): devolve o *instante da fonte* que deve
coincidir entre os angulos (`p_i`, em segundos). O offset final e
`max(p) - p_i`, como em in/out point, timecode e marker.
"""

from __future__ import annotations

import subprocess
import time
from array import array
from pathlib import Path
from typing import List, Sequence

from .common import EditorSuiteError

SAMPLE_RATE = 8000
FRAME_SAMPLES = 400  # 50 ms
FRAMES_PER_SECOND = SAMPLE_RATE / FRAME_SAMPLES
MAX_SECONDS = 120.0
MAX_OFFSET = 20.0


def energy_envelope(samples: bytes) -> List[float]:
    """RMS por janela de 50 ms (s16le mono)."""
    pcm = array("h")
    if len(samples) % 2:
        samples = samples[:-1]
    pcm.frombytes(samples)
    total = len(pcm)
    envelope: List[float] = []
    passo = FRAME_SAMPLES
    for inicio in range(0, total - passo + 1, passo):
        janela = pcm[inicio : inicio + passo]
        soma = 0.0
        for amostra in janela:
            soma += float(amostra) * float(amostra)
        envelope.append((soma / passo) ** 0.5)
    return envelope


def _normalize(envelope: Sequence[float]) -> List[float]:
    if not envelope:
        return []
    media = sum(envelope) / len(envelope)
    centrado = [valor - media for valor in envelope]
    norma = sum(valor * valor for valor in centrado) ** 0.5
    if norma <= 1e-9:
        return [0.0] * len(centrado)
    return [valor / norma for valor in centrado]


def best_lag(ref: Sequence[float], sig: Sequence[float], max_lag: int) -> int:
    """Lag em frames que melhor alinha `sig` a `ref`. Lag > 0 = sig atrasada."""
    if not ref or not sig:
        return 0
    n = len(ref)
    melhor_k = 0
    melhor = float("-inf")
    for k in range(-max_lag, max_lag + 1):
        soma = 0.0
        pares = 0
        for t in range(n):
            u = t + k
            if 0 <= u < len(sig):
                soma += ref[t] * sig[u]
                pares += 1
        if pares < max(1, n // 4):
            continue
        valor = soma / pares
        if valor > melhor:
            melhor = valor
            melhor_k = k
    return melhor_k


def _decode(ffmpeg: str, path: Path, seconds: float, cancelled=None) -> bytes:
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(path),
        "-t",
        f"{seconds:.1f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-f",
        "s16le",
        "-",
    ]
    try:
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline=time.monotonic()+300
        try:
            while True:
                if cancelled is not None and cancelled.is_set():raise EditorSuiteError('CANCELLED','Sincronização cancelada.')
                if time.monotonic()>deadline:raise EditorSuiteError('AUDIO_SYNC_TIMEOUT','A decodificação para sincronizar demorou demais.')
                try:stdout,stderr=proc.communicate(timeout=.1);break
                except subprocess.TimeoutExpired:continue
        finally:
            if proc.poll() is None:proc.kill();proc.communicate(timeout=5)
    except (OSError,subprocess.SubprocessError) as exc:
        raise EditorSuiteError('FFMPEG_UNAVAILABLE','FFmpeg não está disponível.',503) from exc
    if proc.returncode or not stdout:raise EditorSuiteError('AUDIO_SYNC_FAILED','Não foi possível decodificar o áudio para sincronizar.',422)
    return stdout


def audio_sync_points(
    ffmpeg: str,
    paths: Sequence[Path],
    *,
    seconds: float = MAX_SECONDS,
    max_offset: float = MAX_OFFSET,
    cancelled=None,
) -> List[float]:
    """Instante de sincronia de cada fonte em relacao a primeira (segundos)."""
    if len(paths) < 2:
        return [0.0 for _ in paths]
    janela = max(1.0, min(MAX_SECONDS, float(seconds)))
    envelopes=[]
    for path in paths:
        if cancelled is not None and cancelled.is_set():raise EditorSuiteError('CANCELLED','Sincronização cancelada.')
        raw=energy_envelope(_decode(ffmpeg,Path(path),janela,cancelled))
        if len(raw)<4 or max(raw)-min(raw)<=max(1e-8,sum(raw)/len(raw)*.001):
            raise EditorSuiteError('AUDIO_SYNC_AMBIGUOUS','Áudio sem variação suficiente. Use marcador ou ajuste manual dos offsets.')
        envelopes.append(_normalize(raw))
    ref = envelopes[0]
    max_lag = max(1, int(max_offset * FRAMES_PER_SECOND))
    pontos = [0.0]
    for envelope in envelopes[1:]:
        if cancelled is not None and cancelled.is_set():raise EditorSuiteError('CANCELLED','Sincronização cancelada.')
        lag = best_lag(ref, envelope, max_lag)
        pairs=[(x,envelope[t+lag]) for t,x in enumerate(ref) if 0<=t+lag<len(envelope)]
        energy=(sum(a*a for a,b in pairs)*sum(b*b for a,b in pairs))**.5
        score=sum(a*b for a,b in pairs)/energy if energy else 0
        if score<.6:raise EditorSuiteError('AUDIO_SYNC_AMBIGUOUS','Os áudios não apresentam correspondência suficiente. Use marcador ou offsets manuais.')
        pontos.append(round(lag / FRAMES_PER_SECOND, 6))
    return pontos
