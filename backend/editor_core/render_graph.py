"""Construtor do grafo FFmpeg da timeline.

Este modulo e **puro**: nao toca disco, nao chama FFmpeg e nao depende do
resto do nucleo. Recebe descritores de clipe e devolve strings de filtro.

E o que destrava transicao e efeito: da para provar que o grafo esta certo
comparando a string gerada (`tests/test_render_graph.py`) sem renderizar nada.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .audio_automation import volume_filter
from .audio_registry import (
    AUDIO_EFFECTS,
    MAX_AUDIO_EFFECTS,
    build_audio_effect,
    normalize_audio_values,
)
from .effects_registry import EFFECTS, build_effect, normalize_effect_values
from .mask_graph import chroma_key_filters, mask_alpha_filters, intersect_alpha_filters
from .submix import (
    MASTER,
    buses_audiveis,
    normalize_submixes,
    ordem_de_mixagem,
    submix_ids,
)
from .transitions_registry import (
    TRANSITIONS as TRANSICOES,
    alignment_offset,
    normalize_transition_v2,
    xfade_filter,
)

# Item 44: o catalogo de transicoes deixou de ser uma lista fixa escrita a
# mao. Os ids vem do registro, que so aceita o que o FFmpeg deste build
# executa (e recusa carregar se alguem reintroduzir um filtro que derruba o
# processo). Nomes antigos (`fade`, `wipeleft`, ...) continuam aceitos na
# entrada -- ver `LEGADOS` no registro.
TRANSITION_TYPES: Tuple[str, ...] = tuple(TRANSICOES)

EFFECT_TYPES: Tuple[str, ...] = (
    "brightness",
    "contrast",
    "saturation",
    "blur",
    "temperature",
    "vignette",
)

# Faixas aceitas por efeito. Fora disso o FFmpeg rejeita ou o resultado
# fica inutilizavel; normalizamos antes de montar o filtro.
EFFECT_RANGES: Dict[str, Tuple[float, float]] = {
    "brightness": (-1.0, 1.0),
    "contrast": (0.0, 2.0),
    "saturation": (0.0, 3.0),
    "blur": (0.0, 8.0),
    "temperature": (-1.0, 1.0),
    "vignette": (0.0, 1.0),
}

MIN_TRANSITION_SECONDS = 0.05
MIN_CLIP_SECONDS = 0.04

# Itens 42/74: modos de mescla. A chave e o nome que a interface usa (o do
# Premiere); o valor e o nome que o FFmpeg ACEITA -- conferido no binario com
# `ffmpeg -h filter=blend`, nao deduzido. Dois modos do Premiere nao existem
# no FFmpeg com o mesmo nome e por isso mapeiam para o parente mais proximo:
#   "add" -> `addition` e "subtract" -> `subtract` (nao `subtraction`).
BLEND_MODES: Dict[str, str] = {
    "normal": "normal",
    "multiply": "multiply",
    "screen": "screen",
    "overlay": "overlay",
    "add": "addition",
    "subtract": "subtract",
    "difference": "difference",
    "lighten": "lighten",
    "darken": "darken",
    "colordodge": "dodge",
    "colorburn": "burn",
    "softlight": "softlight",
    "hardlight": "hardlight",
}
BLEND_ALIASES: Dict[str, str] = {
    "color dodge": "colordodge",
    "color-dodge": "colordodge",
    "color burn": "colorburn",
    "color-burn": "colorburn",
    "soft light": "softlight",
    "soft-light": "softlight",
    "hard light": "hardlight",
    "hard-light": "hardlight",
}


def normalize_blend_mode(raw: Any) -> str:
    """Nome canonico do modo de mescla; desconhecido/invalido vira `normal`.

    Nunca levanta: um modo errado nao pode impedir a exportacao inteira (foi
    o que um `stop_color=` inventado fez na Fase 1B).
    """
    if not isinstance(raw, str):
        return "normal"
    key = raw.strip().lower().replace("_", "")
    key = BLEND_ALIASES.get(key, key)
    key = key.replace(" ", "").replace("-", "")
    return key if key in BLEND_MODES else "normal"


def blend_filter(mode: str) -> Optional[str]:
    """Modo do FFmpeg para um modo canonico; `None` quando e `normal`."""
    canonical = normalize_blend_mode(mode)
    if canonical == "normal":
        return None
    return BLEND_MODES[canonical]


def num(value: Any, default: float = 0.0) -> float:
    """Conversao numerica tolerante: o projeto vem de JSON e pode vir sujo."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(result):
        return default
    return result


def fmt(value: float) -> str:
    return f"{num(value):.6f}"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def normalize_effects(raw: Any) -> List[Dict[str, Any]]:
    """Limpa a lista de efeitos de um clipe.

    Descarta tipos desconhecidos e valores fora de faixa. Nunca levanta:
    um efeito invalido nao pode impedir o render.

    Item 43: aceita os dois catalogos. Os seis nomes LEGADOS (`brightness`,
    `contrast`, `blur`, `temperature`, `vignette` e `saturation`) mantem o
    comportamento de sempre -- inclusive o descarte do valor neutro. Os ids do
    registro de efeitos (49) entram com `params` normalizados pela faixa de
    cada parametro do proprio registro.

    Onde os dois se cruzam -- so `saturation` -- vale o LEGADO. E o mesmo
    efeito (valor 0..3, 1.0 = neutro), e preservar o comportamento antigo e
    mais importante que unificar o nome.
    """
    if not isinstance(raw, (list, tuple)):
        return []
    result: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or "").strip().lower()
        enabled = bool(item.get("enabled", True))
        # As chaves so aparecem quando existem: o formato antigo
        # ({"type", "value"}) continua valendo para quem ja gravou projeto.
        effect_id = item.get("id")

        if kind not in EFFECT_RANGES:
            if kind not in EFFECTS:
                continue
            entry: Dict[str, Any] = {
                "type": kind,
                "params": normalize_effect_values(kind, item.get("params")),
            }
            if effect_id:
                entry["id"] = str(effect_id)[:80]
            if not enabled:
                entry["enabled"] = False
            result.append(entry)
            continue

        low, high = EFFECT_RANGES[kind]
        raw_value = item.get("value")
        if kind == "saturation" and raw_value is None and isinstance(item.get("params"), dict):
            raw_value = item["params"].get("value")
        value = clamp(num(raw_value, 0.0), low, high)
        # Item 77/79: desligado NAO e removido -- o efeito continua na pilha
        # (o usuario religa e o valor volta). So o efeito LIGADO e neutro e
        # descartado, porque ai ele nao tem efeito nenhum no pixel.
        if enabled:
            if kind in {"brightness", "temperature"} and value == 0.0:
                continue
            if kind in {"contrast", "saturation"} and value == 1.0:
                continue
            if kind in {"blur", "vignette"} and value <= 0.0:
                continue
        entry = {"type": kind, "value": round(value, 4)}
        if effect_id:
            entry["id"] = str(effect_id)[:80]
        if not enabled:
            entry["enabled"] = False
        result.append(entry)
    return result


def normalize_transition(raw: Any) -> Optional[Dict[str, Any]]:
    """Normaliza `transitionIn` de um clipe. None = sem transicao.

    Item 44: quem decide e o registro de transicoes -- este nome ficou como
    fachada para nao quebrar quem ja chamava. A saida tem SEMPRE um id do
    registro (`resolve_transition` confirma), inclusive quando a entrada e um
    nome antigo (`fade`, `wipeleft`, ...).
    """
    return normalize_transition_v2(raw)


def normalize_speed(raw: Any) -> float:
    speed = num(raw, 1.0)
    if speed <= 0:
        return 1.0
    return clamp(speed, 0.1, 16.0)


def atempo_chain(speed: float) -> str:
    """`atempo` so aceita 0.5..2.0; encadeamos para fatores fora disso."""
    speed = normalize_speed(speed)
    def tempo_factor(value: float) -> str:
        # Preserve stable integral/simple factors without rounding derived rates.
        short = fmt(value)
        return short if float(short) == value else f"{value:.17g}"

    factors: List[float] = []
    remaining = speed
    while remaining > 2.0:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    if not factors:
        return f"atempo={tempo_factor(remaining)}"
    factors.append(remaining)
    return ",".join(f"atempo={tempo_factor(factor)}" for factor in factors)


MAX_RAMP_PONTOS = 16


def normalize_speed_ramp(raw: Any, base_speed: Any = 1.0) -> List[Dict[str, float]]:
    """Normaliza o speed ramp (item 18) para uma lista ORDENADA de degraus.

    Aceita `{t, speed}` ou pares `[t, speed]`; descarta lixo; garante o
    primeiro ponto em t=0; limita a 16 pontos.
    """
    base = normalize_speed(base_speed)
    if not isinstance(raw, (list, tuple)):
        return []
    pontos: List[tuple] = []
    for item in raw:
        if isinstance(item, dict):
            t, s = item.get("t"), item.get("speed")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            t, s = item[0], item[1]
        else:
            continue
        pontos.append((max(0.0, num(t, 0.0)), clamp(num(s, base), 0.1, 16.0)))
    pontos.sort(key=lambda par: par[0])
    limpos: List[tuple] = []
    for t, s in pontos:
        if limpos and abs(t - limpos[-1][0]) < 1e-6:
            limpos[-1] = (t, s)
        else:
            limpos.append((t, s))
    if not limpos or limpos[0][0] > 1e-6:
        limpos.insert(0, (0.0, base))
    return [{"t": float(t), "speed": float(s)} for t, s in limpos[:MAX_RAMP_PONTOS]]


