"""Thumbnails de assets (FASE 13).

Video: 1 frame; imagem: copia reduzida; audio: sem thumb ("").
Sempre via temporario + `os.replace` (nunca meia imagem no cache).
"""

from __future__ import annotations

import os
import subprocess
import uuid
import math
from pathlib import Path
from .process import run_media_process,check_cancelled


def thumb_path_for(cache_root: str | Path, asset_id: str) -> Path:
    return Path(cache_root) / "thumbnails" / f"{asset_id}.jpg"


def ensure_thumbnail(
    ffmpeg: str, source: Path, target: Path, *, width: int = 320, still_image: bool = False,
    cancel_event=None,progress=None,process_started=None,seconds: float = 0.5,
    height: int | None = None,timeout: float = 120,
) -> Path | None:
    """Gera o jpg ou retorna None (audio). Idempotente por mtime."""
    check_cancelled(cancel_event)
    if not math.isfinite(seconds) or seconds<0 or not 1<=width<=4096 or (height is not None and not 1<=height<=4096):
        raise ValueError('Instante ou dimensões da miniatura inválidos.')
    scale=f'scale={width}:-1' if height is None else f'scale={width}:{height}:force_original_aspect_ratio=decrease'
    target.parent.mkdir(parents=True, exist_ok=True)
    if seconds==0.5 and height is None and target.is_file() and target.stat().st_mtime >= source.stat().st_mtime:
        return target
    temp = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.jpg")
    if still_image:
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-vf",
            scale,
            str(temp),
        ]
    else:
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f'{seconds:.17g}',
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-vf",
            scale,
            str(temp),
        ]
    try:
        proc = run_media_process(cmd,timeout=timeout,cancel_event=cancel_event,progress=progress,
            progress_dir=target.parent,duration=1,process_started=process_started)
        if proc.returncode != 0 or not temp.is_file():return None
        check_cancelled(cancel_event)
        os.replace(temp,target)
        return target
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
