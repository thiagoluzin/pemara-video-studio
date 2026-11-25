"""Formas graficas (item 104) -- nucleo PURO.

Gera uma IMAGEM RGBA (fundo transparente) com uma forma desenhada, pronta
para entrar como clipe de sobreposicao. As formas do plano: retangulo,
elipse, poligono, linha, seta e caminho customizado (poligono de N pontos).

A forma vira um `geq` (por pixel) num canvas transparente: o `geq` define a
cor constante e o ALFA pela expressao da forma. As virgulas das expressoes
moram dentro de aspas simples, que o parser de filtros respeita.

`line`/`arrow` usam distancia ponto-segmento: a expressao nao tem `sqrt`, e
comparada ao quadrado -- mesma regra dos outros geq deste projeto.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

__all__ = ["SHAPE_KINDS", "normalize_shape", "shape_filter"]

SHAPE_KINDS: Tuple[str, ...] = ("rectangle", "ellipse", "polygon", "line", "arrow")

_MAX_POINTS = 64


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _num(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _cor_hex(bruto: Any) -> Tuple[int, int, int]:
    texto = str(bruto or "0xFFCC00").strip()
    if texto.lower().startswith("0x"):
        texto = texto[2:]
    texto = texto.lstrip("#")
    if len(texto) == 3:
        texto = "".join(c * 2 for c in texto)
    if len(texto) != 6:
        texto = "FFCC00"
    try:
        valor = int(texto, 16)
    except ValueError:
        valor = 0xFFCC00
    return (valor >> 16) & 0xFF, (valor >> 8) & 0xFF, valor & 0xFF


def normalize_shape(raw: Any) -> Dict[str, Any]:
    """Limpa o descritor da forma. Geometria em FRACOES do quadro (0..1)."""
    fonte = raw if isinstance(raw, dict) else {}
    forma = str(fonte.get("shape") or "rectangle").strip().lower()
    if forma not in SHAPE_KINDS:
        forma = "rectangle"
    pontos: List[Tuple[float, float]] = []
    cru = fonte.get("points")
    if isinstance(cru, (list, tuple)):
        for ponto in cru[:_MAX_POINTS]:
            if isinstance(ponto, (list, tuple)) and len(ponto) >= 2:
                pontos.append(
                    (
                        _clamp(_num(ponto[0], 0.0), 0.0, 1.0),
                        _clamp(_num(ponto[1], 0.0), 0.0, 1.0),
                    )
                )
    if forma in ("polygon",) and len(pontos) < 3:
        forma = "rectangle"
    return {
        "shape": forma,
        "color": str(fonte.get("color") or "0xFFCC00")[:32],
        "opacity": _clamp(_num(fonte.get("opacity"), 1.0), 0.0, 1.0),
        "x": _clamp(_num(fonte.get("x"), 0.15), 0.0, 1.0),
        "y": _clamp(_num(fonte.get("y"), 0.15), 0.0, 1.0),
        "w": _clamp(_num(fonte.get("w"), 0.4), 0.01, 1.0),
        "h": _clamp(_num(fonte.get("h"), 0.4), 0.01, 1.0),
        "points": pontos,
        "thickness": _clamp(_num(fonte.get("thickness"), 0.02), 0.002, 0.2),
    }


def _rect_expr(x0: float, y0: float, x1: float, y1: float) -> str:
    return f"between(X,{x0:.3f},{x1:.3f})*between(Y,{y0:.3f},{y1:.3f})"


def _ellipse_expr(cx: float, cy: float, rx: float, ry: float) -> str:
    ux = f"((X-{cx:.3f})/{rx:.3f})"
    uy = f"((Y-{cy:.3f})/{ry:.3f})"
    return f"lte({ux}*{ux}+{uy}*{uy},1)"


def _polygon_expr(pontos: List[Tuple[float, float]]) -> str:
    """Regra par-impar (mesma do mask_graph): soma os cruzamentos."""
    termos = []
    total = len(pontos)
    for indice in range(total):
        ax, ay = pontos[indice]
        bx, by = pontos[(indice + 1) % total]
        if abs(by - ay) < 1e-9:
            continue
        topo, base = (ay, by) if ay < by else (by, ay)
        if abs(bx - ax) < 1e-9:
            x_expr = f"{ax:.3f}"
        else:
            x_expr = f"({ax:.3f}+({bx - ax:.3f})*(Y-{ay:.3f})/{by - ay:.3f})"
        termos.append(f"lt({topo:.3f},Y)*lte(Y,{base:.3f})*lt(X,{x_expr})")
    if not termos:
        return "0"
    return "mod(" + "+".join(termos) + ",2)"


def _segment_expr(x1: float, y1: float, x2: float, y2: float, t: float) -> str:
    dx, dy = x2 - x1, y2 - y1
    l2 = max(1e-6, dx * dx + dy * dy)
    proj = f"(((X-{x1:.3f})*{dx:.4f}+(Y-{y1:.3f})*{dy:.4f})/{l2:.4f})"
    perp2 = f"((X-{x1:.3f})*{dy:.4f}-(Y-{y1:.3f})*{dx:.4f})"
    metade2 = (t * t / 4.0) * l2
    return (
        f"gte({proj},0)*lte({proj},1)"
        f"*lte({perp2}*{perp2},{metade2:.4f})"
    )


def _arrow_expr(pontos: List[Tuple[float, float]], t: float) -> str:
    (x1, y1), (x2, y2) = pontos[0], pontos[1]
    dx, dy = x2 - x1, y2 - y1
    comprimento = (dx * dx + dy * dy) ** 0.5 or 1.0
    ux, uy = dx / comprimento, dy / comprimento
    # Base da cabeca a 18% do comprimento (min 0.03).
    recuo = max(0.03, 0.18 * comprimento)
    bx, by = x2 - ux * recuo, y2 - uy * recuo
    largura = max(0.02, t * 2.2)
    px, py = -uy * largura, ux * largura
    cabeca = [(x2, y2), (bx + px, by + py), (bx - px, by - py)]
    linha = _segment_expr(x1, y1, bx, by, t)
    triangulo = _polygon_expr(cabeca)
    return f"gt(({linha})+({triangulo}),0)"


def _inside_expr(shape: Dict[str, Any], width: int, height: int) -> str:
    forma = shape["shape"]
    x0 = shape["x"] * width
    y0 = shape["y"] * height
    x1 = (shape["x"] + shape["w"]) * width
    y1 = (shape["y"] + shape["h"]) * height
    if forma == "rectangle":
        return _rect_expr(x0, y0, x1, y1)
    if forma == "ellipse":
        return _ellipse_expr(
            (x0 + x1) / 2.0, (y0 + y1) / 2.0, (x1 - x0) / 2.0, (y1 - y0) / 2.0
        )
    if forma == "polygon":
        return _polygon_expr([(px * width, py * height) for px, py in shape["points"]])
    # line/arrow: os dois primeiros pontos (ou a diagonal da caixa).
    pontos = shape["points"]
    if len(pontos) >= 2:
        a = (pontos[0][0] * width, pontos[0][1] * height)
        b = (pontos[1][0] * width, pontos[1][1] * height)
    elif len(pontos) == 1:
        a = (pontos[0][0] * width, pontos[0][1] * height)
        b = (x1, y1)
    else:
        a, b = (x0, y0), (x1, y1)
    espessura = max(1.0, shape["thickness"] * height)
    if forma == "arrow":
        return _arrow_expr([a, b], espessura)
    return _segment_expr(a[0], a[1], b[0], b[1], espessura)


def shape_filter(raw: Any, width: int, height: int) -> str:
    """Filtro `geq` que desenha a forma num canvas RGBA transparente."""
    shape = normalize_shape(raw)
    largura = max(2, int(width))
    altura = max(2, int(height))
    r, g, b = _cor_hex(shape["color"])
    dentro = _inside_expr(shape, largura, altura)
    alfa = f"{shape['opacity']:.4f}*255*({dentro})"
    # O chamador fornece a entrada transparente
    # (`color=c=black@0.0:s=WxH:d=1`); aqui so a conversao e o desenho.
    return f"format=rgba,geq=r='{r}':g='{g}':b='{b}':a='{alfa}'"
