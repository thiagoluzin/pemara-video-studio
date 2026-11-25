"""Editor de Curvas / Graph Editor (item 17 do plano) -- nucleo PURO.

O editor NAO tem matematica propria: a curva desenhada e amostrada com
`value_at` de `keyframes.py`, o MESMO interpolador que o render usa. Se o
grafico e o pixel divergissem, o usuario estaria animando no escuro -- entao
a fonte e uma so.

As operacoes sao por TEMPO, nunca por indice. O QML nao guarda indices, que
envelhecem quando um ponto e removido (a mesma licao do `order` derivado da
Fase 1A na timeline: posicao e a fonte da verdade, indice e derivado).

O que mora aqui:

* ``add_keyframe`` / ``remove_keyframe`` / ``move_keyframe`` /
  ``set_keyframe_type`` -- sempre devolvem um dicionario NOVO e normalizado,
  pronto para entrar num comando de desfazer (nada de mutar o do chamador);
* ``toggle_keyframe`` -- o losango do Premiere: apaga o ponto no tempo pedido
  se ele existe; se nao existe, cria com o valor INTERPOLADO (o que esta na
  tela agora), nao com um valor arbitrario;
* ``sample_curve`` / ``graph_data`` -- a polilinha do grafico, ja normalizada
  em x (tempo) e y (faixa da propriedade) para o QML so multiplicar por
  largura/altura;
* ``graph_point_to_keyframe`` -- clique no grafico -> (tempo, valor).

Sem Qt, sem FFmpeg, sem arquivo: tudo isto e testavel na suite rapida.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .keyframes import (
    EDITOR_TYPES,
    KEYFRAME_RANGES,
    normalize_keyframes,
    value_at,
)
from .overlay_graph import OVERLAY_DEFAULTS, OVERLAY_RANGES
from .render_graph import clamp, num

__all__ = [
    "PROP_ORDER",
    "PROP_FIELDS",
    "PROP_LABELS",
    "MIN_KEYFRAME_GAP",
    "DEFAULT_SAMPLES",
    "static_value",
    "keyframe_range",
    "points_of",
    "index_at",
    "same_keyframes",
    "add_keyframe",
    "remove_keyframe",
    "toggle_keyframe",
    "move_keyframe",
    "set_keyframe_type",
    "sample_curve",
    "graph_data",
    "graph_point_to_keyframe",
]

# Ordem em que o painel lista as propriedades: a que o usuario mexe primeiro
# (opacidade) no topo; as de posicao juntas, como no Premiere.
PROP_ORDER: Tuple[str, ...] = ("opacity", "x", "y", "scale", "rotation", "volume")
# Propriedade do editor -> campo do clipe. E a MESMA ligacao que
# `overlay_spec_params` faz para o grafo de render (ha teste de divergencia).
PROP_FIELDS: Dict[str, str] = {
    "volume": "volume",
    "opacity": "overlayOpacity",
    "x": "overlayX",
    "y": "overlayY",
    "scale": "overlayScale",
    "rotation": "overlayRotation",
}
PROP_LABELS: Dict[str, str] = {
    "volume": "Volume do áudio",
    "opacity": "Opacidade",
    "x": "Posição X",
    "y": "Posição Y",
    "scale": "Escala",
    "rotation": "Rotação",
}
# Dois keyframes a menos de 20 ms sao o MESMO ponto: o grafico tem ~48 amostras
# por trecho e um quadro a 50 fps dura 20 ms -- abaixo disso o usuario nao
# consegue nem ver que existem dois.
MIN_KEYFRAME_GAP = 0.02
# Amostras do grafico. 48 desenha curva suave em 120 px e nao pesa no QML.
DEFAULT_SAMPLES = 48


def keyframe_range(prop: str) -> Tuple[float, float]:
    """Faixa da propriedade, pela fonte que o RENDER usa (overlay)."""
    if prop == "volume":
        return (0.0, 4.0)
    campo = PROP_FIELDS.get(prop)
    if campo in OVERLAY_RANGES:
        return OVERLAY_RANGES[campo]
    return KEYFRAME_RANGES.get(prop, (0.0, 1.0))


def static_value(clip: Any, prop: str) -> float:
    """Valor ATUAL do clipe para a propriedade (o que se ve sem keyframes).

    E o piso do grafico: desenhar zero quando a sobreposicao esta em x=0,03
    seria mentir sobre onde o clipe esta.
    """
    campo = PROP_FIELDS.get(prop)
    low, high = keyframe_range(prop)
    default = 1.0 if prop == "volume" else OVERLAY_DEFAULTS.get(campo, low)
    source = clip if isinstance(clip, dict) else {}
    if source.get("track") == "video" and prop != "volume":
        from .visual_transform import normalize_transform
        return float(clamp(normalize_transform(source.get("visualTransform"))[prop], low, high))
    return float(clamp(num(source.get(campo), default), low, high))


def points_of(keyframes: Any, prop: str) -> List[Dict[str, float]]:
    """Pontos ja normalizados de UMA propriedade (lista vazia se nao ha)."""
    return list(normalize_keyframes(keyframes).get(prop, []))


def index_at(
    points: Sequence[Dict[str, float]], t: float, tol: float = MIN_KEYFRAME_GAP
) -> Optional[int]:
    """Indice do ponto no tempo ``t`` (dentro da tolerancia), ou None."""
    alvo = num(t, None)
    if alvo is None:
        return None
    for i, point in enumerate(points):
        if abs(point["t"] - alvo) <= tol:
            return i
    return None


def same_keyframes(a: Any, b: Any) -> bool:
    """True se os dois dicionarios de keyframes sao o MESMO dado normalizado.

    A ponte usa isto para nao empilhar um passo de desfazer que nao muda nada
    (uma acao morta no historico e pior que nenhuma).
    """
    return normalize_keyframes(a) == normalize_keyframes(b)


def _replace(keyframes: Any, prop: str, points: List[Dict[str, float]]) -> Dict[str, Any]:
    """Devolve o dicionario inteiro com os pontos de ``prop`` trocados."""
    out: Dict[str, Any] = {}
    for chave, valor in normalize_keyframes(keyframes).items():
        if chave != prop:
            out[chave] = valor
    if points:
        out[prop] = points
    return normalize_keyframes(out)


def add_keyframe(
    keyframes: Any,
    prop: str,
    t: float,
    v: float,
    kind: str = "linear",
    *, tol: float = MIN_KEYFRAME_GAP,
) -> Dict[str, Any]:
    """Acrescenta (ou SUBSTITUI) um keyframe em ``t``.

    Um ponto no mesmo instante nao e um ponto novo: e o mesmo ponto com outro
    valor -- por isso substitui em vez de duplicar. Duplicar deixaria dois
    keyframes no mesmo t e a interpolacao pegaria o primeiro em silencio.
    """
    if prop not in PROP_ORDER:
        return normalize_keyframes(keyframes)
    pontos = points_of(keyframes, prop)
    entrada: Dict[str, Any] = {"t": t, "v": v, "type": kind}
    indice = index_at(pontos, t, tol)
    if indice is None:
        pontos.append(entrada)
    else:
        # Preserva os handles ja ajustados pelo usuario quando o tipo e o mesmo.
        antigo = pontos[indice]
        if str(antigo.get("type")) == str(kind):
            for chave in ("in", "out"):
                if chave in antigo:
                    entrada[chave] = antigo[chave]
        pontos[indice] = entrada
    return _replace(keyframes, prop, pontos)


def remove_keyframe(
    keyframes: Any, prop: str, t: float, tol: float = MIN_KEYFRAME_GAP
) -> Dict[str, Any]:
    """Tira o keyframe de ``t``. Sem ponto no tempo pedido, devolve igual."""
    pontos = points_of(keyframes, prop)
    indice = index_at(pontos, t, tol)
    if indice is None:
        return normalize_keyframes(keyframes)
    del pontos[indice]
    return _replace(keyframes, prop, pontos)


def toggle_keyframe(
    keyframes: Any,
    prop: str,
    t: float,
    v: float,
    kind: str = "linear",
    *, tol: float = MIN_KEYFRAME_GAP,
) -> Dict[str, Any]:
    """O losango do Premiere: tem ponto -> apaga; nao tem -> cria com ``v``.

    ``v`` e o valor que a tela mostra naquele instante (interpolado). Criar com
    um valor arbitrario daria um "pulo" no momento de marcar o primeiro ponto.
    """
    pontos = points_of(keyframes, prop)
    if index_at(pontos, t, tol) is not None:
        return remove_keyframe(keyframes, prop, t, tol)
    return add_keyframe(keyframes, prop, t, v, kind, tol=tol)


def move_keyframe(
    keyframes: Any,
    prop: str,
    t: float,
    new_t: float,
    new_v: Optional[float] = None,
    tol: float = MIN_KEYFRAME_GAP,
    duration: Optional[float] = None,
) -> Dict[str, Any]:
    """Move o keyframe de ``t`` para ``new_t`` (e, se dado, para ``new_v``).

    Arrastar um ponto POR CIMA de outro nao pode engolir o vizinho: o ponto que
    estava no destino e removido (dois keyframes no mesmo instante nao
    existem) -- o Premiere faz igual.
    """
    pontos = points_of(keyframes, prop)
    indice = index_at(pontos, t, tol)
    if indice is None:
        return normalize_keyframes(keyframes)
    ponto = dict(pontos[indice])
    destino = num(new_t, ponto["t"])
    if duration is not None and duration > 0:
        destino = clamp(destino, 0.0, float(duration))
    ponto["t"] = destino
    if new_v is not None:
        ponto["v"] = new_v
    restantes = [
        p for i, p in enumerate(pontos) if i != indice and abs(p["t"] - destino) > tol
    ]
    restantes.append(ponto)
    return _replace(keyframes, prop, restantes)


def set_keyframe_type(
    keyframes: Any,
    prop: str,
    t: float,
    kind: str,
    tol: float = MIN_KEYFRAME_GAP,
) -> Dict[str, Any]:
    """Troca a interpolacao do ponto de ``t`` (item 17).

    Handles de bezier nao servem para os tipos CALCULADOS: manter ``in``/``out``
    num ease-in sugeriria que o usuario pode arrastar a tangente dele (o
    interpolador ignora).
    """
    pontos = points_of(keyframes, prop)
    indice = index_at(pontos, t, tol)
    if indice is None:
        return normalize_keyframes(keyframes)
    ponto = dict(pontos[indice])
    ponto["type"] = kind
    if str(ponto.get("type")) != "bezier":
        ponto.pop("in", None)
        ponto.pop("out", None)
    pontos[indice] = ponto
    return _replace(keyframes, prop, pontos)


def _normalizado(valor: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return clamp((valor - low) / (high - low), 0.0, 1.0)


def _duracao_de(clip: Any) -> float:
    """Duracao em tempo de SAIDA do clipe (o keyframe e relativo a ela)."""
    fonte = clip if isinstance(clip, dict) else {}
    duracao = num(fonte.get("outputDuration"), None)
    if duracao is None:
        base = num(fonte.get("duration"), 0.0)
        velocidade = num(fonte.get("speed"), 1.0) or 1.0
        duracao = base / velocidade
    return max(0.0, float(duracao or 0.0))


def sample_curve(
    points: Sequence[Dict[str, float]],
    duration: float,
    samples: int = DEFAULT_SAMPLES,
    default: float = 0.0,
    prop: str = "opacity",
) -> List[Dict[str, float]]:
    """Polilinha do grafico: ``{t, v, x, y}`` com x e y em 0..1.

    A malha e uniforme, MAS os tempos de keyframe entram nela: sem isso um
    `hold` apareceria como rampa (a amostra cairia no meio do degrau e o
    grafico desenharia uma reta entre dois valores que na verdade saltam).
    """
    low, high = keyframe_range(prop)
    dur = max(0.0, num(duration, 0.0))
    n = max(2, int(num(samples, DEFAULT_SAMPLES) or DEFAULT_SAMPLES))

    def registro(t: float, v: float) -> Dict[str, float]:
        x = clamp(t / dur, 0.0, 1.0) if dur > 0 else 0.0
        return {
            "t": float(t),
            "v": float(v),
            "x": round(float(x), 6),
            "y": round(float(_normalizado(v, low, high)), 6),
        }

    if not points:
        valor = clamp(num(default, low), low, high)
        return [registro(0.0, valor), registro(dur, valor)]

    tempos = {0.0, dur}
    for i in range(n):
        tempos.add(dur * i / (n - 1))
    for ponto in points:
        tempos.add(clamp(ponto["t"], 0.0, dur))
    result = []
    for t in sorted(tempos):
        # A true Hold discontinuity needs two vertices at the SAME time.
        # Merely adding the knot draws a false ramp from the previous sample.
        exact = next((i for i,p in enumerate(points) if abs(p["t"]-t)<1e-9), None)
        values = []
        if exact is not None and exact > 0 and points[exact-1].get("type") == "hold":
            values.append(points[exact-1]["v"])
        values.append(value_at(points,t))
        if exact is not None and exact+1 < len(points) and points[exact].get("type") == "hold-next":
            values.append(points[exact+1]["v"])
        for value in values:
            shown = value if prop == "volume" else clamp(value,low,high)
            record = registro(t,shown)
            if not result or result[-1] != record:
                result.append(record)
    return result


def graph_data(clip: Any, prop: str, samples: int = DEFAULT_SAMPLES) -> Dict[str, Any]:
    """Tudo o que o painel precisa para UMA propriedade (item 17).

    ``pontos`` sao os diamantes; ``curva`` e a polilinha; ``estatico`` e o valor
    sem keyframes. Tudo ja normalizado -- o QML nao faz conta de faixa.
    """
    chave = prop if prop in PROP_ORDER else PROP_ORDER[0]
    low, high = keyframe_range(chave)
    fonte = clip if isinstance(clip, dict) else {}
    duracao = _duracao_de(clip)
    pontos = points_of(fonte.get("keyframes"), chave)
    estatico = static_value(clip, chave)
    diamantes = [
        {
            "t": ponto["t"],
            "v": ponto["v"],
            "x": round(clamp(ponto["t"] / duracao, 0.0, 1.0), 6) if duracao > 0 else 0.0,
            "y": round(_normalizado(ponto["v"], low, high), 6),
            "tipo": str(ponto.get("type") or "linear"),
        }
        for ponto in pontos
    ]
    return {
        "prop": chave,
        "campo": PROP_FIELDS.get(chave, ""),
        "rotulo": PROP_LABELS.get(chave, chave),
        "faixa": [low, high],
        "duracao": duracao,
        "estatico": round(estatico, 6),
        "temKeyframes": bool(pontos),
        "pontos": diamantes,
        "curva": sample_curve(pontos, duracao, samples, estatico, chave),
        "tipos": list(EDITOR_TYPES),
    }


def graph_point_to_keyframe(
    px: float,
    py: float,
    width: float,
    height: float,
    duration: float,
    prop: str,
) -> Dict[str, float]:
    """Clique no grafico -> ``{t, v}`` (fora da area = extremo correspondente).

    Fica no nucleo, e nao no QML, porque e conta pura -- e porque a conta
    invertida da normalizacao de ``sample_curve`` precisa ser a mesma dos dois
    lados, senao o ponto nasce onde o usuario nao clicou.
    """
    largura = num(width, 0.0)
    altura = num(height, 0.0)
    dur = max(0.0, num(duration, 0.0))
    low, high = keyframe_range(prop)
    frac_y = clamp(num(py, 0.0) / altura, 0.0, 1.0) if altura > 0 else 0.0
    return {
        "t": float(Fraction(dur)*Fraction(clamp(num(px,0.0),0.0,largura))/Fraction(largura)) if largura>0 else 0.0,
        "v": clamp(high - frac_y * (high - low), low, high),
    }