def speed_ramp_segments(pontos: Any, source_duration: float) -> tuple:
    """Mapeia a rampa para (T_saida, [(X0, X1, t0, speed)]).

    A rampa e por DEGRAUS sobre a SAIDA: no intervalo de saida [t_i, t_{i+1})
    a velocidade e s_i. A posicao na fonte e x(t) = soma(dt*s), inversivel em
    cada trecho -- e essa inversa que vira a expressao do `setpts`.
    """
    limpos = normalize_speed_ramp(pontos, 1.0)
    duracao = max(0.0, float(source_duration))
    if len(limpos) < 2 or duracao <= 0.0:
        velocidade = limpos[0]["speed"] if limpos else 1.0
        return (duracao / max(0.1, velocidade)), []
    segmentos: List[tuple] = []
    x = 0.0
    total = 0.0
    for i, ponto in enumerate(limpos):
        if x >= duracao - 1e-9:
            break
        t_i, s_i = float(ponto["t"]), float(ponto["speed"])
        if i + 1 < len(limpos):
            dt = max(0.0, float(limpos[i + 1]["t"]) - t_i)
            consumo = dt * s_i
            if x + consumo >= duracao:
                dt = (duracao - x) / s_i
                total = t_i + dt
                segmentos.append((x, duracao, t_i, s_i))
                x = duracao
            else:
                segmentos.append((x, x + consumo, t_i, s_i))
                x += consumo
                total = float(limpos[i + 1]["t"])
        else:
            total = t_i + (duracao - x) / s_i
            segmentos.append((x, duracao, t_i, s_i))
            x = duracao
    return max(0.0, total), segmentos


def speed_ramp_expression(segmentos: Sequence[tuple]) -> str:
    """Expressao `setpts` (entrada -> saida) da rampa, com virgulas escapadas.

    PTS mede ticks; knots e offsets medem segundos. A expressao converte a
    entrada com TB e volta a ticks no fim. Virgulas do `if` vao escapadas.
    """
    if not segmentos:
        return ""
    x0, _x1, t0, s = segmentos[-1]
    def timing(value):return format(float(value), '.17g')
    expr = f"{timing(t0)}+(PTS*TB-{timing(x0)})/{timing(s)}"
    for x0, x1, t0, s in reversed(segmentos[:-1]):
        expr = (
            f"if(lt(PTS*TB\\,{timing(x1)})\\,{timing(t0)}+(PTS*TB-{timing(x0)})/{timing(s)}\\,{expr})"
        )
    return f"({expr})/TB"


def _efeito_legado(kind: str, value: float) -> str:
    """Um dos seis efeitos antigos -> filtro FFmpeg."""
    if kind == "blur":
        # gblur nao aceita sigma 0; ja filtramos em normalize_effects.
        return f"gblur=sigma={fmt(value)}"
    if kind == "temperature":
        # Valor positivo aquece (mais vermelho, menos azul).
        # Sombras, medios e altos: so `rs`/`bs` deixava o efeito invisivel
        # em quadro de tom medio (o peso da sombra e ~0 ali) -- o slider
        # mexia e nada acontecia na tela.
        quente = fmt(value * 0.5)
        frio = fmt(-value * 0.5)
        return (
            f"colorbalance=rs={quente}:rm={quente}:rh={quente}"
            f":bs={frio}:bm={frio}:bh={frio}"
        )
    if kind == "vignette":
        angle = fmt(clamp(value, 0.0, 1.0) * (math.pi / 4))
        return f"vignette=angle={angle}"
    return ""


def effects_filter(effects: Sequence[Dict[str, Any]]) -> str:
    """Converte efeitos em filtros FFmpeg, NA ORDEM da pilha.

    brightness/contrast/saturation consecutivos viram um unico `eq` (um filtro
    so e mais rapido e evita perda de qualidade por recodificacao
    intermediaria). **So consecutivos**: antes o `eq` era sempre montado na
    frente, o que trocava a ordem da pilha -- com [blur, brightness] o brilho
    era aplicado ANTES do blur, ao contrario do que o usuario montou. Com
    efeitos que nao comutam (pixelate com gblur, rotate com zoom) isso da
    imagem diferente, nao so filtro diferente.

    Item 43: qualquer id do registro de efeitos entra pelo `build_effect`.
    """
    pedacos: List[str] = []
    eq_parts: List[str] = []

    def fecha_eq() -> None:
        if eq_parts:
            pedacos.append("eq=" + ":".join(eq_parts))
            eq_parts.clear()

    for effect in effects:
        # Item 77/79: desligado continua no modelo, mas nao entra no grafo.
        if effect.get("enabled") is False:
            continue
        kind = str(effect.get("type") or "")
        if kind in ("brightness", "contrast", "saturation"):
            eq_parts.append(f"{kind}={fmt(num(effect.get('value'), 0.0))}")
            continue
        fecha_eq()
        if kind in EFFECT_RANGES:
            filtro = _efeito_legado(kind, num(effect.get("value"), 0.0))
        elif kind in EFFECTS:
            filtro = build_effect(kind, effect.get("params"))
        else:
            continue
        if filtro:
            pedacos.append(filtro)
    fecha_eq()
    return ",".join(pedacos)


def clip_output_duration(clip: Dict[str, Any]) -> float:
    """Duracao do clipe na timeline, ja descontada a velocidade.

    Item 18: um congelamento (freeze) segura um quadro por toda a duracao --
    a velocidade nao encurta nada.
    """
    duration = max(0.0, num(clip.get("duration"), 0.0))
    if clip.get("freeze"):
        return duration
    rampa = normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
    if len(rampa) >= 2:
        total, _segmentos = speed_ramp_segments(rampa, duration)
        if total > 0.0:
            return total
    return duration / normalize_speed(clip.get("speed"))


# Gaps (espacos vazios) na trilha principal. A trilha de video aceita clipes
# separados -- era sequencial antes, e o `timelineStart` era reescrito; agora
# a posicao e do usuario e o vazio entre dois clipes e tempo real, preenchido
# com preto na renderizacao.
GAP_TOLERANCE = 0.02


def clip_positions(specs: Sequence[Dict[str, Any]]) -> List[float]:
    """Inicio de cada clipe na timeline, em segundos.

    Sem `timelineStart` nos descritores, cai no comportamento historico
    (encostado, um depois do outro) -- e o que mantem os testes antigos e
    qualquer chamador que nao passe posicao funcionando igual.
    """
    if specs and all(spec.get("timelineStart") is not None for spec in specs):
        # A composed source may start before its visible zero. Keep that
        # prefix through clip processing, then crop on the composition clock.
        return [num(spec.get("timelineStart"), 0.0) for spec in specs]
    positions: List[float] = []
    cursor = 0.0
    for spec in specs:
        positions.append(cursor)
        cursor += clip_output_duration(spec)
    return positions


def gap_before(specs: Sequence[Dict[str, Any]]) -> List[float]:
    """Vazio antes de cada clipe (0.0 no primeiro)."""
    if not specs:
        return []
    positions = clip_positions(specs)
    gaps: List[float] = [0.0]
    for index in range(1, len(specs)):
        previous_end = positions[index - 1] + clip_output_duration(specs[index - 1])
        gaps.append(max(0.0, positions[index] - previous_end))
    return gaps


