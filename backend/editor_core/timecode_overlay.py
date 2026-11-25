"""Timecode Overlay (item 236) -- nucleo PURO.

Queima o timecode corrente sobre o video inteiro. Usa o filtro `drawtext` com
a opcao `timecode` (HH:MM:SS:FF) e `rate` = fps do projeto -- o mesmo
contador do monitor. A fonte tem de ser explicita: sem `fontfile` o FFmpeg do
Windows cai no Fontconfig e morre com "Cannot load default config file".

Posicoes: quatro cantos, com margem proporcional a altura. O tamanho da fonte
tambem e fracao da altura, entao o overlay acompanha 480p ou 4K.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

__all__ = [
    "TIMECODE_POSITIONS",
    "normalize_timecode_overlay",
    "timecode_filter",
]

TIMECODE_POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right")

_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "position": "bottom-right",
    "fontSize": 0.045,
    "color": "white",
    "box": True,
}


def normalize_timecode_overlay(raw: Any) -> Dict[str, Any]:
    """Limpa o descritor do overlay. Nunca levanta."""
    fonte = raw if isinstance(raw, dict) else {}
    posicao = str(fonte.get("position") or _DEFAULTS["position"]).strip().lower()
    if posicao not in TIMECODE_POSITIONS:
        posicao = _DEFAULTS["position"]
    try:
        tamanho = float(fonte.get("fontSize", _DEFAULTS["fontSize"]))
    except (TypeError, ValueError):
        tamanho = _DEFAULTS["fontSize"]
    cor = str(fonte.get("color") or _DEFAULTS["color"]).strip() or "white"
    return {
        "enabled": bool(fonte.get("enabled", False)),
        "position": posicao,
        "fontSize": max(0.01, min(0.25, tamanho)),
        "color": cor[:32],
        "box": bool(fonte.get("box", True)),
    }


def timecode_filter(
    raw: Any,
    *,
    width: int,
    height: int,
    fps: float,
    font_file: str,
    escape_path: Optional[Any] = None,
) -> Optional[str]:
    """Filtro `drawtext` do timecode, ou ``None`` se desligado.

    `escape_path` recebe o caminho da fonte e devolve o texto ja escapado
    (o mesmo helper do render, que trata `:` do drive e `'`).
    """
    cfg = normalize_timecode_overlay(raw)
    if not cfg["enabled"]:
        return None
    from font_paths import render_font_file
    font_file = render_font_file(font_file)
    altura = max(2, int(height))
    taxa = max(1.0, float(fps or 25.0))
    fonte = (escape_path(font_file) if callable(escape_path)
             else str(font_file).replace("\\", "/").replace(":", "\\:").replace("'", "\\'"))
    tamanho = max(12, int(round(altura * cfg["fontSize"])))
    margem = max(8, int(round(altura * 0.02)))
    posicao = cfg["position"]
    x = f"{margem}" if posicao.endswith("left") else f"w-text_w-{margem}"
    y = f"{margem}" if posicao.startswith("top") else f"h-text_h-{margem}"
    caixa = ":box=1:boxcolor=black@0.45:boxborderw=6" if cfg["box"] else ""
    return (
        f"drawtext=fontfile='{fonte}'"
        f":timecode='00\\:00\\:00\\:00':rate={taxa:.3f}"
        f":x={x}:y={y}:fontsize={tamanho}:fontcolor={cfg['color']}{caixa}"
    )
