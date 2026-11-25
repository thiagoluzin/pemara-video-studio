"""Item 44: registro de transicoes por categoria.

O plano pede doze categorias (Dissolve, Wipe, Slide, Push, Zoom, Spin, Blur,
Light Leak, Film, Glitch, 3D, Morph) e cinco parametros (`duration`,
`direction`, `alignment`, `easing`, `custom parameters`).

**Nada aqui foi deduzido.** As transicoes "nativas" sao nomes que existem de
verdade neste build do FFmpeg -- extraidos com

    ffmpeg -h filter=xfade

e re-verificados por um teste que pergunta ao proprio binario. As demais sao
expressoes do modo `transition=custom`, cuja semantica foi MEDIDA: o `expr`
enxerga `A` (pixel do primeiro clipe), `B` (do segundo), `X`,`Y`,`W`,`H` e `P`
(o progresso da transicao, 0..1). Foi assim que se provou que `P` existe e que
mexer nele muda o pixel.

Tres decisoes que valem registro:

1. **`easing` so existe onde da para provar.** O `xfade` nativo nao tem curva
   de aceleracao. Onde ha expressao equivalente, o easing entra no lugar de
   `P`; onde nao ha (as transicoes geometricas que precisam reamostrar pixel),
   o descritor devolve `easing_aplicado=False` em vez de fingir que aplicou.

2. **`alignment` muda a matematica do `offset`, nao o filtro.** "Fim no corte"
   (padrao antigo) = `cut - d`; "centro no corte" = `cut - d/2`; "inicio no
   corte" = `cut`. O ultimo caso **exige** estender o clipe de saida, senao o
   `xfade` gera DTS nao monotonico -- medido, nao suposto. Por isso
   `precisa_clone`.

3. **`direction` e um mapa, nao um sufixo de nome.** `wipe` tem quatro
   direcoes e cada uma resolve para um nome nativo diferente. Uma direcao
   invalida cai no padrao da familia -- o teste garante que o padrao tambem e
   valido, para nunca sair uma string que o FFmpeg rejeite.

Modulo puro: monta string, nao executa FFmpeg.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .effects_registry import Param

__all__ = [
    "ALIGNMENTS",
    "CATEGORIAS",
    "DECLARADAS",
    "DIRECOES",
    "EASINGS",
    "EASING_EXPR",
    "NATIVAS_QUEBRADAS",
    "TRANSITIONS",
    "Transition",
    "alignment_offset",
    "easing_expression",
    "get_transition",
    "list_by_category",
    "normalize_transition_v2",
    "resolve_transition",
    "transition_specs",
    "xfade_filter",
]


# As doze categorias do plano, na ordem em que ele as lista.
CATEGORIAS: Tuple[Tuple[str, str], ...] = (
    ("dissolve", "Dissolve"),
    ("wipe", "Wipe"),
    ("slide", "Slide"),
    ("push", "Push"),
    ("zoom", "Zoom"),
    ("spin", "Spin"),
    ("blur", "Blur"),
    ("light_leak", "Light Leak"),
    ("film", "Film"),
    ("glitch", "Glitch"),
    ("3d", "3D"),
    ("morph", "Morph"),
)

DIRECOES: Tuple[str, ...] = (
    "none", "left", "right", "up", "down",
    "tl", "tr", "bl", "br",
    "in", "out", "cw", "ccw",
)

ALIGNMENTS: Tuple[str, ...] = ("start", "center", "end")

EASINGS: Tuple[str, ...] = (
    "linear", "ease_in", "ease_out", "ease_in_out", "ease_out_in", "hold",
)

# Expressoes de aceleracao sobre `P` (progresso 0..1 do xfade). Medido:
# com A=preto e B=branco no meio da janela, linear da 132, `P*P` da 68 e
# `1-(1-P)*(1-P)` da 196. Nao e teoria -- e o pixel que saiu.
EASING_EXPR: Dict[str, str] = {
    "linear": "P",
    "ease_in": "P*P",
    "ease_out": "1-(1-P)*(1-P)",
    "ease_in_out": "if(lt(P,0.5),2*P*P,1-2*(1-P)*(1-P))",
    "ease_out_in": (
        "if(lt(P,0.5),0.5*(1-(1-2*P)*(1-2*P)),0.5+0.5*(2*P-1)*(2*P-1))"
    ),
    # Progresso logico crescente: corte exatamente no fim da janela.
    "hold": "gte(P,1)",
}


@dataclass(frozen=True)
class Transition:
    """Uma familia de transicao.

    `nativo` e `expr` sao mapas direcao -> implementacao. Quando a direcao tem
    expressao, ela aceita easing; quando so tem nome nativo, nao.
    """

    id: str
    label: str
    categoria: str
    nativo: Mapping[str, str] = field(default_factory=dict)
    expr: Mapping[str, Any] = field(default_factory=dict)
    params: Tuple[Param, ...] = ()
    padrao: str = "none"

    @property
    def direcoes(self) -> Tuple[str, ...]:
        vistas: List[str] = []
        for fonte in (self.nativo, self.expr):
            for chave in fonte:
                if chave not in vistas:
                    vistas.append(chave)
        return tuple(vistas)

    def aceita_easing(self, direcao: str) -> bool:
        return direcao in self.expr


def _p(key: str, label: str, minimo: float, maximo: float, padrao: float) -> Param:
    return Param(key, label, minimo, maximo, padrao)


def _f(valor: float) -> str:
    # Mesmo formato do resto do grafo (`render_graph.fmt`): 6 casas fixas.
    # O registro nao importa o `render_graph` (o `render_graph` importa este),
    # entao o formato e replicado aqui de proposito.
    return f"{float(valor):.6f}"


def _n(valor: float) -> str:
    """Numero curto para DENTRO de expressao (sem zeros a direita)."""
    return f"{float(valor):.4f}".rstrip("0").rstrip(".") or "0"


def _todas(direcoes: Sequence[str], nomes: Sequence[str]) -> Dict[str, str]:
    return dict(zip(direcoes, nomes, strict=True))


# --- construtores de expressao -------------------------------------------
# Cada um recebe `e` (a expressao do progresso ja com o easing aplicado) e os
# valores dos parametros, e devolve o `expr` do xfade. Manter isso como funcao
# (e nao como texto) evita ter que inventar um mini-parser de placeholders.


def _mistura(e: str, _v: Dict[str, float]) -> str:
    """Dissolve classico: A some enquanto B aparece."""
    return f"A*(1-{e})+B*{e}"


def _aditivo(e: str, _v: Dict[str, float]) -> str:
    return f"clip(A+B*{e},0,255)"


def _nao_aditivo(e: str, _v: Dict[str, float]) -> str:
    return f"max(A*(1-{e}),B*{e})"


def _pontilhado(e: str, v: Dict[str, float]) -> str:
    n = max(2.0, float(v.get("padrao", 4.0)))
    return f"if(lt(mod(X+Y,{_n(n)})/{_n(n)},{e}),B,A)"


def _wipe(eixo: str, sinal: int) -> Callable[[str, Dict[str, float]], str]:
    def montar(e: str, v: Dict[str, float]) -> str:
        borda = max(0.1, float(v.get("borda", 2.0)))
        k = 100.0 / borda
        # O rotulo diz para ONDE a cortina viaja. "left" = viaja para a
        # esquerda, ou seja B entra pela direita -- e por isso `1-X/W`. Foi
        # conferido contra o nativo: `wipeleft` mostra B quando `x > w*P`.
        if eixo == "x":
            frac = "1-X/W" if sinal < 0 else "X/W"
        else:
            frac = "1-Y/H" if sinal < 0 else "Y/H"
        # `m` = quanto de B aparece. Sem borda vira 0 ou 1 (corte seco); com
        # borda passa por valores intermediarios -- e o que o teste mede.
        return (
            f"A*(1-clip(({e}-({frac}))*{_n(k)}+0.5,0,1))"
            f"+B*clip(({e}-({frac}))*{_n(k)}+0.5,0,1)"
        )

    return montar


def _suave(e: str, _v: Dict[str, float]) -> str:
    """Mistura com limiar suave: le como "borrao" sem custo de `gblur`."""
    suave = max(0.01, float(_v.get("suavidade", 0.25)))
    k = 1.0 / suave
    return (
        f"A*(1-clip(({e}-0.5)*{_n(k)}+0.5,0,1))"
        f"+B*clip(({e}-0.5)*{_n(k)}+0.5,0,1)"
    )


def _vazamento(modo: str) -> Callable[[str, Dict[str, float]], str]:
    def montar(e: str, v: Dict[str, float]) -> str:
        intensidade = float(v.get("intensidade", 40.0))
        if modo == "flash":
            brilho = f"(1-abs(2*{e}-1))*{_n(intensidade)}"
        elif modo == "sweep":
            brilho = (
                f"(1-abs(2*{e}-1))*{_n(intensidade)}"
                f"*gt(X,W*{e}-W/3)*lt(X,W*{e})"
            )
        else:
            brilho = f"(1-abs(2*{e}-1))*{_n(intensidade)}*(1-X/W)"
        return f"clip(A*(1-{e})+B*{e}+{brilho},0,255)"

    return montar


def _grao(e: str, v: Dict[str, float]) -> str:
    intensidade = float(v.get("grao", 8.0))
    return f"clip(A*(1-{e})+B*{e}+mod(X*7+Y*13,11)-5*({_n(intensidade)}/8),0,255)"


def _glitch(modo: str) -> Callable[[str, Dict[str, float]], str]:
    def montar(e: str, v: Dict[str, float]) -> str:
        passos = max(2.0, float(v.get("passos", 8.0)))
        if modo == "blocks":
            bloco = max(2.0, float(v.get("tamanho", 24.0)))
            return (
                f"if(lt(mod(floor(X/{_n(bloco)})+floor(Y/{_n(bloco)})"
                f"+floor({e}*{_n(passos)}),2),1),B,A)"
            )
        if modo == "scanline":
            return f"if(lt(mod(Y+floor({e}*{_n(passos)}),8),4),B,A)"
        return f"if(lt(mod(floor({e}*{_n(passos)}),2),1),B,A)"

    return montar


def _morph(modo: str) -> Callable[[str, Dict[str, float]], str]:
    def montar(e: str, _v: Dict[str, float]) -> str:
        if modo == "radial":
            return (
                "if(lt((X-W/2)*(X-W/2)+(Y-H/2)*(Y-H/2),"
                f"(W/2)*(W/2)*{e}*{e}),B,A)"
            )
        return f"if(lt(X/W+Y/H,{e}*2),B,A)"

    return montar


_P_BORDA = _p("borda", "Suavidade da borda (%)", 0.0, 20.0, 2.0)
_P_PADRAO = _p("padrao", "Tamanho do padrao", 2.0, 16.0, 4.0)
_P_INTENSIDADE = _p("intensidade", "Intensidade", 0.0, 100.0, 40.0)
_P_GRAO = _p("grao", "Grao", 0.0, 20.0, 8.0)
_P_PASSOS = _p("passos", "Passos", 2.0, 24.0, 8.0)
_P_TAMANHO = _p("tamanho", "Tamanho do bloco", 2.0, 96.0, 24.0)
_P_SUAVIDADE = _p("suavidade", "Suavidade", 0.05, 1.0, 0.25)


def _t(
    id_: str,
    label: str,
    categoria: str,
    *,
    nativo: Any = None,
    expr: Any = None,
    params: Tuple[Param, ...] = (),
    padrao: str = "none",
) -> Transition:
    def normaliza(fonte: Any) -> Dict[str, Any]:
        if fonte is None:
            return {}
        if isinstance(fonte, str):
            return {"none": fonte}
        if callable(fonte):
            # Construtor unico: vale para a direcao "none".
            return {"none": fonte}
        return dict(fonte)

    return Transition(
        id=id_,
        label=label,
        categoria=categoria,
        nativo=normaliza(nativo),
        expr=normaliza(expr),
        params=params,
        padrao=padrao,
    )


def _lista() -> List[Transition]:
    itens: List[Transition] = [
        # --- Dissolve ----------------------------------------------------
        # `fade` e o nome nativo equivalente ao cross dissolve linear: fica
        # como nativo (mais barato) e a expressao entra quando ha curva.
        _t("cross_dissolve", "Cross Dissolve", "dissolve",
           nativo="fade", expr=_mistura),
        _t("additive_dissolve", "Additive Dissolve", "dissolve",
           expr=_aditivo),
        _t("non_additive_dissolve", "Non-Additive Dissolve", "dissolve",
           expr=_nao_aditivo),
        _t("dither_dissolve", "Dither Dissolve", "dissolve",
           expr=_pontilhado, params=(_P_PADRAO,)),
        _t("dip_to_black", "Dip to Black", "dissolve", nativo="fadeblack"),
        _t("dip_to_white", "Dip to White", "dissolve", nativo="fadewhite"),
        _t("dip_to_gray", "Dip to Gray", "dissolve", nativo="fadegrays"),
        # --- Wipe --------------------------------------------------------
        _t("wipe", "Wipe", "wipe",
           nativo=_todas(("left", "right", "up", "down"),
                         ("wipeleft", "wiperight", "wipeup", "wipedown")),
           expr={"left": _wipe("x", -1), "right": _wipe("x", 1),
                 "up": _wipe("y", -1), "down": _wipe("y", 1)},
           params=(_P_BORDA,), padrao="left"),
        _t("wipe_diagonal", "Wipe Diagonal", "wipe",
           nativo=_todas(("tl", "tr", "bl", "br"),
                         ("wipetl", "wipetr", "wipebl", "wipebr")),
           padrao="tl"),
        _t("wipe_slice", "Wipe Slice", "wipe",
           nativo=_todas(("left", "right", "up", "down"),
                         ("hlslice", "hrslice", "vuslice", "vdslice")),
           padrao="left"),
        # --- Slide -------------------------------------------------------
        _t("slide", "Slide", "slide",
           nativo=_todas(("left", "right", "up", "down"),
                         ("slideleft", "slideright", "slideup", "slidedown")),
           padrao="left"),
        _t("slide_smooth", "Smooth Slide", "slide",
           nativo=_todas(("left", "right", "up", "down"),
                         ("smoothleft", "smoothright", "smoothup",
                          "smoothdown")),
           padrao="left"),
        # --- Push --------------------------------------------------------
        _t("push", "Push", "push",
           nativo=_todas(("left", "right", "up", "down"),
                         ("coverleft", "coverright", "coverup", "coverdown")),
           padrao="left"),
        _t("reveal", "Reveal", "push",
           nativo=_todas(("left", "right", "up", "down"),
                         ("revealleft", "revealright", "revealup",
                          "revealdown")),
           padrao="left"),
        # --- Zoom --------------------------------------------------------
        _t("zoom_in", "Zoom In", "zoom", nativo="zoomin"),
        _t("zoom_radial", "Radial Zoom", "zoom", nativo="radial"),
        _t("zoom_circle_open", "Circle Open", "zoom", nativo="circleopen"),
        _t("zoom_circle_close", "Circle Close", "zoom", nativo="circleclose"),
        # --- Spin --------------------------------------------------------
        _t("spin_wind", "Wind Spin", "spin",
           nativo=_todas(("left", "right", "up", "down"),
                         ("hlwind", "hrwind", "vuwind", "vdwind")),
           padrao="left"),
        _t("spin_diagonal", "Diagonal Spin", "spin",
           nativo=_todas(("tl", "tr", "bl", "br"),
                         ("diagtl", "diagtr", "diagbl", "diagbr")),
           padrao="tl"),
        # --- Blur --------------------------------------------------------
        _t("blur_horizontal", "Horizontal Blur", "blur", nativo="hblur"),
        _t("blur_pixelize", "Pixelize Blur", "blur", nativo="pixelize"),
        _t("blur_soft", "Soft Blur Dissolve", "blur",
           expr=_suave, params=(_P_SUAVIDADE,)),
        # --- Light Leak --------------------------------------------------
        _t("leak_warm", "Light Leak Warm", "light_leak",
           expr=_vazamento("warm"), params=(_P_INTENSIDADE,)),
        _t("leak_sweep", "Light Leak Sweep", "light_leak",
           expr=_vazamento("sweep"), params=(_P_INTENSIDADE,)),
        _t("leak_flash", "Light Leak Flash", "light_leak",
           expr=_vazamento("flash"), params=(_P_INTENSIDADE,)),
        # --- Film --------------------------------------------------------
        _t("film_burn", "Film Burn", "film",
           expr=_vazamento("flash"), params=(_P_INTENSIDADE,)),
        _t("film_grain_dissolve", "Film Grain Dissolve", "film",
           expr=_grao, params=(_P_GRAO,)),
        _t("film_fade_fast", "Film Fade Fast", "film", nativo="fadefast"),
        _t("film_fade_slow", "Film Fade Slow", "film", nativo="fadeslow"),
        # --- Glitch ------------------------------------------------------
        _t("glitch_strobe", "Glitch Strobe", "glitch",
           expr=_glitch("strobe"), params=(_P_PASSOS,)),
        _t("glitch_blocks", "Glitch Blocks", "glitch",
           expr=_glitch("blocks"), params=(_P_PASSOS, _P_TAMANHO)),
        _t("glitch_scanline", "Glitch Scanline", "glitch",
           expr=_glitch("scanline"), params=(_P_PASSOS,)),
        _t("glitch_crop", "Glitch Crop", "glitch", nativo="rectcrop"),
        # --- 3D ----------------------------------------------------------
        # `squeezev` NAO entra: neste build do FFmpeg ele derruba o processo
        # com SIGSEGV (codigo 139) em qualquer resolucao -- 32x32, 320x240 e
        # 1920x1080. Nao e "filtro que nao existe", e crash silencioso, o
        # pior tipo: o `-h filter=xfade` lista o nome e o export morre sem
        # mensagem. `squeezeh` e o irmao horizontal e roda limpo.
        # `tests/test_transitions_registry.py` executa os dois para provar.
        _t("squeeze_horizontal", "Squeeze Horizontal", "3d", nativo="squeezeh"),
        _t("page_turn_vertical", "Page Turn Vertical", "3d",
           nativo=_todas(("in", "out"), ("vertopen", "vertclose")),
           padrao="in"),
        _t("page_turn_horizontal", "Page Turn Horizontal", "3d",
           nativo=_todas(("in", "out"), ("horzopen", "horzclose")),
           padrao="in"),
        # --- Morph -------------------------------------------------------
        _t("morph_distance", "Distance Morph", "morph", nativo="distance"),
        _t("morph_circle_crop", "Circle Crop Morph", "morph",
           nativo="circlecrop"),
        _t("morph_diagonal", "Diagonal Morph", "morph", expr=_morph("diag")),
        _t("morph_radial", "Radial Morph", "morph", expr=_morph("radial")),
    ]
    return itens


def _verifica_ids_unicos(itens: Sequence[Transition]) -> None:
    """Id repetido faz o dicionario comer a declaracao anterior em silencio."""
    ids = [item.id for item in itens]
    repetidos = sorted({chave for chave in ids if ids.count(chave) > 1})
    if repetidos:
        raise RuntimeError(f"id de transicao declarado mais de uma vez -> {repetidos}")


DECLARADAS: Tuple[Transition, ...] = tuple(_lista())
_verifica_ids_unicos(DECLARADAS)

TRANSITIONS: Dict[str, Transition] = {item.id: item for item in DECLARADAS}

# Nomes que o `ffmpeg -h filter=xfade` LISTA mas que derrubam este build.
# Ficam registrados aqui para que a guarda abaixo recuse carregar o modulo se
# alguem adicionar um deles de volta.
NATIVAS_QUEBRADAS: Dict[str, str] = {
    "squeezev": "SIGSEGV (codigo 139) em qualquer resolucao -- medido",
}


def _guarda_nativas_quebradas() -> None:
    usadas = {nome for item in TRANSITIONS.values() for nome in item.nativo.values()}
    quebradas = sorted(usadas & set(NATIVAS_QUEBRADAS))
    if quebradas:
        detalhe = "; ".join(f"{nome}: {NATIVAS_QUEBRADAS[nome]}" for nome in quebradas)
        raise RuntimeError(f"transicao nativa quebrada no registro -> {detalhe}")


_guarda_nativas_quebradas()

# Nomes que o projeto ja gravava antes deste item. Continuam validos para nao
# invalidar projeto salvo; cada um aponta para a familia nova equivalente.
LEGADOS: Dict[str, str] = {
    "fade": "cross_dissolve",
    "dissolve": "cross_dissolve",
    "pixelize": "blur_pixelize",
    "slideleft": "slide",
    "circleopen": "zoom_circle_open",
    "wipeleft": "wipe",
    "wiperight": "wipe",
    "wipeup": "wipe",
    "wipedown": "wipe",
}
# Direcao implicita de um nome legado (quando o nome dizia a direcao).
LEGADOS_DIRECAO: Dict[str, str] = {
    "slideleft": "left",
    "wipeleft": "left",
    "wiperight": "right",
    "wipeup": "up",
    "wipedown": "down",
}


def get_transition(id_: str) -> Optional[Transition]:
    return TRANSITIONS.get(str(id_ or "").strip().lower())


def easing_expression(easing: str) -> str:
    return EASING_EXPR.get(str(easing or "").strip().lower(), EASING_EXPR["linear"])


def _transition_easing(easing: str) -> str:
    """Curva crescente sobre o P decrescente do xfade (1 -> 0).

    Parenteses externos tambem conservam a precedencia ao multiplicar
    curvas compostas, como ease_out, pelos pixels A/B.
    """
    return "(" + easing_expression(easing).replace("P", "(1-P)") + ")"


def _direcao_valida(transicao: Transition, direcao: str) -> str:
    """Direcao pedida ou o padrao da familia -- nunca uma string inventada."""
    pedida = str(direcao or "").strip().lower()
    if pedida in transicao.direcoes:
        return pedida
    if transicao.padrao in transicao.direcoes:
        return transicao.padrao
    return transicao.direcoes[0] if transicao.direcoes else "none"


def normalize_transition_v2(raw: Any) -> Optional[Dict[str, Any]]:
    """Normaliza `transitionIn` no formato novo. None = sem transicao.

    Aceita os nomes antigos (`fade`, `wipeleft`, ...) porque existem projetos
    gravados com eles. O que NAO se aceita e devolver um descritor que o
    FFmpeg rejeite: toda saida passa por `resolve_transition`.
    """
    if not isinstance(raw, dict):
        return None
    tipo = str(raw.get("type") or "").strip().lower()
    direcao = raw.get("direction")
    if tipo in LEGADOS:
        if not direcao:
            direcao = LEGADOS_DIRECAO.get(tipo)
        tipo = LEGADOS[tipo]
    transicao = get_transition(tipo)
    if transicao is None:
        transicao = TRANSITIONS["cross_dissolve"]

    duracao = raw.get("duration")
    try:
        duracao = float(duracao)
    except (TypeError, ValueError):
        duracao = 0.6
    if duracao < 0.05:
        return None
    duracao = round(min(duracao, 5.0), 4)

    alinhamento = str(raw.get("alignment") or "end").strip().lower()
    if alinhamento not in ALIGNMENTS:
        alinhamento = "end"

    easing = str(raw.get("easing") or "linear").strip().lower()
    if easing not in EASINGS:
        easing = "linear"

    valores: Dict[str, float] = {}
    brutos = raw.get("params")
    if isinstance(brutos, dict):
        for param in transicao.params:
            try:
                valor = float(brutos.get(param.key, param.padrao))
            except (TypeError, ValueError):
                valor = param.padrao
            valores[param.key] = round(min(max(valor, param.minimo), param.maximo), 4)

    return {
        "type": transicao.id,
        "duration": duracao,
        "direction": _direcao_valida(transicao, direcao),
        "alignment": alinhamento,
        "easing": easing,
        "params": valores,
    }


def resolve_transition(descritor: Any) -> Dict[str, Any]:
    """Descritor normalizado -> como executar. Nunca devolve string invalida."""
    normalizado = normalize_transition_v2(descritor)
    if normalizado is None:
        return {
            "implementacao": "nenhuma",
            "nativo": None,
            "expr": None,
            "easing_aplicado": False,
            "precisa_clone": False,
        }
    transicao = get_transition(normalizado["type"])
    assert transicao is not None  # normalizado sempre aponta para id existente
    direcao = normalizado["direction"]
    easing = normalizado["easing"]
    quer_curva = easing != "linear"
    tem_expr = direcao in transicao.expr
    nome = transicao.nativo.get(direcao)

    # Parametro proprio mexido tambem obriga a expressao: o nativo nao tem
    # como receber `borda` (suavidade do wipe). Sem esta linha o slider
    # mexia e nada mudava no render -- descarte silencioso de parametro.
    valores = normalizado["params"]
    params_mudados = any(
        abs(float(valores.get(param.key, param.padrao)) - param.padrao) > 1e-9
        for param in transicao.params
    )

    # Ordem de preferencia deliberada: com easing LINEAR, sem parametro
    # proprio mexido e com nome nativo disponivel, fica o nativo. O
    # `transition=custom` avalia uma expressao por pixel por quadro --
    # identico em resultado, mais caro.
    if tem_expr and (quer_curva or params_mudados or nome is None):
        construtor = transicao.expr[direcao]
        expressao = construtor(_transition_easing(easing), normalizado["params"])
        return {
            "implementacao": "expr",
            "nativo": None,
            "expr": expressao,
            "easing_aplicado": quer_curva,
            "precisa_clone": normalizado["alignment"] == "start",
        }

    if nome is not None:
        return {
            "implementacao": "nativo",
            "nativo": nome,
            "expr": None,
            # O `xfade` nativo nao tem curva: nao mentimos dizendo que aplicou.
            "easing_aplicado": False,
            "precisa_clone": normalizado["alignment"] == "start",
        }

    # Familia sem nome nativo para essa direcao e sem expressao: cai na
    # expressao da direcao padrao, que existe por construcao.
    padrao = _direcao_valida(transicao, "")
    construtor = transicao.expr[padrao]
    expressao = construtor(_transition_easing(easing), normalizado["params"])
    return {
        "implementacao": "expr",
        "nativo": None,
        "expr": expressao,
        "easing_aplicado": quer_curva,
        "precisa_clone": normalizado["alignment"] == "start",
    }


def alignment_offset(cut: float, duration: float, alignment: str = "end") -> float:
    """Offset do `xfade`: quanto da transicao fica ANTES do corte.

    `end` (1.0), `center` (0.5), `start` (0.0). O `xfade` nunca aceita offset
    negativo.
    """
    antes = {"end": 1.0, "center": 0.5, "start": 0.0}.get(
        str(alignment or "").strip().lower(), 1.0
    )
    return max(0.0, float(cut) - float(duration) * antes)


def xfade_filter(
    descritor: Any, *, duration: float, offset: float, fps: float = 30.0
) -> str:
    """O filtro `xfade` pronto. `fps` entra so no arredondamento do offset."""
    resolvido = resolve_transition(descritor)
    if resolvido["implementacao"] == "nenhuma":
        raise ValueError("transicao sem implementacao")
    inicio = _f(round(max(0.0, offset) * fps) / fps if fps > 0 else max(0.0, offset))
    duracao = _f(duration)
    if resolvido["implementacao"] == "expr":
        return (
            f"xfade=transition=custom:duration={duracao}:offset={inicio}"
            f":expr='{resolvido['expr']}'"
        )
    return (
        f"xfade=transition={resolvido['nativo']}:duration={duracao}"
        f":offset={inicio}"
    )


def transition_specs() -> List[Dict[str, Any]]:
    """Catalogo para a interface. Nao expoe construtor pelo QML.

    As chaves de agrupamento sao `category`/`categoryLabel`, as MESMAS do
    catalogo de efeitos. Antes eram `categoria`/`categoriaLabel` aqui e
    `category` la -- dois catalogos irmaos, consumidos pelo mesmo navegador,
    com nomes diferentes para a mesma coisa. Foi assim que a arvore de
    categorias de efeito chegou vazia na interface (ver item 43).
    """
    itens: List[Dict[str, Any]] = []
    for categoria, rotulo in CATEGORIAS:
        for transicao in TRANSITIONS.values():
            if transicao.categoria != categoria:
                continue
            itens.append(
                {
                    "id": transicao.id,
                    "label": transicao.label,
                    "category": categoria,
                    "categoryLabel": rotulo,
                    "direcoes": list(transicao.direcoes),
                    "defaultDirection": transicao.padrao,
                    "easing": any(
                        direcao in transicao.expr for direcao in transicao.direcoes
                    ),
                    "params": [
                        {
                            "key": param.key,
                            "label": param.label,
                            "min": param.minimo,
                            "max": param.maximo,
                            "default": param.padrao,
                        }
                        for param in transicao.params
                    ],
                }
            )
    return itens


def list_by_category() -> List[Dict[str, Any]]:
    """As doze categorias com as transicoes de cada uma (ordem do plano)."""
    return [
        {
            "id": categoria,
            "label": rotulo,
            "transitionIds": [
                transicao.id
                for transicao in TRANSITIONS.values()
                if transicao.categoria == categoria
            ],
        }
        for categoria, rotulo in CATEGORIAS
    ]
