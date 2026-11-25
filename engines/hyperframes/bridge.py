"""Bridge HyperFrames (FASE 19): valida, renderiza, nomeia saidas."""

from __future__ import annotations

from pathlib import Path

from .templates import TEMPLATES, list_templates, validate


def render_template(
    ffmpeg: str,
    template: str,
    parameters: dict,
    target: Path,
    *,
    width: int = 1280,
    height: int = 720,
    duration: float = 3.0,
    fps: int = 30,
) -> Path:
    """Render deterministico; levanta ValueError/RuntimeError com motivo."""
    params = validate(template, parameters)
    width = int(params.pop("width", width) or width)
    height = int(params.pop("height", height) or height)
    duration = float(params.pop("duration", duration) or duration)
    fps = int(params.pop("fps", fps) or fps)
    if not (160 <= width <= 3840 and 120 <= height <= 2160):
        raise ValueError("Resolucao fora de 160x120..3840x2160.")
    if not (0.5 <= duration <= 30.0):
        raise ValueError("Duracao entre 0.5 e 30 s.")
    if fps not in (24, 25, 30, 50, 60):
        raise ValueError("FPS em 24/25/30/50/60.")
    TEMPLATES[template]["render"](params, ffmpeg, target, width, height, duration, fps)
    return target


__all__ = ["list_templates", "render_template", "validate"]
