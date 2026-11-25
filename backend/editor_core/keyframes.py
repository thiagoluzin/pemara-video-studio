"""Keyframes de transformacao por clipe (itens 16 / 89 / 90 do plano).

Clipes de vídeo e sobreposição podem ter curvas para x/y/scale/opacity/rotation.
Os tempos são relativos ao clipe de saída. O render avalia os mesmos coeficientes
em cada PTS real do FFmpeg, sem segurar o valor do meio entre pontos. Volume
usa esses coeficientes por amostra. Clipe sem curva mantém o caminho estático.

Tipos de interpolacao (itens 16 / 90 e 17 -- Graph Editor):

* ``hold`` -- constante ate o proximo ponto;
* ``linear`` -- segmento reto entre dois pontos (padrao, retrocompativel);
* ``bezier`` -- cubica com pecas ``in`` / ``out`` EXPLICITAS (o usuario
  arrasta a tangente). Sem handles degenera no S classico (smoothstep);
* ``ease-in`` -- dispara devagar (controle puxado para o inicio);
* ``ease-out`` -- freia no fim (controle puxado para o fim);
* ``ease-in-out`` -- S simetrico (aceito tambem como ``ease``);
* ``auto-bezier`` / ``continuous-bezier`` -- tangente AUTOMATICA calculada
  pelos vizinhos (Catmull-Rom): a curva passa pelo ponto com a MESMA
  inclinacao dos dois lados, sem o usuario arrastar nada.

O tipo de um ponto governa o SEGMENTO QUE COMECA NELE (o Premiere faz
igual: a interpolacao do keyframe vale para a saida dele).

**Defeito corrigido nesta rodada (medido, nao suposto):** os seis nomes
``ease-in`` / ``ease-out`` / ``ease`` / ``ease-in-out`` / ``auto-bezier`` /
``continuous-bezier`` eram TODOS reduzidos a um bezier com handles 0 -- ou
seja ``value_at`` devolvia o MESMO 0.15625 em u=0.25 para os seis. O usuario
escolhia "Ease Out" e recebia um S classico. Agora cada um tem matematica
propria e um teste que COMPARA os valores entre si (nao so o nome do tipo).

**Segundo defeito:** o interpolador lia o handle ``in`` do ponto de SAIDA
(``a``) em vez do ponto de ENTRADA (``b``) -- o docstring e o teste diziam
``in`` de ``b``, o codigo usava o de ``a``.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from .render_graph import clamp, num

__all__ = [
    "KEYFRAME_PROPS",
    "KEYFRAME_RANGES",
    "KEYFRAME_TYPES",
    "EDITOR_TYPES",
    "SMOOTH_TYPES",
    "ALIAS_TYPE",
    "EASE_FRACTION",
    "normalize_keyframes",
    "keyframe_times",
    "value_at",
    "slice_keyframes",
]

KEYFRAME_PROPS: Tuple[str, ...] = ("x", "y", "scale", "opacity", "rotation")
KEYFRAME_RANGES: Dict[str, Tuple[float, float]] = {
    "x": (-1.0, 2.0),
    "y": (-1.0, 2.0),
    "scale": (0.02, 2.0),
    "opacity": (0.0, 1.0),
    "rotation": (-180.0, 180.0),
}
KEYFRAME_TYPES: Tuple[str, ...] = (
    "hold",
    "hold-next",  # interno: degrau invertido pelo retiming de uma sequencia
    "linear",
    "bezier",
    "ease-in",
    "ease-out",
    "ease-in-out",
    "auto-bezier",
    "continuous-bezier",
)
# Tipos que o seletor do Editor de Curvas oferece (item 17). O plano lista
# exatamente estes sete. `ease-in-out` continua aceito no dado, mas nao e
# oferecido na tela -- as duas easings do Premiere sao In e Out.
EDITOR_TYPES: Tuple[str, ...] = (
    "linear",
    "hold",
    "bezier",
    "ease-in",
    "ease-out",
    "auto-bezier",
    "continuous-bezier",
)
# Tipos com tangente AUTOMATICA: nao guardam handles (nao ha o que arrastar).
SMOOTH_TYPES: Tuple[str, ...] = ("auto-bezier", "continuous-bezier")
# Atalhos de entrada -> tipo canonico. Os nomes do item 17 ja SAO canonicos:
# aceitar `ease-in` nao e alias, e o proprio nome do tipo.
ALIAS_TYPE: Dict[str, str] = {
    "ease": "ease-in-out",
    "smooth": "ease-in-out",
    "auto": "auto-bezier",
    "continuous": "continuous-bezier",
}
# Fracao canonica das easings: o ponto de controle fica a 42% do trecho --
# a curva classica de aceleracao (mesma familia do cubic-bezier(0.42, 0, ...)).
EASE_FRACTION = 0.42
# Tipos que o interpolador resolve com matematica propria (nao sao reta).
_CURVED_TYPES: Tuple[str, ...] = ("bezier", "ease-in", "ease-out", "ease-in-out") + SMOOTH_TYPES


def _normalize_type(raw: Any) -> str:
    if not isinstance(raw, str):
        return "linear"
    canon = raw.strip().lower()
    if canon in ALIAS_TYPE:
        return ALIAS_TYPE[canon]
    return canon if canon in KEYFRAME_TYPES else "linear"


def _normalize_handle(raw: Any, default: float) -> float:
    if raw is None:
        return default
    value = num(raw, None)
    if value is None:
        return default
    # Handles sao pequenos deslocamentos; limitar para nao deixar o usuario
    # pendurar a curva num so quadrante (sem isso, o cubic mistura pontos
    # na ordem errada e a curva vira um loop).
    return float(clamp(value, -2.0, 2.0))


def normalize_keyframes(raw: Any) -> Dict[str, List[Dict[str, float]]]:
    """Limpa o dicionario de keyframes de um clipe.

    Devolve ``{prop: [{"t", "v", "type", "in", "out"}, ...]}`` ordenado por
    ``t``, com os valores limitados a faixa da propriedade, ``t >= 0`` e tipo
    canonico. Pontos sem campos novos (``type`` ausente) ficam como ``linear``
    -- retrocompativel com tudo escrito antes da fase de tipos.
    """
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, List[Dict[str, float]]] = {}
    # Volume travels with the same clip-relative clock as transform curves.
    # Keeping it here prevents split/trim and transform edits from dropping it.
    for prop in (*KEYFRAME_PROPS, "volume"):
        low, high = (0.0, 4.0) if prop == "volume" else KEYFRAME_RANGES[prop]
        value = raw.get(prop)
        if not isinstance(value, (list, tuple)):
            continue
        points: List[Dict[str, float]] = []
        for point in value:
            if not isinstance(point, dict):
                continue
            t = num(point.get("t"), None)
            v = num(point.get("v"), None)
            if t is None or v is None or not math.isfinite(t) or not math.isfinite(v) or t < 0:
                continue
            entry: Dict[str, float] = {
                "t": float(t),
                "v": clamp(float(v), low, high),
            }
            entry["type"] = _normalize_type(point.get("type"))
            if entry["type"] == "bezier":
                entry["in"] = _normalize_handle(point.get("in"), 0.0)
                entry["out"] = _normalize_handle(point.get("out"), 0.0)
            elif point.get("in") is not None:
                # A tangente de entrada pertence ao segmento ANTERIOR, cujo
                # tipo pode ser bezier mesmo quando este ponto sai em linear.
                entry["in"] = _normalize_handle(point.get("in"), 0.0)
            points.append(entry)
        if len(points) >= 1:
            points.sort(key=lambda p: p["t"])
            for i, point in enumerate(points):
                if point["type"] != "bezier" and (i == 0 or points[i-1]["type"] != "bezier"):
                    point.pop("in", None)
            out[prop] = points
    return out


def keyframe_times(keyframes: Dict[str, List[Dict[str, float]]]) -> List[float]:
    """Tempos (relativos ao clipe) de todos os keyframes, ordenados e unicos."""
    times: set = set()
    for points in keyframes.values():
        for point in points:
            times.add(point["t"])
    return sorted(times)


def _bezier_value(p0: float, p1: float, p2: float, p3: float, u: float) -> float:
    """Cubica de Bezier 1D: 4 pontos de controle, parametro ``u`` em 0..1.

    O eixo do parametro e LINEAR em u (sem distorcao do eixo X): o usuario
    controla a curvatura via os handles em Y. Com isso:
    * ``out > 0`` na ponta de saida de `a` -> ease-OUT (sobe rapido, freia);
    * ``in < 0`` na ponta de entrada de `b` -> ease-IN (demora, dispara);
    * ambos simetricos -> ease-in-out (S-shape classico);
    * ambos 0 -> linear (a cubica degenera na reta).
    """
    one_minus = 1.0 - u
    return (
        (one_minus ** 3) * p0
        + 3 * (one_minus ** 2) * u * p1
        + 3 * one_minus * (u ** 2) * p2
        + (u ** 3) * p3
    )


def _secant(points: Sequence[Dict[str, float]], i: int, j: int) -> float:
    """Inclinacao (dv/dt) da reta que passa nos pontos ``i`` e ``j``."""
    dt = points[j]["t"] - points[i]["t"]
    if dt <= 0:
        return 0.0
    return (points[j]["v"] - points[i]["v"]) / dt


def _tangent_at(points: Sequence[Dict[str, float]], i: int) -> float:
    """Tangente automatica no ponto ``i`` (a MESMA dos dois lados).

    Catmull-Rom: a inclinacao e a da reta que passa pelos VIZINHOS, entao a
    curva sai de um trecho com a inclinacao com que entra no proximo -- sem
    "quina" no ponto. Nas pontas so ha um vizinho: usa-se a secante dele.
    """
    last = len(points) - 1
    if last <= 0:
        return 0.0
    if i <= 0:
        return _secant(points, 0, 1)
    if i >= last:
        return _secant(points, last - 1, last)
    return _secant(points, i - 1, i + 1)


def _control_points(
    points: Sequence[Dict[str, float]],
    i: int,
    a: Dict[str, float],
    b: Dict[str, float],
    kind: str,
) -> Tuple[float, float]:
    """Pontos de controle P1/P2 da cubica do trecho ``a`` -> ``b``.

    ``bezier`` usa os handles EXPLICITOS do dado (``out`` sai de ``a``; ``in``
    entra em ``b``); as easings do item 17 usam a fracao canonica; as bezier
    automaticas usam a tangente dos vizinhos.
    """
    if kind == "bezier":
        return a["v"] + a.get("out", 0.0), b["v"] + b.get("in", 0.0)
    delta = b["v"] - a["v"]
    if kind == "ease-in":
        return a["v"], b["v"] - EASE_FRACTION * delta
    if kind == "ease-out":
        return a["v"] + EASE_FRACTION * delta, b["v"]
    if kind == "ease-in-out":
        return a["v"] + EASE_FRACTION * delta, b["v"] - EASE_FRACTION * delta
    span = b["t"] - a["t"]
    return (
        a["v"] + _tangent_at(points, i) * span / 3.0,
        b["v"] - _tangent_at(points, i + 1) * span / 3.0,
    )


def value_at(points: Sequence[Dict[str, float]], t: float) -> float:
    """Valor interpolado em ``t`` para UMA propriedade.

    Considera o ``type`` de CADA ponto -- o tipo governa o trecho que COMECA
    nele: ``hold`` = constante ate o proximo; ``linear`` = reta; ``bezier`` =
    cubica com handles ``in`` / ``out``; ``ease-in`` / ``ease-out`` /
    ``ease-in-out`` / ``auto-bezier`` / ``continuous-bezier`` com controle
    calculado (``_control_points``). Antes do primeiro e depois do ultimo:
    valor de extremidade.
    """
    if not points:
        return 0.0
    if t <= points[0]["t"]:
        return points[0]["v"]
    if t >= points[-1]["t"]:
        return points[-1]["v"]
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        if a["t"] <= t < b["t"]:
            span = b["t"] - a["t"]
            if span <= 0:
                return b["v"]
            kind = a.get("type", "linear")
            if kind == "hold":
                return a["v"]
            if kind == "hold-next":
                return a["v"] if t == a["t"] else b["v"]
            u = (t - a["t"]) / span
            if kind in _CURVED_TYPES:
                p1, p2 = _control_points(points, i, a, b, kind)
                return _bezier_value(a["v"], p1, p2, b["v"], u)
            return a["v"] + (b["v"] - a["v"]) * u
    return points[-1]["v"]


def slice_keyframes(
    raw: Any, head: float, tail: float, *, rate: float = 1.0, reverse: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """Recorta curvas no tempo de saida sem recalcular tangentes automaticas.

    Subdivide cada cubica nos limites do recorte e guarda seus controles
    explicitos. Assim uma metade de split nao reinicia o fade nem muda a
    forma da curva. `rate` muda a escala de tempo; `reverse` inverte a curva.
    Aceita tambem volume, cuja normalizacao pertence ao modulo de audio.
    """
    if not isinstance(raw, dict) or tail <= head or rate <= 0:
        return {}
    result = {}
    for prop, points in raw.items():
        if not isinstance(points, (list, tuple)) or not points:
            continue
        knots = sorted({head, tail, *(p["t"] for p in points if head < p["t"] < tail)})
        sliced = [{"t": t-head, "v": value_at(points, t), "type": "linear"} for t in knots]
        for j, (lo, hi) in enumerate(zip(knots, knots[1:], strict=False)):
            mid = (lo+hi)/2
            original = next((i for i in range(len(points)-1)
                             if points[i]["t"] <= mid < points[i+1]["t"]), None)
            if original is None:
                sliced[j]["type"] = "hold"
                continue
            a, b = points[original], points[original+1]
            kind = a.get("type", "linear")
            if kind not in _CURVED_TYPES:
                sliced[j]["type"] = kind
                continue
            p1, p2 = _control_points(points, original, a, b, kind)
            span = b["t"]-a["t"]
            u0, u1 = (lo-a["t"])/span, (hi-a["t"])/span

            def derivative(u, p1=p1, p2=p2, a=a, b=b):
                return 3*((1-u)**2*(p1-a["v"])
                          + 2*(1-u)*u*(p2-p1) + u*u*(b["v"]-p2))

            sliced[j]["type"] = "bezier"
            sliced[j]["out"] = derivative(u0)*(u1-u0)/3
            sliced[j+1]["in"] = -derivative(u1)*(u1-u0)/3
        if reverse:
            flipped = []
            for i in range(len(sliced)-1, -1, -1):
                point = sliced[i]
                entry = {"t": tail-head-point["t"], "v": point["v"], "type": "linear"}
                if i > 0:
                    kind = sliced[i-1]["type"]
                    entry["type"] = {"hold": "hold-next", "hold-next": "hold"}.get(kind, kind)
                if "in" in point:
                    entry["out"] = point["in"]
                if "out" in point:
                    entry["in"] = point["out"]
                flipped.append(entry)
            sliced = flipped
        for point in sliced:
            point["t"] = point["t"]/rate
        result[prop] = sliced
    return result
