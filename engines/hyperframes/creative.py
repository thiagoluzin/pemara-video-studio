"""Creative mode (FASE 21, secao 57): composicao customizada com guardrails.

O Copiloto gera COMPOSICAO (JSON-DSL), nunca codigo arbitrario. Antes de
entrar na timeline ela passa, nesta ordem, por:

    validate_composition  (sandbox: allowlist estrita, tetos)
    render_creative       (preview temporario p/ revisao humana)
    create_hyperframe(template="custom")  (so apos aprovacao)

Sem arquivo externo, sem rede, sem exec: o DSL so descreve formas e texto
que o renderizador deterministico abaixo sabe desenhar.
"""

from __future__ import annotations

from .templates import _base, _drawtext, _run

MAX_ELEMENTS = 20
MAX_TEXT = 80
BG_COLORS = {
    "navy": "0x101828",
    "ink": "0x0B0F19",
    "paper": "0xF5F2EA",
    "brand": "0x14324A",
}
FG_COLORS = {
    "white": "white",
    "muted": "0xCCCCCC",
    "accent": "0x4DA3FF",
    "gold": "0xFFDD55",
    "ink": "0x1A1A1A",
}


def validate_composition(spec: object) -> dict:
    """Sandbox de entrada: tudo fora do allowlist e rejeitado com motivo."""
    if not isinstance(spec, dict):
        raise ValueError("Composicao deve ser um objeto.")
    known_top = {"background", "elements", "duration", "width", "height", "fps"}
    unknown = sorted(set(spec) - known_top)
    if unknown:
        raise ValueError(f"Chaves desconhecidas: {', '.join(unknown)}.")
    background = str(spec.get("background") or "navy")
    if background not in BG_COLORS:
        raise ValueError(f"background deve ser um de {sorted(BG_COLORS)}.")
    elements = spec.get("elements")
    if not isinstance(elements, list) or not elements or len(elements) > MAX_ELEMENTS:
        raise ValueError(f"elements: lista com 1 a {MAX_ELEMENTS} itens.")
    clean_elements = []
    for pos, element in enumerate(elements):
        if not isinstance(element, dict):
            raise ValueError(f"Elemento {pos} invalido.")
        kind = element.get("kind")
        if kind not in ("rect", "text"):
            raise ValueError(f"Elemento {pos}: kind rect|text.")
        known = {"kind", "x", "y", "w", "h", "color", "text", "size", "fade"}
        bad = sorted(set(element) - known)
        if bad:
            raise ValueError(f"Elemento {pos}: chaves proibidas: {', '.join(bad)}.")
        color = str(element.get("color") or "accent")
        if color in FG_COLORS:
            color = FG_COLORS[color]
        elif color not in FG_COLORS.values():
            raise ValueError(f"Elemento {pos}: cor {sorted(FG_COLORS)}.")
        clean = {
            "kind": kind,
            "x": _num(element.get("x"), 0.0, 0.0, 3840.0, pos, "x"),
            "y": _num(element.get("y"), 0.0, 0.0, 2160.0, pos, "y"),
            "w": _num(element.get("w"), 200.0, 4.0, 3840.0, pos, "w"),
            "h": _num(element.get("h"), 60.0, 4.0, 2160.0, pos, "h"),
            "color": color,
            "text": str(element.get("text") or "")[:MAX_TEXT],
            "size": int(_num(element.get("size"), 20.0, 8.0, 120.0, pos, "size")),
            "fade": bool(element.get("fade", True)),
        }
        if kind == "text" and not clean["text"].strip():
            raise ValueError(f"Elemento {pos}: texto vazio.")
        clean_elements.append(clean)
    return {
        "background": background,
        "elements": clean_elements,
        "duration": float(spec.get("duration") or 3.0),
        "width": int(spec.get("width") or 1280),
        "height": int(spec.get("height") or 720),
        "fps": int(spec.get("fps") or 30),
    }


def _num(value: object, default: float, low: float, high: float, pos: int, name: str) -> float:
    try:
        number = float(value) if value is not None else default
    except (TypeError, ValueError):
        raise ValueError(f"Elemento {pos}: {name} numerico.") from None
    if not low <= number <= high:
        raise ValueError(f"Elemento {pos}: {name} fora de [{low:g},{high:g}].")
    return number


def render_creative(ffmpeg: str, spec: dict, target, *, preview: bool = False):
    """Render deterministico do DSL validado (preview = 480p)."""
    from pathlib import Path as _Path

    clean = validate_composition(spec)
    width, height, fps = clean["width"], clean["height"], clean["fps"]
    duration = clean["duration"]
    if preview:
        width, height = 854, 480
    if not (160 <= width <= 3840 and 120 <= height <= 2160):
        raise ValueError("Resolucao fora de 160x120..3840x2160.")
    if not (0.5 <= duration <= 30.0):
        raise ValueError("Duracao entre 0.5 e 30 s.")
    if fps not in (24, 25, 30, 50, 60):
        raise ValueError("FPS em 24/25/30/50/60.")
    target = _Path(target)
    filters = []
    for element in clean["elements"]:
        fade_in = 0.4 if element["fade"] else 0.0
        if element["kind"] == "rect":
            filters.append(
                f"drawbox=x={element['x']:.0f}:y={element['y']:.0f}:w={element['w']:.0f}:h={element['h']:.0f}:c={element['color']}:t=fill"
            )
        else:
            filters.append(
                _drawtext(
                    element["text"],
                    f"{element['x']:.0f}",
                    f"{element['y']:.0f}",
                    element["size"],
                    color=element["color"],
                    alpha_in=fade_in,
                    alpha_out=0.4,
                    duration=duration,
                )
            )
    _run(
        ffmpeg,
        [
            *_base(width, height, BG_COLORS[clean["background"]], duration, fps),
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
        ],
        target,
    )
    return target
