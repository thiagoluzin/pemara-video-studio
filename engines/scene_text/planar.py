"""Tracking planar por template matching (FASE 22, OpenCV puro).

Sem rede neural: recorta o ROI do primeiro frame e localiza nos
seguintes com `matchTemplate` (TM_CCOEFF_NORMED). Retorna a trajetoria
`[{t, x, y, w, h, score}]` amostrada a cada `step` segundos. Score baixo
demais = tracking perdido (reportado, nao inventado).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

MIN_SCORE = 0.45


def sample_frames(
    ffmpeg: str, source: Path, fps: float = 5.0, width: int = 480
) -> tuple[list, float, tuple[int, int, int, int]]:
    """Decodifica frames reduzidos p/ memoria (rawvideo gray, escala EXATA)."""
    probe = subprocess.run(
        [
            ffmpeg.replace("ffmpeg", "ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(source),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    full_w, full_h = 0, 0
    try:
        full_w, full_h = (int(v) for v in probe.stdout.strip().split(",")[:2])
    except ValueError:
        pass
    if full_w <= 0 or full_h <= 0:
        raise RuntimeError("Dimensoes do video desconhecidas.")
    sample_w = width
    sample_h = max(2, round(full_h * width / full_w))
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-vf",
        f"fps={fps},scale={sample_w}:{sample_h},format=gray",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"FFmpeg indisponivel: {exc}") from exc
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"Decodificacao falhou: {proc.stderr.decode()[-300:]}")
    frame_size = sample_w * sample_h
    raw = proc.stdout[: len(proc.stdout) // frame_size * frame_size]
    frames = [
        np.frombuffer(raw[i : i + frame_size], dtype=np.uint8).reshape(sample_h, sample_w)
        for i in range(0, len(raw), frame_size)
    ]
    return frames, fps, (full_w, full_h, sample_w, sample_h)


def track_roi(
    frames: list,
    roi: tuple[float, float, float, float],
    fps: float,
    scale: tuple[int, int, int, int],
    *,
    step: int = 1,
    min_score: float = MIN_SCORE,
) -> list[dict]:
    """Segue o ROI (coordenadas do video ORIGINAL)."""
    full_w, full_h, sample_w, sample_h = scale
    if full_w <= 0 or full_h <= 0:
        raise ValueError("Dimensoes do video desconhecidas.")
    sx, sy = sample_w / full_w, sample_h / full_h
    x, y, w, h = (roi[0] * sx, roi[1] * sy, roi[2] * sx, roi[3] * sy)
    x, y, w, h = (int(x), int(y), max(8, int(w)), max(8, int(h)))
    template = frames[0][y : y + h, x : x + w].copy()
    if template.size == 0:
        raise ValueError("ROI fora do quadro.")
    # Template plano (cor solida) tem variancia zero e quebra o CCOEFF:
    # usa SQDIFF (match perfeito = 0) e inverte o score.
    flat = float(template.std()) < 1.0
    method = cv2.TM_SQDIFF_NORMED if flat else cv2.TM_CCOEFF_NORMED
    track = [
        {
            "t": 0.0,
            "x": float(roi[0]),
            "y": float(roi[1]),
            "w": float(roi[2]),
            "h": float(roi[3]),
            "score": 1.0,
        }
    ]
    search = 40
    for index in range(step, len(frames), step):
        frame = frames[index]
        x0, y0 = max(0, x - search), max(0, y - search)
        x1, y1 = min(frame.shape[1] - w, x + search), min(frame.shape[0] - h, y + search)
        if x1 <= x0 or y1 <= y0:
            break
        region = frame[y0 : y1 + h, x0 : x1 + w]
        result = cv2.matchTemplate(region, template, method)
        min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
        if flat:
            score, best = 1.0 - float(min_val), min_loc
        else:
            score, best = float(max_val), max_loc
        if score < min_score:
            track.append(
                {
                    "t": round(index / fps, 3),
                    "x": None,
                    "y": None,
                    "w": float(roi[2]),
                    "h": float(roi[3]),
                    "score": round(float(score), 3),
                }
            )
            continue
        x, y = x0 + best[0], y0 + best[1]
        track.append(
            {
                "t": round(index / fps, 3),
                "x": round(x / sx, 1),
                "y": round(y / sy, 1),
                "w": float(roi[2]),
                "h": float(roi[3]),
                "score": round(float(score), 3),
            }
        )
    return track


def track_planar(
    ffmpeg: str,
    source: Path,
    roi: tuple[float, float, float, float],
    *,
    fps: float = 5.0,
    step: int = 1,
) -> list[dict]:
    """Conveniencia: amostra + segue. `roi` = (x, y, w, h) em pixels do video."""
    frames, actual_fps, scale = sample_frames(ffmpeg, source, fps=fps)
    if len(frames) < 2:
        raise ValueError("Video curto demais para tracking.")
    return track_roi(frames, roi, actual_fps, scale, step=step)