def continuity_runs(clips: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Fragmentos contiguos de um split que compartilham uma transicao.

    A ordem cronologica pode intercalar o outro lado do xfade. A identidade
    da fonte logica conserva as duas metades como entrada independente;
    mover uma metade, criar um vazio ou trocar de faixa interrompe o trecho.
    """
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    result: List[List[Dict[str, Any]]] = []
    for clip in clips:
        span = str(clip.get("renderSpanId") or "")
        if not span or clip.get("track") != "video":
            result.append([clip])
        else:
            grouped.setdefault((str(clip.get("trackId") or clip.get("track")), span), []).append(clip)
    for group in grouped.values():
        ordered = sorted(group, key=lambda c: (num(c.get("timelineStart"), 0), int(c.get("order") or 0), str(c.get("clipId") or "")))
        run: List[Dict[str, Any]] = []
        for clip in ordered:
            if run and (abs(num(clip.get("timelineStart"), 0)-num(run[-1].get("timelineStart"), 0)
                            -clip_output_duration(run[-1])) > 1e-6 or clip.get("transitionIn")):
                result.append(run)
                run = []
            run.append(clip)
        result.append(run)
    return sorted(result, key=lambda run: (num(run[0].get("timelineStart"), 0), int(run[0].get("order") or 0), str(run[0].get("clipId") or "")))


def transition_durations(specs: Sequence[Dict[str, Any]]) -> List[float]:
    """Duracao efetiva da transicao de entrada de cada clipe.

    A transicao so pode durar o que couber: nunca mais que a menor das duas
    metades envolvidas. O primeiro clipe nunca tem transicao de entrada, e
    **dois clipes separados por um vazio nao tem transicao** -- `xfade` entre
    eles misturaria a imagem atravessando um buraco preto que o usuario
    pediu.
    """
    gaps = gap_before(specs)
    result: List[float] = []
    for index, spec in enumerate(specs):
        if index == 0 or gaps[index] > GAP_TOLERANCE:
            result.append(0.0)
            continue
        transition = normalize_transition(spec.get("transitionIn"))
        if not transition:
            result.append(0.0)
            continue
        previous = max(0.0, clip_output_duration(specs[index - 1]))
        current = max(0.0, clip_output_duration(spec))
        limit = max(0.0, min(previous, current) - MIN_TRANSITION_SECONDS)
        if limit <= 0:
            result.append(0.0)
            continue
        result.append(round(min(transition["duration"], limit), 6))
    return result


def transition_consumed_durations(specs: Sequence[Dict[str, Any]]) -> List[float]:
    """Quanto o xfade encurta: fim inteiro, centro metade, inicio zero."""
    durations = transition_durations(specs)
    return [duration * {"end": 1.0, "center": .5, "start": 0.0}.get(
        (normalize_transition(spec.get("transitionIn")) or {}).get("alignment", "end"), 1.0)
        for spec, duration in zip(specs, durations, strict=True)]


def transition_chain_ranges(specs):
    """Consecutive clips joined by a transition (or a composed cut) form one chain.

    `transitionClock='composed'` means this clip's start already lives on the
    composed clock of the previous chain: its earlier frames occlude that
    chain's tail. Removing the live transition turns the fade into a hard cut,
    but must not turn the occluded tail back into independent free-overlap
    material -- otherwise the transport clock grows back the tail we cut.
    """
    if not specs:return []
    transitions=transition_durations(specs)
    gaps=gap_before(specs)
    composed={i for i,spec in enumerate(specs) if spec.get('transitionClock')=='composed'}
    cuts=[0]+[i for i in range(1,len(specs))
              if transitions[i]<=0 and (i not in composed or gaps[i] > GAP_TOLERANCE)]+[len(specs)]
    return list(zip(cuts[:-1],cuts[1:],strict=True))


def chronological_chains(specs):
    """Place independent transition chains on their shared composed clock."""
    points=timeline_time_map(specs);positions=clip_positions(specs);result=[]
    for begin,end in transition_chain_ranges(specs):
        joins,finish=_linear_clip_chain_timing(specs[begin:end])
        start=to_output_time(positions[begin],points)
        duration=finish-positions[begin]
        result.append(dict(begin=begin,end=end,start=start,duration=duration,joins=joins))
    return result


def has_free_overlap(specs: Sequence[Dict[str, Any]]) -> bool:
    """Independent chronological chains may overlap; their internal fades remain intact."""
    if not specs or any(s.get('timelineStart') is None for s in specs):return False
    end=-1.0
    for chain in sorted(chronological_chains(specs),key=lambda c:c['start']):
        if chain['start'] < end-1e-6:return True
        end=max(end,chain['start']+chain['duration'])
    return False


def clip_chain_timing(specs: Sequence[Dict[str, Any]]) -> Tuple[List[Tuple[float, float]], float]:
    """Share the same chain placement for pictures, audio and composition views."""
    if not specs:return [],0.0
    if not has_free_overlap(specs):return _linear_clip_chain_timing(specs)
    base=clip_positions(specs)[0];joins=[(0.0,0.0)]*len(specs);finish=0.0
    for chain in chronological_chains(specs):
        finish=max(finish,chain['start']+chain['duration'])
        for index,(start,end) in enumerate(chain['joins'],chain['begin']):
            joins[index]=(chain['start']-base+start,chain['start']-base+end)
    return joins,finish


def _linear_clip_chain_timing(specs):
    """Original contiguous concat/transition timing, without free layering."""
    if not specs:return [],0.0
    positions, gaps = clip_positions(specs), gap_before(specs)
    transitions = transition_durations(specs)
    consumed = transition_consumed_durations(specs)
    durations = [clip_output_duration(s)+(gaps[i+1] if i+1 < len(specs) else 0.0)
                 for i, s in enumerate(specs)]
    elapsed, shift = durations[0], 0.0
    joins = [(0.0, 0.0)]
    for i in range(1, len(specs)):
        transition = normalize_transition(specs[i].get("transitionIn"))
        if specs[i].get("transitionClock") == "composed":
            offset = max(0.0, positions[i]-positions[0]-shift)
        else:
            offset = alignment_offset(elapsed, transitions[i], transition["alignment"]) if transitions[i] and transition else elapsed
            shift += consumed[i]
        joins.append((offset, offset+transitions[i]))
        elapsed = offset+durations[i]
    return joins, positions[0]+elapsed


def _chroma_key_chain(raw: Any) -> List[str]:
    """Filtros de chroma key SEM os rotulos de entrada/saida.

    `chroma_key_filters` monta um grafo completo (com `[0]` e `[saida]`),
    o que nao serve no meio de uma cadeia de clipe. Aqui a mesma
    sequencia volta sem as pontas, para entrar no `pieces`.
    """
    montado = chroma_key_filters(raw, video_label="", out_label="")
    limpos: List[str] = []
    for item in montado:
        corpo = item
        if corpo.startswith("["):
            corpo = corpo.split("]", 1)[1]
        if corpo.endswith("]"):
            corpo = corpo.rsplit("[", 1)[0]
        limpos.append(corpo)
    return limpos


def _duracao_com_vazio(
    spec: Dict[str, Any], gaps: Sequence[float], index: int
) -> float:
    """Duracao do clipe JA com o preto do vazio que vem depois.

    A mascara tem fonte propria e precisa durar o que o clipe ocupa no
    quadro final -- senao o `alphamerge` fica sem par no fim.
    """
    total = clip_output_duration(spec)
    if index + 1 < len(gaps):
        total += max(0.0, num(gaps[index + 1], 0.0))
    return max(0.04, total)


def build_video_graph(
    specs: Sequence[Dict[str, Any]],
    width: int,
    height: int,
    fps: float,
    *,
    upscale: bool = False,
    prefix: str = "v",
    preserve_alpha: bool = False,
    working_pix_fmt: Optional[str] = None,
) -> Tuple[List[str], str, float]:
    """Monta o grafo de video da trilha principal.

    `prefix` existe porque `build_video_track_layers` chama esta funcao UMA VEZ
    POR FAIXA: sem prefixo, a segunda faixa geraria de novo os rotulos `v0`,
    `v1`, ... e o grafo sairia com rotulos DUPLICADOS (a Faixa 2 reaproveitava
    o clipe da Faixa 1). Quem chama com uma faixa so nao precisa passar nada.

    `specs` e uma lista de descritores, em ordem de exibicao:
        {"input": 0, "kind": "video"|"image", "sourceStart": 1.0,
         "duration": 5.0, "speed": 1.0, "effects": [...],
         "transitionIn": {"type": "fade", "duration": 0.6}}

    Devolve (filtros, rotulo_de_saida, duracao_total).
    A duracao ja desconta as transicoes -- ela alimenta a barra de progresso
    e o alinhamento do audio; se ficar errada o audio sai fora de sincronia.

    `upscale` troca o reescalonador: com ele, Lanczos + uma nitidez leve
    (ampliar 1080p -> 4K no bicubic padrao do FFmpeg deixa a imagem
    visivelmente borrada). Sem ele o comportamento e o historico.
    """
    if not specs:
        raise ValueError("build_video_graph precisa de ao menos um clipe.")

    width = max(2, int(width))
    height = max(2, int(height))
    fps = max(1.0, num(fps, 30.0))
    high_bd = working_pix_fmt == "yuv420p10le"

    if has_free_overlap(specs):
        total=max(c['start']+c['duration'] for c in chronological_chains(specs))
        filters=[]
        label=_build_single_track_layer(
            specs,width,height,fps,upscale,prefix+'free',timeline_time_map(specs),total,filters,
            working_pix_fmt=working_pix_fmt,
        )
        assert label is not None
        # Keep the composed RGB/alpha precision until the final output matrix.
        # Subsampling here would quantize the fade once before color conversion.
        return filters,label,round(total,6)

    filters: List[str] = []
    labels: List[str] = []
    gaps = gap_before(specs)
    for index, spec in enumerate(specs):
        from .video_sampling import sampling_window
        sample_window = sampling_window(spec)
        timing, sample_lower = sample_window.render_span() if sample_window else (spec, 0.0)
        reverse_expanded = bool(sample_window and sample_window.timing.get('reverse')
            and str(spec.get('kind') or 'video').lower() != 'image'
            and not sample_window.timing.get('freeze') and (sample_window.start < 0 or sample_window.end > sample_window.total))
        if reverse_expanded:
            timing, sample_lower = sample_window.timing, 0.0
        bounded_sampling = bool(sample_window and (reverse_expanded or abs(sample_window.rate-1.0)>1e-12
                                                   or abs(sample_window.offset)>1e-12))
        sample_clock_offset = sample_window.offset+sample_lower/sample_window.rate if sample_window else 0.0
        input_anchor = spec.get('samplingInputAnchor') if sample_window else None
        if input_anchor is not None and not math.isfinite(float(input_anchor)):
            raise ValueError('Origem observada de PTS invalida.')
        reset_pts = f'PTS-({float(input_anchor):.17g})/TB' if input_anchor is not None else 'PTS-STARTPTS'
        if reverse_expanded:
            reset_pts = 'PTS'
        sample_offset = 0.0
        kind = str(spec.get("kind") or "video").strip().lower()
        source_start = max(0.0, num(timing.get("sourceStart"), 0.0))
        duration = max(MIN_CLIP_SECONDS, num(timing.get("duration"), 0.0))
        trim_duration = duration
        leading_source_gap = 0.0
        if sample_window and not timing.get('freeze'):
            virtual_start = num(timing.get('sourceStart'), 0.0)
            virtual_end = virtual_start+duration
            physical_end = min(virtual_end, num(spec.get('sourceLimit'), virtual_end))
            trim_duration = physical_end-source_start
            if trim_duration <= 0:
                raise ValueError('A janela de amostragem nao cruza a fonte fisica.')
            leading_source_gap = (max(0.0, virtual_end-physical_end) if timing.get('reverse')
                                  else max(0.0, -virtual_start))
        speed = normalize_speed(timing.get("speed"))
        label = f"{prefix}{index}"
        input_index = int(num(spec.get("input"), index))
        input_label = str(spec.get('inputLabel') or f'{input_index}:v')
        from .mask_tracking import active as tracking_active, alpha_filter
        tracked_source=None
        if tracking_active(spec.get('maskTracking')):
            tracked_source=f'{prefix}trackraw{index}'
            image_source=f'{prefix}trackimage{index}'
            filters.append(f'[{input_label}]split=2[{image_source}][{tracked_source}]')
            input_label=image_source
        # Item 18: time remapping.
        reverse = bool(timing.get("reverse")) and kind != "image"
        freeze = bool(timing.get("freeze")) and kind != "image"
        rampa = normalize_speed_ramp(timing.get("speedRamp"), speed)
        usar_rampa = len(rampa) >= 2 and not freeze and kind != "image"

        pieces: List[str] = []
        if spec.get("motionStabilization"):
            from .motion_analysis import filter_chain
            # Interpret original HDR precision before the 8-bit motion sampler.
            if spec.get("inputColorAlpha") and spec.get("inputColorFilters"):
                from .color_pipeline import apply_source_color_graph
                input_label = apply_source_color_graph(
                    filters, input_label, spec["inputColorFilters"],
                    f"{prefix}color{index}", f"{prefix}cm{index}",
                    alpha=True, high_bit_depth=high_bd, source_rgb=bool(spec.get("inputColorRgb")),
                )
            else:
                pieces.extend(spec.get("inputColorFilters") or [])
            pieces.extend(filter_chain(spec["motionStabilization"]))
        if spec.get("autoReframe"):
            from .auto_reframe import crop_filter
            pieces.append(crop_filter(spec["autoReframe"], spec.get("reframeClockOffset", 0)))
        if reverse_expanded:
            from .reverse_sampling import expanded_reverse_input
            first_pts = spec.get('samplingReverseFirstPts')
            if first_pts is None or not math.isfinite(float(first_pts)):
                raise ValueError('A expansão reversa exige PTS original observado.')
            if pieces:
                prepared = f'{prefix}reverseprep{index}'
                filters.append(f'[{input_label}]'+','.join(pieces)+f'[{prepared}]')
                input_label = prepared; pieces = []
            clock_filters,input_label = expanded_reverse_input(sample_window,first_pts,
                num(spec.get('sourceLimit'),source_start+duration),input_label,f'{prefix}reverse{index}')
            filters.extend(clock_filters)
            leading_source_gap = 0.0
        elif kind == "image":
            pieces.append(f"trim=duration={fmt(duration)}")
        elif freeze:
            # Segura o primeiro quadro (sourceStart) por toda a duracao.
            pieces.append(f"trim=start={fmt(source_start)}")
            pieces.append("trim=end_frame=1")
        else:
            pieces.append(f"trim=start={fmt(source_start)}:duration={fmt(trim_duration)}")
        if reverse and not freeze and not reverse_expanded:
            # A rampa e definida no tempo de SAIDA: primeiro inverter a fonte,
            # depois consumi-la nas velocidades, como split/trim fazem.
            pieces.append("reverse")
        if not freeze and (usar_rampa or abs(speed - 1.0) > 1e-12 or leading_source_gap or input_anchor is not None):
            # A fonte composta pode ter TB=1/FPS. Frações de quadro no
            # retiming precisam de precisão antes da reamostragem por fps.
            pieces.append("settb=AVTB")
        # setpts unico: reseta a origem e aplica a velocidade de uma vez.
        if freeze:
            pieces.append("setpts=PTS-STARTPTS")
            # Pad ANTES de fps: fontes mais lentas/rapidas nao podem criar
            # varios quadros iniciais nem alterar a duracao do congelamento.
            pieces.append(f"tpad=stop_mode=clone:stop_duration={fmt(duration)}")
        elif usar_rampa:
            _total_ramp, segmentos_ramp = speed_ramp_segments(rampa, duration)
            expressao_ramp = speed_ramp_expression(segmentos_ramp)
            pieces.append(f"setpts={reset_pts}")
            if leading_source_gap and input_anchor is None:
                pieces.append(f'setpts=PTS+{leading_source_gap:.17g}/TB')
            if expressao_ramp:
                pieces.append(f"setpts={expressao_ramp}")
        elif abs(speed - 1.0) > 1e-12 or leading_source_gap or input_anchor is not None or reverse_expanded:
            gap = f'+{leading_source_gap:.17g}/TB' if leading_source_gap and input_anchor is None else ''
            pieces.append(f"setpts=({reset_pts}{gap})/{speed:.17g}")
        else:
            pieces.append("setpts=PTS-STARTPTS")
        if sample_window and (abs(sample_window.rate-1.0) > 1e-12 or abs(sample_clock_offset)>1e-12):
            pieces.extend(['settb=AVTB',f'setpts=PTS/{sample_window.rate:.17g}+({sample_clock_offset:.17g})/TB'])
        # Interpret original precision before interpolation/effects can force
        # an 8-bit working format.
        if not spec.get('motionStabilization'):
            if spec.get('inputColorAlpha') and spec.get('inputColorFilters'):
                from .color_pipeline import apply_source_color_graph
                if pieces:
                    pre_label = f"{prefix}precolor{index}"
                    filters.append(f"[{input_label}]" + ",".join(pieces) + f"[{pre_label}]")
                    input_label = pre_label
                    pieces = []
                input_label = apply_source_color_graph(
                    filters, input_label, spec['inputColorFilters'],
                    f"{prefix}color{index}", f"{prefix}cm{index}",
                    alpha=True, high_bit_depth=high_bd, source_rgb=bool(spec.get('inputColorRgb')),
                )
            else:
                pieces.extend(spec.get('inputColorFilters') or [])
        # Item 19: camera lenta com interpolacao de quadros. So faz sentido
        # reduzindo (speed < 1); acelerando, o `sampling` ja descarta quadros.
        interpolacao = str(spec.get("timeInterpolation") or "sampling").strip().lower()
        if (
            not freeze
            and not usar_rampa
            and kind != "image"
            and speed*(sample_window.rate if sample_window else 1.0) < 1.0
            and abs(speed*(sample_window.rate if sample_window else 1.0) - 1.0) > 1e-6
            and interpolacao in ("blending", "optical_flow", "ai")
        ):
            if tracking_active(spec.get('maskTracking')) or spec.get('_trackingMatte'):
                # Both branches must estimate motion from identical 4:4:4
                # luma codes; automatic YUV vs YUVA negotiation can differ.
                pieces.append('format=yuva444p')
            if interpolacao == "blending":
                pieces.append(f"minterpolate=fps={fmt(fps)}:mi_mode=blend")
            else:
                # optical_flow e ai usam o mci do FFmpeg (nao ha IA embarcada).
                pieces.append(
                    f"minterpolate=fps={fmt(fps)}:mi_mode=mci:mc_mode=aobmc:"
                    "me_mode=bidir:vsbmc=1"
                )
        effect_chain = effects_filter(normalize_effects(spec.get("effects")))
        if effect_chain:
            pieces.append(effect_chain)
        # Item 40: chroma key. O alfa tem de nascer no FIM da cadeia -- o
        # `format=yuv420p` que fecha o clipe apaga o alfa criado antes
        # dele, e a chave sumia sem erro nenhum (medido: fundo com alfa
        # 255 depois da chave).
        chave = spec.get("chromaKey")
        chave_ativa = isinstance(chave, dict) and chave.get("enabled", True)
        # Item 37: mascara. Vira um RAMO a parte (ela tem fonte propria) e
        # o clipe e recortado com `alphamerge` no fim da cadeia.
        mascara = spec.get("mask")
        tem_mascara = isinstance(mascara, dict) and mascara.get("enabled", True)
        # force_original_aspect_ratio=decrease amplia quando a fonte e menor
        # que o quadro (upscale) e reduz quando e maior -- e por isso que
        # escolher QHD/4K sobre um clipe 1080p ja enlarguece o video; o
        # `pad` depois so completa as barras.
        # Itens 338/339: `fillFrame` troca o "set to frame size" (barras) pelo
        # "scale to frame size" (preenche e apara o excesso).
        native_pixels=bool(spec.get('nativeProgramSource') and spec.get('composedSource') and not spec.get('fillFrame'))
        if native_pixels:
            pass  # Captured lane is already rendered at this exact output geometry.
        elif bool(spec.get("fillFrame")):
            pieces.append(
                f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase"
                if upscale
                else f"scale={width}:{height}:force_original_aspect_ratio=increase"
            )
            pieces.append(f"crop={width}:{height}")
        else:
            pieces.append(
                f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=decrease"
                if upscale
                else f"scale={width}:{height}:force_original_aspect_ratio=decrease"
            )
            pieces.append(
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:"
                + ("black@0" if (spec.get("_trackingMatte") or spec.get("inputColorAlpha")) else "black")
            )
        if upscale and not native_pixels:
            # Nitidez leve e uniforme: sem ela o Lanczos ampliado parece
            # "derretido" em cenas com muito detalhe.
            pieces.append("unsharp=5:5:0.6:5:5:0.0")
        pieces.append("setsar=1")
        sample_origin = 0
        if sample_window:
            first, last, sample_offset = sample_window.frame_bounds(fps)
            if bounded_sampling and last is None:
                last = max(first, math.ceil((sample_window.offset+sample_window.end/sample_window.rate)*fps-1e-7))
            sample_origin = min(0, first)
        fps_start = (f':start_time={sample_origin/fps:.17g}' if sample_origin < 0 else
                     ':start_time=0' if sample_window and (abs(sample_window.offset)>1e-12 or leading_source_gap) else '')
        pieces.append(f"fps={fmt(fps)}"+fps_start+(':eof_action=pass' if bounded_sampling else ''))
        if bounded_sampling:
            # A retimed window needs its finite frame quota, even when fps
            # rounds the last decoder timestamp down at EOF.
            pieces.append(f'tpad=stop_mode=clone:stop={max(1,last-first)}')
        if sample_window:
            # FFmpeg trim ordinals are local to the fps stream, whose first
            # timestamp may now be a negative global sampling ordinal.
            pieces.append(f'trim=start_frame={first-sample_origin}'+(f':end_frame={last-sample_origin}' if last is not None else ''))
            pieces.append('setpts=PTS-STARTPTS')
        if freeze:
            pieces.append(f"trim=duration={fmt(duration)}")
        # Vazio depois deste clipe: `tpad` estende o clipe com preto pelo
        # tempo exato do buraco. E o que faz o vazio ser TEMPO REAL em vez de
        # um `concat` que encostaria os dois clipes e apagaria a edicao.
        gap_after = gaps[index + 1] if index + 1 < len(specs) else 0.0
        if gap_after > GAP_TOLERANCE:
            # `tpad` chama de `color` o preenchimento -- nao existe
            # `stop_color`. Com o nome errado o FFmpeg recusa o filtro inteiro
            # ("Error applying option 'stop_color' to filter 'tpad'") e a
            # exportacao falha, o que so aparece quando existe um vazio.
            pieces.append(f"tpad=stop_mode=add:stop_duration={fmt(gap_after)}:color=black")
        if spec.get('nativeProgramSource') and spec.get('composedSource') and not preserve_alpha:
            pieces.append('null')  # Complete opaque Program pixels are already in the working format.
        else:
            alpha_fmt = "yuva444p10le" if high_bd else "rgba"
            opaque_fmt = working_pix_fmt or "yuv420p"
            pieces.append(
                f"format={alpha_fmt}"
                if (preserve_alpha or spec.get('composedSource') or spec.get('inputColorAlpha'))
                else f"format={opaque_fmt}"
            )
        if chave_ativa:
            pieces[-1] = "format=rgba"
            pieces.extend(_chroma_key_chain(chave))
        if tem_mascara:
            # O ramo da mascara precisa do tamanho do quadro e de um
            # rotulo proprio por clipe: dois clipes com mascara no mesmo
            # grafo repetiriam `[mb]` e o FFmpeg recusaria tudo.
            # Keep keyed/native alpha and intersect it with the mask.
            rotulo_mascara = f"{prefix}mk{index}"
            pieces[-1] = "format=rgba"
            filters.extend(
                mask_alpha_filters(
                    mascara,
                    width,
                    height,
                    prefix=rotulo_mascara,
                    out_label=f"[{rotulo_mascara}o]",
                    duration=_duracao_com_vazio(spec, gaps, index),
                )
            )
            filters.append(
                f"[{input_label}]" + ",".join(pieces) + f"[{prefix}cx{index}]"
            )
            filters.extend(intersect_alpha_filters(f'[{prefix}cx{index}]', f'[{rotulo_mascara}o]',
                prefix=f'{prefix}ma{index}',out_label=f'[{label}]'))
        else:
            filters.append(f"[{input_label}]" + ",".join(pieces) + f"[{label}]")
        if tracked_source is not None:
            mask_input=f'{prefix}trackalpha{index}'
            matte_input=','.join([*(spec.get('inputColorFilters') or []),alpha_filter(spec['maskTracking'],preserve_rgb=True)])
            filters.append(f'[{tracked_source}]'+matte_input+f'[{mask_input}]')
            # Same source PTS/trim/reverse/ramp/freeze/fitting and stabilization.
            # RGB effects must not darken, erase or color the tracking matte.
            mask_spec=dict(spec,inputLabel=mask_input,maskTracking=None,mask=None,chromaKey=None,
                effects=[],inputColorFilters=[],warp=None,visualTransform=None,keyframes=None,
                timelineStart=0,_trackingMatte=True)
            parts,mask_label,_=build_video_graph([mask_spec],width,height,fps,prefix=f'{prefix}track{index}_',preserve_alpha=True)
            filters.extend(parts)
            alpha_label=f'{prefix}trackgray{index}'
            filters.append(f'[{mask_label}]alphaextract[{alpha_label}]')
            tracked_label=f'{label}_tracked'
            filters.extend(intersect_alpha_filters(f'[{label}]',f'[{alpha_label}]',prefix=f'{prefix}trackmerge{index}',out_label=f'[{tracked_label}]'))
            label=tracked_label
        from .mesh_warp import active as active_warp, filters as warp_filters
        if active_warp(spec.get('warp')):
            warped=f'{label}_warped'
            filters.extend(warp_filters(f'[{label}]',spec['warp'],f'[{warped}]'))
            label=warped
        transform=spec.get('visualTransform')
        from .keyframes import KEYFRAME_PROPS, normalize_keyframes
        curves=normalize_keyframes(spec.get('keyframes'))
        animated=any(curves.get(p) for p in KEYFRAME_PROPS)
        if (isinstance(transform,dict) or animated) and (transform or {}).get('enabled',True):
            transformed=f'{label}_transformed'
            if animated:
                from .frame_animation import animated_transform_filters
                filters.extend(animated_transform_filters(f'[{label}]',transform,curves,width,height,
                    out=f'[{transformed}]',time_offset=sample_offset))
            else:
                from .visual_transform import transform_filters
                filters.extend(transform_filters(f'[{label}]',transform,width,height,fps,
                    _duracao_com_vazio(spec,gaps,index),prefix=f'{prefix}tr{index}_',out=f'[{transformed}]'))
            label=transformed
        labels.append(label)

    transitions = transition_durations(specs)
    # A duracao que o `concat` enxerga inclui o preto do vazio: o clipe saiu
    # do filtro mais longo de proposito.
    durations = [clip_output_duration(spec) for spec in specs]
    for index in range(len(durations) - 1):
        durations[index] += gaps[index + 1]

    def with_leading_gap(label: str, total: float) -> Tuple[List[str], str, float]:
        # Um trim normal da primeira borda deixa vazio ANTES do primeiro
        # clipe. Nao o inserir na fonte: efeito/mascara/congelamento devem
        # continuar agindo apenas sobre o clipe, nao sobre o preto inicial.
        leading = clip_positions(specs)[0]
        if leading < -1e-12:
            cropped = f"{prefix}origin"
            filters.append(f"[{label}]trim=start={-leading:.17g},setpts=PTS-STARTPTS[{cropped}]")
            return filters, cropped, round(max(0.0,total+leading),6)
        if leading <= 1e-6:
            return filters, label, round(total, 6)
        gap_label, joined_label = f"{prefix}leading", f"{prefix}origin"
        gap_fmt = (
            f",format={'yuva444p10le' if (preserve_alpha or specs[0].get('composedSource') or specs[0].get('inputColorAlpha')) else 'yuv420p10le'}"
            if high_bd
            else ""
        )
        filters.append(f"color=c=black:s={width}x{height}:r={fmt(fps)}{gap_fmt},"
                       f"trim=duration={fmt(leading)},setpts=PTS-STARTPTS,setsar=1[{gap_label}]")
        filters.append(f"[{gap_label}][{label}]concat=n=2:v=1:a=0[{joined_label}]")
        return filters, joined_label, round(leading+total, 6)

    if len(labels) == 1:
        return with_leading_gap(labels[0], durations[0])

    if not any(value > 0 for value in transitions) and not any(s.get("transitionClock") == "composed" for s in specs[1:]):
        joined = "".join(f"[{label}]" for label in labels)
        filters.append(f"{joined}concat=n={len(labels)}:v=1:a=0[vbase]")
        return with_leading_gap("vbase", sum(durations))

    previous_label = labels[0]
    elapsed = durations[0]
    joins, _ = clip_chain_timing(specs)
    # O `xfade` exige o mesmo timebase nos dois lados. Cada clipe sai do
    # filtro `fps` com timebase 1/fps, mas a saida do proprio xfade volta
    # para 1/1000000: sem renormalizar, o SEGUNDO xfade da cadeia morre com
    # "First input link main timebase do not match the corresponding second
    # input link xfade timebase".
    rounded = round(fps)
    denominator = str(int(rounded)) if abs(fps - rounded) < 1e-6 else fmt(fps)
    time_base = f"settb=1/{denominator}"
    for index in range(1, len(labels)):
        bruto = normalize_transition(specs[index].get("transitionIn"))
        duration = transitions[index]
        out_label = f"vx{index}"
        if duration > 0 and bruto:
            # Onde a transicao cai em relacao ao corte: `end` (tudo antes),
            # `center` (metade de cada lado) ou `start` (tudo depois).
            offset, left_end = joins[index]
            esquerda = previous_label
            extra = max(0.0, left_end-elapsed)
            if extra > 1e-6:
                # Centro/inicio ou uma emenda composta podem ultrapassar o
                # fim da imagem esquerda. Segurar seu ultimo quadro somente
                # pelo handle necessario evita EOF no meio da transicao.
                clonado = f"{out_label}pre"
                filters.append(
                    f"[{previous_label}]tpad=stop_mode=clone:"
                    f"stop_duration={fmt(extra)}[{clonado}]"
                )
                esquerda = clonado
            filtro = xfade_filter(bruto, duration=duration, offset=offset, fps=fps)
            filters.append(
                f"[{esquerda}][{labels[index]}]{filtro},{time_base}[{out_label}]"
            )
            # A saida do xfade termina onde o clipe que entra termina, contado
            # a partir do offset -- que muda com o alinhamento.
            elapsed = offset + durations[index]
        else:
            offset, _ = joins[index]
            if offset < elapsed-1e-6:
                trimmed = f"{out_label}cut"
                filters.append(f"[{previous_label}]trim=duration={fmt(offset)},setpts=PTS-STARTPTS[{trimmed}]")
                previous_label = trimmed
            filters.append(
                f"[{previous_label}][{labels[index]}]concat=n=2:v=1:a=0,{time_base}[{out_label}]"
            )
            elapsed = offset + durations[index]
        previous_label = out_label

    return with_leading_gap(previous_label, elapsed)


def build_video_track_layers(
    track_specs: Sequence[Sequence[Dict[str, Any]]],
    width: int,
    height: int,
    fps: float,
    time_points: Sequence[Tuple[float, float]],
    *,
    upscale: bool = False,
    blend_modes: Sequence[str] = (),
    matte_specs: Sequence[Any] = (),
    working_pix_fmt: Optional[str] = None,
) -> Tuple[List[str], str, float]:
    """Empilha varias faixas de video como camadas RGBA (Fase 1B).

    `track_specs` e uma lista de faixas; a faixa 0 e a base (mais ao fundo) e
    cada faixa seguinte e sobreposta por cima, na ordem. Cada descritor de
    clipe usa o mesmo formato de `build_video_graph` (com `timelineStart`).

    Cada faixa vira um stream RGBA de duracao total: opaco onde ha clipe e
    transparente no vazio -- entao onde a faixa de cima tem um buraco a de
    baixo aparece. Transicoes DENTRO de uma faixa (xfade entre clipes sem
    vazio entre eles) sao preservadas; transicoes ENTRE faixas nao estao
    neste escopo.

    `time_points` mapeia tempo da timeline -> tempo de saida (ja descontadas
    as transicoes da faixa base) e vem de `timeline_time_map`.
    """
    if not track_specs or not any(track_specs):
        raise ValueError("build_video_track_layers precisa de ao menos uma faixa com clipe.")
    if len(blend_modes) < len(track_specs):
        blend_modes = list(blend_modes) + ["normal"] * (len(track_specs) - len(blend_modes))
    width = max(2, int(width))
    height = max(2, int(height))
    fps = max(1.0, num(fps, 30.0))

    total = 0.0
    for specs in track_specs:
        if has_free_overlap(specs):
            total=max(total,max(c['start']+c['duration'] for c in chronological_chains(specs)))
            continue
        for spec in specs:
            start = to_output_time(num(spec.get("timelineStart"), 0.0), time_points)
            total = max(total, start + clip_output_duration(spec))
    if total <= MIN_CLIP_SECONDS:
        raise ValueError("build_video_track_layers: timeline sem duracao.")

    filters: List[str] = []
    high_bd = working_pix_fmt == "yuv420p10le"
    base_label = "vstack"
    # Tela transparente de duracao total: o fundo do projeto e preto, entao o
    # que nenhuma faixa cobre vira preto so no encode final (format=yuv420p/10le).
    if high_bd:
        filters.append(
            f"color=c=black@0.0:s={width}x{height}:r={fmt(fps)},format=yuva444p10le,"
            f"trim=duration={fmt(total)},setpts=PTS-STARTPTS[{base_label}]"
        )
    else:
        filters.append(
            f"color=c=black:s={width}x{height}:r={fmt(fps)},format=rgba,"
            f"colorchannelmixer=aa=0,trim=duration={fmt(total)},setpts=PTS-STARTPTS[{base_label}]"
        )
    current = base_label
    matte_layers = None
    if any(matte_specs):
        from .track_mattes import prepare_layers
        def build_layer(index):
            if not track_specs[index]:return None
            return _build_single_track_layer(
                track_specs[index],width,height,fps,upscale,index,time_points,total,filters,
                working_pix_fmt=working_pix_fmt,
            )
        matte_layers=prepare_layers(track_specs,matte_specs,build_layer,width,height,fps,total,filters)
    composed = 0
    for ti, specs in enumerate(track_specs):
        if not specs:
            continue
        if matte_layers is not None:
            built=matte_layers.get(ti)
            layer_filters=[]
        else:
            layer_filters: List[str] = []
            built = _build_single_track_layer(
                specs, width, height, fps, upscale, ti, time_points, total, layer_filters,
                working_pix_fmt=working_pix_fmt,
            )
        if not built:
            continue
        filters.extend(layer_filters)
        next_label = f"vs{ti}"
        # A faixa 0 nao tem o que mesclar: embaixo dela so existe o canvas
        # preto transparente. Aplicar blend ali seria filtro a toa (e o
        # `screen` contra o canvas clarearia o preto sem querer).
        modo_faixa = blend_modes[ti] if ti < len(blend_modes) else "normal"
        ffmpeg_mode = blend_filter(modo_faixa) if composed > 0 else None
        composed += 1
        if ffmpeg_mode is None:
            overlay_fmt = "yuv420p10" if high_bd else "auto"
            filters.append(f"[{current}][{built}]overlay=format={overlay_fmt}[{next_label}]")
        else:
            # `blend` NAO respeita alfa: o vazio da faixa (aa=0) seria mesclado
            # como preto em vez de deixar a faixa de baixo aparecer. Entao:
            #   1) mescla a camada inteira contra a base;
            #   2) extrai o alfa da camada como mascara;
            #   3) `maskedmerge` escolhe, por pixel, entre base e mesclado.
            # E o unico modo de ter blend mode E vazio real ao mesmo tempo.
            blended = f"vbl{ti}"
            mask = f"vmk{ti}"
            base_rgba = f"vbb{ti}"
            top_rgba = f"vbt{ti}"
            mask_src = f"vbs{ti}"
            base_merge=f'vbm{ti}'
            blend_fmt = "gbrap10le" if high_bd else "gbrap"
            filters.append(f"[{current}]format={blend_fmt},split=2[{base_rgba}][{base_merge}]")
            filters.append(f"[{built}]format={blend_fmt},split=2[{top_rgba}][{mask_src}]")
            filters.append(
                f"[{base_rgba}][{top_rgba}]blend=all_mode={ffmpeg_mode}:all_opacity=1[{blended}]"
            )
            filters.append(f"[{mask_src}]alphaextract[{mask}]")
            filters.append(
                f"[{base_merge}][{blended}][{mask}]maskedmerge[{next_label}]"
            )
        current = next_label
    return filters, current, round(total, 6)


def apply_adjustment_layers(
    filters: List[str],
    current: str,
    chains: Sequence[str],
) -> str:
    """Item 14: aplica as faixas de ajuste ao que ja foi composto.

    Uma ADJUSTMENT LAYER nao tem midia: ela existe para aplicar cor, blur,
    LUT, grao, vinheta... a tudo que estiver ABAIXO. Por isso ela nao entra
    na pilha de camadas (nao ha o que sobrepor) -- os efeitos sao aplicados
    DEPOIS da composicao, na ordem de exibicao (a mais baixa primeiro).

    `chains` vem de `effects_filter(...)` de cada faixa de ajuste; cadeia
    vazia e ignorada (uma faixa de ajuste sem efeito nao custa nada).
    """
    for i, chain in enumerate(chains):
        chain = (chain or "").strip()
        if not chain:
            continue
        out = f"vadj{i}"
        filters.append(f"[{current}]{chain}[{out}]")
        current = out
    return current


def _build_single_track_layer(
    specs: Sequence[Dict[str, Any]],
    width: int,
    height: int,
    fps: float,
    upscale: bool,
    ti: int | str,
    time_points: Sequence[Tuple[float, float]],
    total: float,
    filters: List[str],
    *,
    working_pix_fmt: Optional[str] = None,
) -> Optional[str]:
    """Monta UMA faixa como camada RGBA e devolve o rotulo.

    A faixa e dividida em segmentos nos vazos; cada segmento e montado pela
    `build_video_graph` (reaproveita concat/xfade) e sobreposto numa tela
    transparente com `enable='between(t, inicio, fim)'`. O resultado e RGBA:
    opaco nos clipes, transparente nos vazos.
    """
    high_bd = working_pix_fmt == "yuv420p10le"
    positions = clip_positions(specs)
    gaps = gap_before(specs)
    # Quebra em segmentos onde ha vazio.
    segments: List[Tuple[List[Dict[str, Any]], float]] = []
    cur: List[Dict[str, Any]] = []
    cur_start: Optional[float] = None
    free_overlap=has_free_overlap(specs)
    chain_starts={begin for begin,_ in transition_chain_ranges(specs)} if free_overlap else set()
    for i, spec in enumerate(specs):
        overlap=free_overlap and cur and i in chain_starts
        if (gaps[i] > GAP_TOLERANCE or overlap) and cur:
            segments.append((cur, cur_start if cur_start is not None else positions[i]))
            cur = []
            cur_start = None
        if cur_start is None:
            cur_start = positions[i]
        cur.append(spec)
    if cur:
        segments.append((cur, cur_start if cur_start is not None else positions[-1]))

    prepared: List[Tuple[List[str], str, float, float]] = []
    for seg, abs_start in segments:
        out_start = to_output_time(num(abs_start, 0.0), time_points)
        # Monta o segmento de forma contigua (sem timelineStart) reaproveitando
        # a build_video_graph: ela coloca o primeiro em 0 e encadeia.
        seg_relative = [{**s, "timelineStart": position-abs_start} for s, position in zip(seg, clip_positions(seg), strict=True)]
        seg_filters, seg_label, seg_dur = build_video_graph(
            seg_relative, width, height, fps, upscale=upscale, prefix=f"vt{ti}_s{len(prepared)}_",
            preserve_alpha=True, working_pix_fmt=working_pix_fmt,
        )
        prepared.append((seg_filters, seg_label, out_start, seg_dur))

    canvas = f"vc{ti}"
    if high_bd:
        filters.append(
            f"color=c=black@0.0:s={width}x{height}:r={fmt(fps)},format=yuva444p10le,"
            f"trim=duration={fmt(total)},setpts=PTS-STARTPTS[{canvas}]"
        )
    else:
        filters.append(
            f"color=c=black:s={width}x{height}:r={fmt(fps)},format=rgba,"
            f"colorchannelmixer=aa=0,trim=duration={fmt(total)},setpts=PTS-STARTPTS[{canvas}]"
        )
    current = canvas
    overlay_fmt = "yuv420p10" if high_bd else "auto"
    for seg_no, (seg_filters, seg_label, out_start, seg_dur) in enumerate(prepared):
        out_end = out_start + seg_dur
        if out_end - out_start < MIN_CLIP_SECONDS:
            continue
        filters.extend(seg_filters)
        label = f"vc{ti}_{seg_no}"
        placed=f'{label}_placed'
        filters.append(f'[{seg_label}]setpts=PTS+{fmt(out_start)}/TB[{placed}]')
        filters.append(
            f"[{current}][{placed}]overlay=format={overlay_fmt}:"
            f"enable='gte(t,{fmt(out_start)})*lt(t,{fmt(out_end)})'[{label}]"
        )
        current = label
    return current


def normalize_audio_effects(raw: Any) -> List[Dict[str, Any]]:
    """Limpa a cadeia de audio de um clipe (item 61).

    Nunca levanta: um efeito invalido nao pode impedir o render. Descarta
    tipo desconhecido e prende cada valor na faixa do parametro do registro.
    """
    if not isinstance(raw, (list, tuple)):
        return []
    resultado: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or "").strip().lower()
        if kind not in AUDIO_EFFECTS:
            continue
        entrada: Dict[str, Any] = {
            "type": kind,
            "params": normalize_audio_values(kind, item.get("params")),
            "enabled": bool(item.get("enabled", True)),
        }
        if item.get("id"):
            entrada["id"] = str(item["id"])[:80]
        resultado.append(entrada)
        if len(resultado) >= MAX_AUDIO_EFFECTS:
            break
    return resultado


def audio_effect_chains(raw: Any) -> List[str]:
    """Cadeias dos efeitos LIGADOS, na ordem.

    Desligar nao e remover: o efeito desligado continua no projeto (o usuario
    religa e o valor esta la) e simplesmente nao entra no render.
    """
    return [
        build_audio_effect(item["type"], item.get("params"))
        for item in normalize_audio_effects(raw)
        if item.get("enabled", True)
    ]


def _tem_grafo(cadeia: str) -> bool:
    """Um GRAFO (asplit/amix com rotulos) nao pode ser emendado com virgula."""
    return ";" in cadeia or "[" in cadeia


def _prefixa_rotulos(cadeia: str, prefixo: str) -> str:
    """Torna unicos os rotulos internos de um fragmento de grafo.

    Dois compressores multibanda na mesma cadeia usariam `[mb_a]` os dois e o
    FFmpeg recusaria o grafo. Com o prefixo por posicao, cada um tem os seus.
    """
    return re.sub(r"\[([A-Za-z0-9_]+)\]", lambda m: f"[{prefixo}{m.group(1)}]", cadeia)


def audio_source_fragments(
    input_index: int,
    pieces: Sequence[str],
    effects: Any,
    label: str,
    pos_effects: Sequence[str] = (),
    origem: str = "",
) -> List[str]:
    """Fragmentos de grafo do audio de UM clipe, de `[i:a]` ate `[label]`.

    A maioria dos efeitos e um filtro simples e vira `a,b,c`. O compressor
    multibanda, porem, e um grafo, e por isso a cadeia e percorrida em ORDEM:
    cada bloco de filtros simples vira um no com rotulo proprio e cada grafo
    vira outro. Emendar tudo com virgula daria um grafo invalido -- e o
    usuario perderia o render inteiro por causa de um efeito.

    `pos_effects` sao os filtros que valem DEPOIS da cadeia do clipe: o pan e
    da FAIXA, nao do clipe, entao ele vem por ultimo -- se viesse antes, a
    cadeia do clipe reprocessaria um sinal ja panoramizado.

    `origem` troca o ponto de partida: em vez de uma entrada (`0:a`), comeca
    de um ROTULO ja existente. E o que o bus de submixagem precisa -- ele nao
    parte de uma entrada, parte do `amix` que juntou as trilhas roteadas nele.
    """
    saida: List[str] = []
    atual = origem or f"{input_index}:a"
    pendente: List[str] = list(pieces)
    contador = 0

    def _novo_rotulo() -> str:
        nonlocal contador
        contador += 1
        return f"{label}_{contador}"

    for cadeia in audio_effect_chains(effects):
        if not _tem_grafo(cadeia):
            pendente.append(cadeia)
            continue
        if pendente:
            rotulo = _novo_rotulo()
            saida.append(f"[{atual}]" + ",".join(pendente) + f"[{rotulo}]")
            atual, pendente = rotulo, []
        rotulo = _novo_rotulo()
        saida.append(f"[{atual}]{_prefixa_rotulos(cadeia, rotulo)}[{rotulo}]")
        atual = rotulo

    pendente.extend(pos_effects)
    # `anull` quando nao sobrou nada: um no sem filtro nenhum e invalido.
    saida.append(f"[{atual}]" + ",".join(pendente or ["anull"]) + f"[{label}]")
    return saida


def build_audio_sources(
    specs: Sequence[Dict[str, Any]],
    prefix: str = "a",
) -> Tuple[List[str], List[str]]:
    """Prepara cada entrada de audio: recorte, velocidade e volume.

    Devolve (filtros, rotulos) -- nao mistura nada. Quem chama decide se os
    rotulos entram numa cadeia (trilha de video) ou num amix (trilhas soltas).
    """
    from .audio_streams import audio_input_label
    filters: List[str] = []
    labels: List[str] = []
    for index, spec in enumerate(specs):
        from .video_sampling import sampling_window
        window=sampling_window(spec) if spec.get('frameSamplingWindow') else None
        timing,lower=window.render_span() if window else (spec,0.0)
        source_start = max(0.0, num(timing.get("sourceStart"), 0.0))
        duration = max(MIN_CLIP_SECONDS, num(timing.get("duration"), 0.0))
        speed = normalize_speed(timing.get("speed"))
        if window:speed*=window.rate
        volume = clamp(num(spec.get("volume"), 1.0), 0.0, 4.0)
        input_index = int(num(spec.get("input"), index))
        label = f"{prefix}{index}"
        # Item 18: congelar mantem o comprimento mas nao tem audio util -- o
        # trecho fica mudo (senao o som segue enquanto a imagem esta parada).
        freeze = bool(timing.get("freeze"))
        # Item 18: rampa com velocidades diferentes nao tem `atempo` (que e
        # constante); o trecho fica mudo em vez de dessincronizar.
        rampa = normalize_speed_ramp(timing.get("speedRamp"), timing.get('speed'))
        rampa_variavel = len({ponto["speed"] for ponto in rampa}) >= 2
        pieces = [
            # Materializa o silêncio anterior ao primeiro pacote. Resetar
            # STARTPTS diretamente apagava o atraso original da faixa.
            "aresample=async=1:first_pts=0",
            f"atrim=start={fmt(source_start)}:duration={fmt(duration)}",
            "asetpts=PTS-STARTPTS",
            f"apad=whole_dur={fmt(duration)}",
            f"atrim=duration={fmt(duration)}",
        ]
        if freeze or rampa_variavel or spec.get("retimeAudioMuted"):
            pieces.append("volume=0")
            if window:
                length=(window.end-window.start)/window.rate
                pieces.extend([f'apad=whole_dur={length:.17g}',f'atrim=duration={length:.17g}','asetpts=PTS-STARTPTS'])
        else:
            if timing.get("reverse"):
                pieces.append("areverse")
            if abs(speed - 1.0) > 1e-12:
                pieces.append(atempo_chain(speed))
            if window:
                # Keep the original WSOLA/reverse history, then crop its output.
                # Restarting atempo on every edited source range changes its PCM phase.
                begin=(window.start-lower)/window.rate
                length=(window.end-window.start)/window.rate
                pieces.extend([f'apad=whole_dur={(begin+length):.17g}',
                    f'atrim=start={begin:.17g}:duration={length:.17g}','asetpts=PTS-STARTPTS'])
            # Item 344: automacao de volume (keyframes) ganha do valor estatico
            # -- e o modo "Read" da automacao. Sem pontos, o fader estatico.
            automacao = volume_filter(spec.get("volumeKeyframes"), max(MIN_CLIP_SECONDS,num(spec.get('duration'),0.0)))
            pieces.append(automacao or f"volume={fmt(volume)}")
            # Read automation replaces the CLIP fader, never the track fader.
            # Separate stages also preserve the legal 4x clip * 4x track gain.
            track_volume = clamp(num(spec.get('trackVolume'), 1.0), 0.0, 4.0)
            if abs(track_volume - 1.0) > 1e-9:
                pieces.append(f"volume={fmt(track_volume)}")
        # Item 61: a cadeia do clipe entra depois do volume e ANTES do pan.
        # O pan e da faixa: se viesse antes, a cadeia reprocessaria um sinal
        # ja panoramizado.
        pan = clamp(num(spec.get("pan"), 0.0), -1.0, 1.0)
        pos_efeitos: List[str] = []
        if abs(pan) > 1e-3:
            pos_efeitos.append("aformat=channel_layouts=stereo")
            esquerda = fmt(1.0 - pan) if pan > 0.0 else "1.0"
            direita = fmt(1.0 + pan) if pan < 0.0 else "1.0"
            pos_efeitos.append(f"pan=stereo|c0={esquerda}*c0|c1={direita}*c1")
        filters.extend(
            audio_source_fragments(
                input_index,
                pieces,
                spec.get("audioEffects"),
                label,
                pos_efeitos,
                origem=audio_input_label(input_index, spec),
            )
        )
        labels.append(label)
    return filters, labels


def chain_audio(
    labels: Sequence[str],
    transitions: Sequence[float],
    out_label: str = "achain",
    *,
    padding: Sequence[float] = (),
    left_ends: Sequence[Optional[float]] = (),
) -> Tuple[List[str], str]:
    """Une o audio da trilha de video em ordem.

    Com transicao usa `acrossfade` no par correspondente: sem isso o corte
    seco entre dois clipes com som fica audivel.
    """
    if not labels:
        return [], ""
    current = labels[0]
    filters: List[str] = []
    for index in range(1, len(labels)):
        duration = num(transitions[index], 0.0) if index < len(transitions) else 0.0
        out = f"{out_label}_ac{index}"
        left_end = left_ends[index] if index < len(left_ends) else None
        if left_end is not None:
            aligned = f"{out}aligned"
            filters.append(f"[{current}]apad,atrim=duration={fmt(max(0.0, left_end))},asetpts=PTS-STARTPTS[{aligned}]")
            current = aligned
        if duration > 0:
            extra = num(padding[index], 0.0) if index < len(padding) and left_end is None else 0.0
            if extra > 1e-6:
                padded = f"{out}pre"
                filters.append(f"[{current}]apad=pad_dur={fmt(extra)}[{padded}]")
                current = padded
            filters.append(
                f"[{current}][{labels[index]}]"
                f"acrossfade=d={fmt(duration)}:c1=tri:c2=tri[{out}]"
            )
        else:
            filters.append(f"[{current}][{labels[index]}]concat=n=2:v=0:a=1[{out}]")
        current = out
    if len(labels) == 1:
        filters.append(f"[{current}]aresample=48000[{out_label}]")
        return filters, out_label
    filters.append(f"[{current}]aresample=48000[{out_label}]")
    return filters, out_label


def delay_audio(
    labels: Sequence[str],
    delays: Sequence[float],
    prefix: str = "ad",
) -> Tuple[List[str], List[str]]:
    """Position audio on the existing 48kHz mix clock, to the nearest sample."""
    filters: List[str] = []
    result: List[str] = []
    for index, label in enumerate(labels):
        raw_delay = num(delays[index], 0.0) if index < len(delays) else 0.0
        delay_samples = int(math.floor(raw_delay * 48000+0.5))
        if delay_samples == 0:
            result.append(label)
            continue
        out = f"{prefix}{index}"
        if delay_samples < 0:
            filters.append(f"[{label}]aresample=48000,atrim=start_sample={-delay_samples},asetpts=PTS-STARTPTS[{out}]")
            result.append(out)
            continue
        filters.append(f"[{label}]aresample=48000,adelay={delay_samples}S:all=1[{out}]")
        result.append(out)
    return filters, result


def mix_audio(labels: Sequence[str], out_label: str = "aout") -> List[str]:
    """Mistura sem makeup gain: o limitador protege o teto, não normaliza."""
    if not labels:
        return []
    if len(labels) == 1:
        return [f"[{labels[0]}]aresample=48000,alimiter=limit=0.95:latency=1:level=0[{out_label}]"]
    joined = "".join(f"[{label}]" for label in labels)
    return [
        f"{joined}amix=inputs={len(labels)}:duration=longest:dropout_transition=0,"
        f"aresample=48000,alimiter=limit=0.95:latency=1:level=0[{out_label}]"
    ]


def _pan_filters(pan: float) -> List[str]:
    """Pan de uma fonte ja estereo (item 59, reusado pelo bus no item 60)."""
    if abs(pan) <= 1e-3:
        return []
    esquerda = fmt(1.0 - pan) if pan > 0.0 else "1.0"
    direita = fmt(1.0 + pan) if pan < 0.0 else "1.0"
    return [
        "aformat=channel_layouts=stereo",
        f"pan=stereo|c0={esquerda}*c0|c1={direita}*c1",
    ]


def _soma(labels: Sequence[str], out: str) -> str:
    """`amix` que SOMA de verdade.

    Sem `normalize=0` o `amix` divide o resultado pela quantidade de entradas.
    Numa mesa isso e um defeito: juntar uma segunda trilha de audio abaixaria a
    primeira, e o nivel de uma trilha passaria a depender de quantas outras
    existem no projeto. O teto de pico continua garantido pelo `alimiter` no
    fim do master.
    """
    if len(labels) == 1:
        return f"[{labels[0]}]anull[{out}]"
    juntos = "".join(f"[{label}]" for label in labels)
    return (
        f"{juntos}amix=inputs={len(labels)}:duration=longest:"
        f"dropout_transition=0:normalize=0[{out}]"
    )


def build_submix_graph(
    routes: Sequence[Tuple[str, str]],
    submixes: Any = None,
    out_label: str = "aout",
    *,
    apply_master_output: bool = True,
) -> Tuple[List[str], str]:
    """Grafo de audio com BUSES de submixagem (item 60).

    `routes` e a lista de `(rotulo, bus)` -- quem ja foi recortado/posicionado
    no tempo diz para qual bus manda o som. O plano pede tres caminhos:
    Voice -> Dialogue Bus, Music -> Music Bus, SFX -> Effects Bus; o audio da
    propria faixa de video vai para o master, como antes deste item.

    Cada bus e um `amix` dos que apontam para ele, seguido do fader, da cadeia
    de efeitos da categoria e do pan -- a mesma ordem do clipe (item 61). Um
    bus pode alimentar outro, entao a construcao segue `ordem_de_mixagem`.

    Um bus mudo (ou fora do solo) **continua no grafo**, com o fader em zero.
    A tentacao era descarta-lo com `anullsink`, e isso foi medido: com o unico
    bus mudo o grafo ficava vazio e o arquivo exportado sairia **sem faixa de
    audio nenhuma**. Silencio e ausencia de audio sao produtos diferentes --
    mutar um canal nao pode mudar a forma do arquivo.
    """
    if not routes:
        return [], ""
    buses = normalize_submixes(submixes)
    if not buses:
        return [], ""

    validos = set(submix_ids(buses))
    audiveis = buses_audiveis(buses)
    por_id = {str(bus.get("id") or ""): bus for bus in buses}

    from .submix import solo_source_buses
    solo_inputs = solo_source_buses(buses)
    filters: List[str] = []
    entradas: Dict[str, List[str]] = {}
    for label, bus_id in routes:
        rotulo = str(label or "")
        if not rotulo:
            continue
        alvo = str(bus_id or "")
        if alvo not in validos:
            # Rota para um bus que nao existe nao pode sumir com o audio.
            alvo = MASTER
        if alvo not in solo_inputs:
            quiet = f'{out_label}_solo_muted_{len(filters)}'
            filters.append(f'[{rotulo}]volume=0[{quiet}]')
            rotulo = quiet
        entradas.setdefault(alvo, []).append(rotulo)

    produziu_master = False
    for identificador in ordem_de_mixagem(buses):
        fontes = entradas.get(identificador) or []
        if not fontes:
            continue
        bus = por_id[identificador]

        if identificador == MASTER:
            rotulo_saida = out_label
            pos: List[str] = ["aresample=48000", "alimiter=limit=0.95:latency=1:level=0"] if apply_master_output else []
            produziu_master = True
        else:
            rotulo_saida = f"bus_{identificador}"
            pos = []

        # 1) junta o que chega no bus; 2) fader; 3) cadeia da categoria;
        # 4) pan (e, no master, reamostragem + limitador).
        juncao = f"{rotulo_saida}_mix"
        filters.append(_soma(fontes, juncao))

        volume = clamp(num(bus.get("volume"), 1.0), 0.0, 4.0)
        if identificador not in audiveis:
            # Mudo ou fora do solo: o fader zera em vez de sumir com o bus.
            volume = 0.0
        pos_efeitos = list(pos) + _pan_filters(clamp(num(bus.get("pan"), 0.0), -1.0, 1.0))
        filters.extend(
            audio_source_fragments(
                0,
                [f"volume={fmt(volume)}"],
                bus.get("effects"),
                rotulo_saida,
                pos_efeitos,
                origem=juncao,
            )
        )

        # Um bus alimenta o bus de destino. `ordem_de_mixagem` garante que a
        # origem ja foi montada, entao o rotulo existe quando o destino for.
        if identificador != MASTER:
            destino = str(bus.get("output") or MASTER)
            if destino in validos and destino != identificador:
                entradas.setdefault(destino, []).append(rotulo_saida)

    if not produziu_master:
        # Nada chegou ao master: devolver um rotulo que ninguem produziu faria
        # o `-map` apontar para o vazio e a exportacao cair inteira.
        return [], ""

    return filters, out_label


def rotulos_do_grafo(
    filtros: Sequence[str], entradas: int = 0
) -> Tuple[set, set]:
    """(consumidos, produzidos) de uma lista de filtros.

    Serve para provar que o grafo esta **fechado**: todo rotulo que alguem
    consome foi produzido por alguem. Isso importa mais do que parece, porque
    foi medido que o FFmpeg **nao denuncia** um rotulo indefinido no
    `-filter_complex` -- ele liga esse rotulo a PRIMEIRA entrada e segue com
    `rc=0`. Um `[a1]` que ninguem produziu nao da erro: da o audio errado.

    Um rotulo e ENTRADA quando aparece antes do nome do filtro no no, e SAIDA
    quando aparece depois. Posicao sozinha nao decide: `asplit=2[a][b]` produz
    DOIS rotulos e um `[a][b]amix=...[c]` consome dois antes do filtro -- olhar
    so o ultimo rotulo do no acusaria o compressor multibanda de grafo
    quebrado. Cada item da lista pode ser um NO ou um GRAFO inteiro, entao o
    item e quebrado em `;` antes de ser lido.
    """
    consumidos: set = set()
    produzidos: set = {f"{indice}:a" for indice in range(entradas)}
    for item in filtros:
        for no in str(item).split(";"):
            viu_filtro = False
            for pedaco in re.split(r"(\[[^\]]+\])", no):
                if not pedaco:
                    continue
                if pedaco.startswith("[") and pedaco.endswith("]"):
                    (produzidos if viu_filtro else consumidos).add(pedaco[1:-1])
                else:
                    viu_filtro = True
    return consumidos, produzidos


def build_audio_graph(
    specs: Sequence[Dict[str, Any]],
    *,
    chained: bool = False,
    out_label: str = "aout",
) -> Tuple[List[str], str]:
    """Grafo de audio completo, usado pelos testes e por chamadas simples.

    `chained=True`  -> audio da propria trilha de video, em ordem (acrossfade).
    `chained=False` -> trilhas soltas, cada uma com `delay` em segundos (amix).
    """
    if not specs:
        return [], ""
    filters, labels = build_audio_sources(specs)
    if chained:
        durations = transition_durations(specs)
        joins, _ = clip_chain_timing(specs)
        chained_filters, label = chain_audio(
            labels, durations, out_label, left_ends=[None]+[end for _, end in joins[1:]]
        )
        return filters + chained_filters, label
    delay_filters, delayed = delay_audio(
        labels, [num(spec.get("delay"), 0.0) for spec in specs]
    )
    return filters + delay_filters + mix_audio(delayed, out_label), out_label


def timeline_time_map(specs: Sequence[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """Devolve (tempo_cru, tempo_de_saida) para cada corte da timeline.

    Serve para reposicionar clipes de audio e texto quando a trilha de video
    tem transicoes: o video encurta, entao um evento que estava em 10 s crus
    passa a valer menos na saida.

    Com vazios na trilha o tempo cru e a POSICAO na timeline (nao a soma das
    duracoes) -- um clipe que comeca em 8 s tem de continuar em 8 s na saida
    enquanto nao houver transicao antes dele.
    """
    transitions = transition_consumed_durations(specs)
    positions = clip_positions(specs)
    points: List[Tuple[float, float]] = [(0.0, 0.0)]
    consumed = 0.0
    for index in range(len(specs)):
        if index > 0 and transitions[index] > 0 and specs[index].get("transitionClock") != "composed":
            consumed += transitions[index]
            points.append((positions[index], positions[index] - consumed))
    if specs:
        end = positions[-1] + clip_output_duration(specs[-1])
        points.append((end, end - consumed))
    return points


def to_output_time(raw_time: float, points: Sequence[Tuple[float, float]]) -> float:
    """Converte tempo cronologico da timeline em tempo do video final."""
    raw_time = num(raw_time, 0.0)
    result = raw_time
    for raw_point, out_point in points:
        if raw_point <= raw_time:
            result = raw_time + (out_point - raw_point)
    # Arredondar aqui pode mover uma borda CFR fracionaria para o quadro
    # anterior. A formatacao pertence ao campo exibido/filtro serializado.
    return result
