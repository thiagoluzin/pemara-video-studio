"""Resolve font files before Windows FFmpeg enters Fontconfig discovery."""
from __future__ import annotations

import os
from pathlib import Path


def default_font() -> str:
    fonts_dir = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
    for filename in ("arialbd.ttf", "seguisb.ttf", "arial.ttf", "segoeui.ttf", "verdanab.ttf", "impact.ttf"):
        candidate = fonts_dir / filename
        if candidate.is_file():
            return str(candidate)
    return ""


def render_font_file(font_file: str = "") -> str:
    """Windows requires a real file; other platforms retain font discovery."""
    value = (font_file or "").strip()
    if os.name != "nt":
        return value
    if value:
        if Path(value).is_file():
            return value
        raise ValueError(f"Arquivo de fonte não encontrado: {value}")
    value = default_font()
    if not value:
        raise ValueError("Nenhuma fonte de texto disponível. Instale uma fonte ou selecione um arquivo TTF/OTF.")
    return value
