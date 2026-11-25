"""Overlay rastreado (FASE 22): callout que segue a trajetoria.

O retangulo e queimado por trechos (`enable='between(t,a,b)'`), um por
amostra valida do tracking — deterministico e sem re-encode por frame
via API. Texto via drawtext com a mesma fonte dos HyperFrames.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

FONT = "C\\\\:/Windows/Fonts/arial.ttf"


def _esc(text: str) -> str:
    """Mesma regra dos HyperFrames: o DOIS-PONTOS tem de ser escapado mesmo
    dentro de `text='...'`, senao o parser de opcoes do FFmpeg corta o
    filtro no primeiro ':' cru (ver `engines/hyperframes/templates.py`)."""
    out = str(text or "").replace("\\", "\\\\").replace("'", "\\'")
    return out.replace(":", "\\:")[:80]


def render_tracked_callout(
    ffmpeg: str,
    source: Path,
    track: list[dict],
    text: str,
    target: Path,
    *,
    box_color: str = "0xF5B301",
    text_color: str = "0x1A1A1A",
) -> Path:
    """Queima callout seguindo `track` (amostras com x/y validos)."""
    segments = []
    for point in track:
        if point.get("x") is None or point.get("y") is None:
            continue
        t = float(point.get("t") or 0.0)
        x, y = float(point["x"]), float(point["y"])
        w, h = float(point.get("w") or 120.0), float(point.get("h") or 60.0)
        segments.append((t, x, y, w, h))
    if not segments:
        raise ValueError("Tracking sem pontos validos.")
    filters = []
    for index, (t, x, y, w, h) in enumerate(segments):
        end = segments[index + 1][0] if index + 1 < len(segments) else t + 3600.0
        filters.append(
            f"drawbox=x={x:.0f}:y={y:.0f}:w={w:.0f}:h={h:.0f}:c={box_color}:t=4"
            f":enable='between(t,{t:.2f},{end:.2f})'"
        )
    mid_x = sum(s[1] for s in segments) / len(segments)
    filters.append(
        f"drawtext=fontfile={FONT}:text='{_esc(text)}':x={mid_x:.0f}:y=20"
        f":fontsize=22:fontcolor={text_color}"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.mp4")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-vf",
        ",".join(filters),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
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
        raise RuntimeError(f"Overlay falhou: {proc.stderr[-500:]}")
    import os as _os

    _os.replace(temp, target)
    return target
