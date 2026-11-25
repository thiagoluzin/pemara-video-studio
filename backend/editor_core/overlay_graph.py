"""Grafo FFmpeg das sobreposicoes (logo, marca d'agua, sticker, desenho).

Este modulo e **puro**: nao toca disco, nao chama FFmpeg e nao depende do
resto do nucleo. Recebe descritores de sobreposicao e devolve strings de
filtro -- da para provar que a composicao esta certa comparando a string
gerada (`tests/test_overlay_graph.py`) sem renderizar nada.

Geometria normalizada. `x`/`y` sao a fracao do ESPACO LIVRE do quadro
(`0` encosta na esquerda/topo, `1` encosta na direita/base, `0.5` centraliza)
e `scale` e a largura da sobreposicao como fracao da largura do quadro.
Posicao em fracao e o que faz a mesma marca d'agua cair no mesmo lugar em
1080p, QHD e 4K -- que e o que o usuario espera ao trocar a resolucao na
exportacao. Em pixel, tudo teria de ser recalculado a cada troca.

`x`/`y` como fracao do espaco livre (e nao do quadro) tem uma vantagem
pratica: `1` encosta a sobreposicao na borda direita/base seja qual for a
proporcao dela. Com fracao do quadro, um logo largo sairia cortado.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .common import OVERLAY_ANIMATIONS
from .keyframes import normalize_keyframes
from .render_graph import clamp, fmt, num

__all__ = [
    "MIN_OVERLAY_SECONDS",
    "OVERLAY_ANIMATION_SECONDS",
    "OVERLAY_DEFAULTS",
    "OVERLAY_FIELD_KEYS",
    "OVERLAY_RANGES",
    "build_overlay_graph",
    "normalize_overlay_fields",
    "overlay_fade_filters",
    "overlay_scale_width",
    "overlay_spec_params",
]

MIN_OVERLAY_SECONDS = 0.05
# Duracao da animacao de entrada: curta o bastante para nao atrapalhar e
# longa o bastante para nao virar um "pisca".
OVERLAY_ANIMATION_SECONDS = 0.45
# `slide` empurra a sobreposicao para baixo, em fracao da altura dela.
SLIDE_OFFSET_RATIO = 0.08

OVERLAY_FIELD_KEYS: Tuple[str, ...] = (
    "overlayX",
    "overlayY",
    "overlayScale",
    "overlayOpacity",
    "overlayRotation",
    "overlayAnimation",
)

OVERLAY_DEFAULTS: Dict[str, Any] = {
    "overlayX": 0.03,
    "overlayY": 0.03,
    "overlayScale": 0.18,
    "overlayOpacity": 1.0,
    "overlayRotation": 0.0,
    "overlayAnimation": "none",
}

# Faixas aceitas. Fora disso o FFmpeg rejeita ou o resultado fica inutilizavel.
OVERLAY_RANGES: Dict[str, Tuple[float, float]] = {
    "overlayX": (-1.0, 2.0),
    "overlayY": (-1.0, 2.0),
    "overlayScale": (0.02, 2.0),
    "overlayOpacity": (0.0, 1.0),
    "overlayRotation": (-180.0, 180.0),
}


def normalize_overlay_fields(raw: Any) -> Dict[str, Any]:
    """Limpa os campos de sobreposicao de um clipe.

    Nunca levanta: uma sobreposicao com valor invalido nao pode impedir o
    render. O que estiver fora de faixa e trazido para dentro dela.
    """
    source = raw if isinstance(raw, dict) else {}
    result: Dict[str, Any] = {}
    for key, default in OVERLAY_DEFAULTS.items():
        if key == "overlayAnimation":
            kind = str(source.get(key) or "none").strip().lower()
            result[key] = kind if kind in OVERLAY_ANIMATIONS else "none"
            continue
        low, high = OVERLAY_RANGES[key]
        result[key] = round(clamp(num(source.get(key), default), low, high), 4)
    return result


def overlay_spec_params(raw: Any) -> Dict[str, Any]:
    """Campos normalizados do clipe -> chaves curtas do descritor de grafo."""
    fields = normalize_overlay_fields(raw)
    return {
        "x": fields["overlayX"],
        "y": fields["overlayY"],
        "scale": fields["overlayScale"],
        "opacity": fields["overlayOpacity"],
        "rotation": fields["overlayRotation"],
        "animation": fields["overlayAnimation"],
        "keyframes": normalize_keyframes(raw.get("keyframes")),
    }


def overlay_scale_width(width: int, scale: Any) -> int:
    """Largura em pixels da sobreposicao, sempre PAR (yuv420p/x264)."""
    base = max(2, int(num(width, 1920)))
    target = int(round(base * clamp(num(scale, OVERLAY_DEFAULTS["overlayScale"]), 0.02, 2.0)))
    target = max(2, target)
    if target % 2:
        target += 1
    return target


def overlay_fade_filters(animation: str, start: float, end: float) -> List[str]:
    """Filtros `fade` da animacao de entrada, em ordem.

    O `fade` roda no tempo PROPRIO da sobreposicao (o PNG entra como um
    stream novo, com PTS a partir de zero), enquanto o `enable` do overlay
    compara com o tempo do video final. Por isso o fade-out usa
    `duracao - folga`, e nao `end - folga`.
    """
    if animation not in {"fade", "slide"}:
        return []
    span = max(0.0, num(end, 0.0) - num(start, 0.0))
    if span <= MIN_OVERLAY_SECONDS:
        return []
    duration = min(OVERLAY_ANIMATION_SECONDS, span / 3.0)
    if duration <= 0.0:
        return []
    return [
        f"fade=t=in:st=0:d={fmt(duration)}:alpha=1",
        f"fade=t=out:st={fmt(span - duration)}:d={fmt(duration)}:alpha=1",
    ]


def build_overlay_graph(
    specs: Sequence[Dict[str, Any]],
    base_label: str,
    width: int,
    height: Optional[int] = None,
    fps: float = 30.0,
    *,
    high_bit_depth: bool = False,
) -> Tuple[List[str], str]:
    """Empilha as sobreposicoes sobre o video ja montado.

    `specs` e uma lista de descritores, em ordem de empilhamento:
        {"input": 3, "start": 1.0, "end": 5.0, "x": 0.03, "y": 0.03,
         "scale": 0.18, "opacity": 0.8, "rotation": 0.0, "animation": "fade",
         "keyframes": {"opacity": [{"t": 0, "v": 0}, {"t": 1, "v": 1}]}}

    `start`/`end` ja vem em TEMPO DE SAIDA (depois de descontar as transicoes
    da trilha de video): o `enable` do overlay compara com o tempo do video
    final, nao com a timeline crua. Se a conta fosse feita no tempo cru, a
    sobreposicao apareceria adiantada depois de cada transicao.

    Curvas visuais são avaliadas a cada PTS local do clipe numa transformação
    afim de canvas fixo. Sem curvas, o caminho estático continua o mesmo.

    Devolve (filtros, rotulo_de_saida). A ultima sobreposicao fica na frente.
    """
    if not specs:
        return [], base_label
    width = max(2, int(num(width, 1920)))

    filters: List[str] = []
    current = base_label
    for index, spec in enumerate(specs):
        spec=dict(spec,outputFps=fps)
        if spec.get('retainedWindow'):
            window=spec['retainedWindow'];original=window['original']
            spec=dict(spec,sourceSpec={k:original.get(k) for k in ('sourceStart','duration','speed','reverse','freeze','speedRamp','timeInterpolation','warp')},**overlay_spec_params(original))
        source_spec=spec.get('sourceSpec') or {}
        if spec.get('inputColorAlpha') and spec.get('inputColorFilters'):
            from .color_pipeline import apply_source_color_graph
            color_label=f'ovcm_{index}'
            raw_label=str(spec.get('inputLabel') or f"{int(spec['input'])}:v")
            apply_source_color_graph(
                filters, raw_label, spec['inputColorFilters'], color_label,
                f'ovc_{index}_', alpha=True, high_bit_depth=high_bit_depth,
                source_rgb=bool(spec.get('inputColorRgb')),
            )
            spec=dict(spec,inputLabel=color_label,inputColorFilters=[],
                      sourceSpec=dict(source_spec,inputLabel=color_label,inputColorFilters=[]))
            source_spec=spec['sourceSpec']
        from .mesh_warp import active as active_warp,chain as warp_chain
        if active_warp(source_spec.get('warp')):
            # Deform the source once, before either static or animated scaling.
            # Both branches consume exactly the same alpha-bearing image.
            source_label=f'warp_overlay_{index}'
            raw_warp_in=str(spec.get('inputLabel') or f"{int(spec['input'])}:v")
            filters.append(f"[{raw_warp_in}]"+','.join(list(spec.get('inputColorFilters') or [])+warp_chain(source_spec['warp']))+f'[{source_label}]')
            spec=dict(spec,inputLabel=source_label,inputColorFilters=[],
                      sourceSpec=dict(source_spec,warp={},inputLabel=source_label,inputColorFilters=[]))
        keyframes = {k:v for k,v in (spec.get("keyframes") or {}).items() if k != "volume" and v}
        if keyframes:
            current = _build_keyframed_overlay(filters, index, spec, keyframes, current, width, height or width, fps, high_bit_depth=high_bit_depth)
        else:
            current = _build_static_overlay(filters, index, spec, current, width, high_bit_depth=high_bit_depth)
    return filters, current


def _build_static_overlay(
    filters: List[str],
    index: int,
    spec: Dict[str, Any],
    current: str,
    width: int,
    *,
    high_bit_depth: bool = False,
) -> str:
    """Sobreposicao sem keyframes: um so overlay, com fade/slide se pedido."""
    start = max(0.0, num(spec.get("start"), 0.0))
    end = num(spec.get("end"), 0.0)
    if end - start < MIN_OVERLAY_SECONDS:
        return current
    values = {
        "x": clamp(num(spec.get("x"), OVERLAY_DEFAULTS["overlayX"]), *OVERLAY_RANGES["overlayX"]),
        "y": clamp(num(spec.get("y"), OVERLAY_DEFAULTS["overlayY"]), *OVERLAY_RANGES["overlayY"]),
        "scale": num(spec.get("scale"), OVERLAY_DEFAULTS["overlayScale"]),
        "opacity": clamp(
            num(spec.get("opacity"), OVERLAY_DEFAULTS["overlayOpacity"]), 0.0, 1.0
        ),
        "rotation": clamp(
            num(spec.get("rotation"), OVERLAY_DEFAULTS["overlayRotation"]), -180.0, 180.0
        ),
    }
    animation = str(spec.get("animation") or "none").strip().lower()
    if animation not in OVERLAY_ANIMATIONS:
        animation = "none"
    return _emit_overlay(
        filters, index, spec, current, width,
        start=start, end=end, values=values, animation=animation, high_bit_depth=high_bit_depth,
    )


def _build_keyframed_overlay(filters, index, spec, keyframes, current, width, height, fps, *, high_bit_depth: bool = False):
    """Actual frame-time curves; a single affine overlay, no held midpoint."""
    from .frame_animation import animated_overlay_filters
    start=max(0.,num(spec.get("start"),0.));end=num(spec.get("end"),0.)
    if end-start < MIN_OVERLAY_SECONDS:
        return current
    label=f"ovl{index}animated";out=f"v{label}"
    overlay_fmt = 'yuv420p10' if high_bit_depth else 'auto'
    if not keyframes.get('scale') and not keyframes.get('rotation'):
        from .frame_animation import native_overlay_filters
        filters.extend(native_overlay_filters(dict(spec,keyframes=keyframes),width,height,fps,
            prefix=f"nov{index}",current=current,out=out))
        return out
    filters.extend(animated_overlay_filters("",dict(spec,keyframes=keyframes),width,height,fps,
        prefix=f"aov{index}",out=f"[{label}]"))
    filters.append(f"[{current}][{label}]overlay=0:0:format={overlay_fmt}:enable='gte(t,{start:.17g})*lt(t,{end:.17g})'[{out}]")
    return out


def _emit_overlay(
    filters: List[str],
    tag: str,
    spec: Dict[str, Any],
    current: str,
    width: int,
    *,
    start: float,
    end: float,
    values: Dict[str, float],
    animation: Optional[str],
    high_bit_depth: bool = False,
) -> str:
    """Emite UM overlay de sobreposicao com valores constantes no segmento.

    `values` ja traz x/y/scale/opacity/rotation interpolados. `animation` so
    existe no caminho estatico (fade/slide); no caminho de keyframes e None.
    """
    x = clamp(values.get("x", OVERLAY_DEFAULTS["overlayX"]), *OVERLAY_RANGES["overlayX"])
    y = clamp(values.get("y", OVERLAY_DEFAULTS["overlayY"]), *OVERLAY_RANGES["overlayY"])
    opacity = clamp(values.get("opacity", OVERLAY_DEFAULTS["overlayOpacity"]), 0.0, 1.0)
    rotation = clamp(values.get("rotation", OVERLAY_DEFAULTS["overlayRotation"]), -180.0, 180.0)
    input_index = int(num(spec.get("input"), 0))

    label = f"ovl{tag}"
    from .mesh_warp import chain as warp_chain
    base_fmt = "yuva444p10le" if high_bit_depth else "rgba"
    pieces = list(spec.get('inputColorFilters') or []) + warp_chain((spec.get('sourceSpec') or {}).get('warp')) + [
        f"format={base_fmt}",
        f"scale={overlay_scale_width(width, values.get('scale'))}:-2",
        "setsar=1",
    ]
    if opacity < 0.999:
        pieces.append(f"lut=a='val*{fmt(opacity)}'" if high_bit_depth else f"colorchannelmixer=aa={fmt(opacity)}")
    if animation:
        retained=spec.get('retainedWindow')
        pieces.extend(overlay_fade_filters(animation,retained['start'] if retained else start,retained['end'] if retained else end))
    if abs(rotation) > 1e-6:
        angle = fmt(math.radians(rotation))
        pieces.append(f"rotate={angle}:ow=rotw({angle}):oh=roth({angle}):c=none")
    retained=spec.get('retainedWindow')
    if retained:pieces.append(f"fps={fmt(float(spec.get('outputFps') or 30))}:round=up")
    input_label=str(spec.get('inputLabel') or f'{input_index}:v')
    filters.append(f"[{input_label}]" + ",".join(pieces) + f"[{label}]")

    if retained:
        from .overlay_window import sample
        label=sample(filters,label,retained,f'ovsample{tag}',absolute=True)
        shifted=f'ovsample{tag}placed';filters.append(f'[{label}]setpts=PTS+{start:.17g}/TB[{shifted}]');label=shifted
    x_expr = f"(W-w)*{fmt(x)}"
    y_expr = f"(H-h)*{fmt(y)}"
    if animation == "slide":
        span = max(0.05, min(OVERLAY_ANIMATION_SECONDS, ((retained['end']-retained['start']) if retained else (end-start))/3.0))
        from .overlay_window import clock
        local=clock(retained,f'(t-{start:.17g})') if retained else f'(t-{start:.17g})'
        y_expr=f"(H-h)*{fmt(y)}+h*{fmt(SLIDE_OFFSET_RATIO)}*(1-min(1,max(0,({local})/{fmt(span)})))"
    out = f"v{label}"
    format_option = ':format=yuv420p10' if high_bit_depth else (':format=auto' if spec.get('inputLabel') else '')
    enable=f"between(t,{fmt(start)},{fmt(end)})"
    if retained:enable=f"gte(t,{start:.17g})*lt(t,{end:.17g})"
    filters.append(
        f"[{current}][{label}]overlay="
        f"x='{x_expr}':y='{y_expr}':"
        f"enable='{enable}'{format_option}[{out}]"
    )
    return out
