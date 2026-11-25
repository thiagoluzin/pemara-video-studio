"""Waveform de assets (FASE 13).

Picos normalizados 0..1 em JSON compacto (`cache/waveforms/<id>.json`).
Decodifica ate 600 s de audio mono 8 kHz via stdout (sem temporario de
audio) e calcula picos com stdlib (`array`) — sem numpy. Idempotente.
"""

from __future__ import annotations

import json
import subprocess
import os
import uuid
import math
from array import array
from pathlib import Path
from .process import run_media_process,check_cancelled

MAX_SECONDS = 600.0
SAMPLE_RATE = 8000


def wave_path_for(cache_root: str | Path, asset_id: str) -> Path:
    return Path(cache_root) / "waveforms" / f"{asset_id}.json"


def compute_peaks(samples: bytes, buckets: int) -> list[float]:
    """Maximo absoluto por balde, normalizado. Entrada s16le mono."""
    pcm = array("h")
    pcm.frombytes(samples)
    if not pcm or buckets <= 0:
        return [0.0] * max(1, buckets)
    step = max(1, len(pcm) // buckets)
    peaks = []
    for index in range(0, len(pcm), step):
        window = pcm[index : index + step]
        peak = 0
        for sample in window:
            value = -sample - 1 if sample < 0 else sample
            if value > peak:
                peak = value
        peaks.append(round(min(1.0, peak / 32767.0), 4))
        if len(peaks) >= buckets:
            break
    while len(peaks) < buckets:
        peaks.append(0.0)
    return peaks


def ensure_waveform(
    ffmpeg: str,
    source: Path,
    target: Path,
    *,
    buckets: int = 200,
    duration: float = 0.0,
    cancel_event=None,progress=None,process_started=None,
) -> Path | None:
    """Gera o JSON ou retorna None (sem faixa de audio)."""
    check_cancelled(cancel_event)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_mtime >= source.stat().st_mtime and len(read_peaks(target,limit=buckets))==buckets:
        return target
    span = max(0.5, min(MAX_SECONDS, float(duration or MAX_SECONDS)))
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-t",
        f"{span:.1f}",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-f",
        "s16le",
        "-",
    ]
    try:
        proc = run_media_process(cmd,timeout=300,cancel_event=cancel_event,progress=progress,
            progress_dir=target.parent,duration=span,process_started=process_started)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    payload = {"buckets": int(buckets), "peaks": compute_peaks(proc.stdout, buckets)}
    temp=target.with_name(f'.{target.stem}.{uuid.uuid4().hex}.json')
    try:
        temp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        check_cancelled(cancel_event)
        os.replace(temp,target)
    except OSError:
        return None
    finally:
        try:temp.unlink(missing_ok=True)
        except OSError:pass
    return target


def read_peaks(path: Path, limit: int = 160) -> list[float]:
    """Leitura rapida p/ UI (QML chama via controller; sem FFmpeg aqui)."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(payload,dict) or limit<=0:return []
    peaks = payload.get("peaks") or []
    if not isinstance(peaks, list) or not peaks:
        return []
    if any(type(p) not in (float,int) or not math.isfinite(p) for p in peaks):return []
    if len(peaks) <= limit:
        return [max(0.0, min(1.0, float(p))) for p in peaks]
    step = len(peaks) / limit
    out = []
    for index in range(limit):
        window = peaks[int(index * step) : int((index + 1) * step)] or [0.0]
        out.append(max(0.0, min(1.0, float(max(window)))))
    return out
