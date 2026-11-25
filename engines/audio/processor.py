"""Execucao e analise do motor de audio (FASE 18)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from pathlib import Path

from .filters import build_af, validate_ops

_SILENCE_RE = re.compile(
    r"silence_(start|end):\s*(-?[\d.]+)(?:\s*\|\s*silence_duration:\s*([\d.]+))?"
)


def process_asset(
    ffmpeg: str,
    source: Path,
    target: Path,
    ops: list[dict],
    *,
    duck_key: Path | None = None,
    audio_stream: int = 0,
) -> Path:
    """Aplica `ops` gerando NOVO arquivo (original intacto, secao 30)."""
    clean = validate_ops(ops)
    # Equalization can raise peaks above 0 dBFS. Preserve headroom until the
    # renderer mixes/limits; integer PCM would clip before the clip gain applies.
    codec = 'pcm_f32le' if any(op['op'] == 'equalize' for op in clean) else 'pcm_s16le'
    precision_prefix = 'aformat=sample_fmts=fltp,' if codec == 'pcm_f32le' else ''
    if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
        raise ValueError('Ordinal de áudio inválido.')
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.wav")
    needs_duck = any(op["op"] == "duck" for op in clean)
    if needs_duck and duck_key is None:
        raise ValueError("duck exige a faixa de voz (duck_key).")
    if needs_duck:
        assert duck_key is not None
        bed_ops = [op for op in clean if op["op"] != "duck"]
        bed_af = precision_prefix + (build_af(bed_ops) if bed_ops else "anull")
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-i",
            str(duck_key),
            "-filter_complex",
            f"[0:a:{audio_stream}]{bed_af}[bed];[bed][1:a:0]sidechaincompress=threshold=-25dB:ratio=6:attack=20:release=400[a]",
            "-map",
            "[a]",
            "-c:a",
            codec,
            str(temp),
        ]
    else:
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map",
            f"0:a:{audio_stream}",
            "-af",
            precision_prefix + build_af(clean),
            "-c:a",
            codec,
            str(temp),
        ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"FFmpeg indisponivel: {exc}") from exc
    if proc.returncode != 0 or not temp.is_file():
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError(f"Audio falhou: {proc.stderr[-500:]}")
    os.replace(temp, target)
    return target


def detect_silence(
    ffmpeg: str, source: Path, *, noise_db: float = -35.0, min_seconds: float = 0.5,
    audio_stream: int = 0,
) -> list[dict]:
    """Trechos de silencio [{start, end}] via silencedetect."""
    if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
        raise ValueError('Ordinal de áudio inválido.')
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(source),
        "-map", f"0:a:{audio_stream}", "-vn", "-sn", "-dn",
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_seconds}",
        "-f",
        "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"FFmpeg indisponivel: {exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"Análise de silêncio falhou: {(proc.stderr or '')[-500:]}")
    ranges: list[dict] = []
    pending: float | None = None
    for match in _SILENCE_RE.finditer(proc.stderr or ""):
        kind, value, duration = match.group(1), float(match.group(2)), match.group(3)
        if kind == "start":
            pending = value
        elif pending is not None:
            end = float(duration) + pending if duration else value
            if end - pending >= min_seconds:
                ranges.append({"start": round(pending, 3), "end": round(end, 3)})
            pending = None
    return ranges


def measure_loudness(ffmpeg: str, source: Path, *, audio_stream: int = 0) -> dict:
    """Loudness integrada via loudnorm (JSON, single-pass)."""
    if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
        raise ValueError('Ordinal de áudio inválido.')
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(source),
        "-map", f"0:a:{audio_stream}", "-vn", "-sn", "-dn",
        "-af",
        "loudnorm=print_format=json",
        "-f",
        "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"FFmpeg indisponivel: {exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"Análise de loudness falhou: {(proc.stderr or '')[-500:]}")
    text = proc.stderr or ""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise RuntimeError('FFmpeg não retornou a medição de loudness.')
    try:
        data = json.loads(text[start : end + 1])
    except ValueError as exc:
        raise RuntimeError('FFmpeg retornou uma medição de loudness inválida.') from exc
    if not isinstance(data, dict) or any(k not in data for k in ('input_i', 'input_tp', 'input_lra', 'input_thresh')):
        raise RuntimeError('FFmpeg retornou uma medição de loudness incompleta.')
    return {k: data.get(k) for k in ("input_i", "input_tp", "input_lra", "input_thresh")}
