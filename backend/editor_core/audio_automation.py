"""Exact clip-relative volume automation, applied to each audio sample.

Segment types and cubic controls come from the same keyframe interpolator as
editing/slicing. No temporal sampling grid can erase short fades or Hold steps.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import math

__all__ = [
    "AUDIO_AUTOMATION_PROP",
    "AUDIO_AUTOMATION_RANGE",
    "normalize_volume_points",
    "volume_filter",
]

AUDIO_AUTOMATION_PROP = "volume"
AUDIO_AUTOMATION_RANGE: Tuple[float, float] = (0.0, 4.0)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _num(value: Any) -> Optional[float]:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_volume_points(raw: Any) -> List[Dict[str, Any]]:
    """Pontos de volume normalizados: t>=0, v em [0, 4], ordenados.

    Aceita tanto a lista de pontos quanto o dicionario de keyframes do clipe
    (``{"volume": [...]}``). Nunca levanta: ponto torto e descartado.
    """
    if isinstance(raw, dict):
        raw = raw.get(AUDIO_AUTOMATION_PROP)
    if not isinstance(raw, (list, tuple)):
        return []
    from .keyframes import _normalize_type
    low, high = AUDIO_AUTOMATION_RANGE
    pontos: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        t = _num(item.get("t"))
        v = _num(item.get("v"))
        if t is None or v is None or t < 0:
            continue
        ponto: Dict[str, Any] = {
            "t": float(t),
            "v": _clamp(float(v), low, high),
            "type": _normalize_type(item.get("type")),
        }
        for chave in ("in", "out"):
            if item.get(chave) is not None:
                ponto[chave] = _num(item.get(chave)) or 0.0
        pontos.append(ponto)
    pontos.sort(key=lambda p: p["t"])
    return pontos


def _expression(points: Sequence[Dict[str, Any]], *, clock: str = "t") -> str:
    from .keyframes import _control_points, _CURVED_TYPES

    def number(value):return format(float(value), '.17g')
    # The caller owns the clock: audio samples and visual frame PTS differ.
    pieces = [];ends = []
    for index in range(len(points)-1):
        a,b = points[index],points[index+1]
        span = b['t']-a['t']
        if span <= 0:continue
        kind = a.get('type','linear')
        start = number(a['t']);v0 = number(a['v']);v1 = number(b['v'])
        u = f"(({clock}-({start}))/({number(span)}))"
        if kind == 'hold':
            expression = v0
        elif kind == 'hold-next':
            expression = f"if(eq({clock},{start}),{v0},{v1})"
        elif kind in _CURVED_TYPES:
            p1,p2 = _control_points(points,index,a,b,kind)
            c1 = 3*(p1-a['v']);c2 = 3*(a['v']-2*p1+p2)
            c3 = -a['v']+3*p1-3*p2+b['v']
            expression = f"({v0}+{u}*({number(c1)}+{u}*({number(c2)}+{u}*({number(c3)}))))"
        else:
            expression = f"({v0}+({number(b['v']-a['v'])})*{u})"
        pieces.append(expression);ends.append(b['t'])
    pieces.append(number(points[-1]['v']))

    def branch(lo,hi):
        if hi-lo == 1:return pieces[lo]
        mid = (lo+hi)//2
        return f"if(lt({clock},{number(ends[mid-1])}),{branch(lo,mid)},{branch(mid,hi)})"
    tree = branch(0,len(pieces))
    return f"if(lte({clock},{number(points[0]['t'])}),{number(points[0]['v'])},{tree})"


def volume_filter(raw: Any, duration: Optional[float] = None) -> Optional[str]:
    """Preserve channel layout, exact knots and per-sample clip output time.

    ``duration`` remains accepted for API compatibility; it no longer sets a
    resampling grid. The clock is n/s from this filter's first sample,
    independent of incoming PTS. One fixed point uses the native inexpensive volume filter.
    """
    points = normalize_volume_points(raw)
    if not points:return None
    if len(points) == 1:return f"volume={points[0]['v']:.17g}"
    return f"aeval=exprs='val(ch)*({_expression(points, clock='(n/s)')})':c=same"
