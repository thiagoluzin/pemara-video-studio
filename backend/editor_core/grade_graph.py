"""Camada global de correcao de cor (Onda 7).

Este modulo e **puro**: nao toca disco, nao chama FFmpeg e nao depende do
resto do nucleo. Recebe o descritor de ajuste e devolve strings de filtro
-- da para provar que a composicao esta certa comparando a string gerada
(`tests/test_grade_graph.py`) sem renderizar nada.

Diferenca para o efeito de clipe (`render_graph.effects_filter`): o efeito
de clipe mora no clipe e vale para aquele trecho; a grade mora no PROJETO
e vale para o video inteiro. E a mesma ideia do "adjustment layer" do
CapCut/Premiere: uma camada sobre tudo, sem editar clipe por clipe.

Onde entra na cadeia: DEPOIS do video montado e das sobreposicoes, ANTES
do `drawtext`. O texto e a unica camada que precisa ficar intacta --
legenda desfocada ou escurecida e legenda ilegivel.

Os valores seguem a mesma escala dos efeitos de clipe (ver
`render_graph.EFFECT_RANGES`) para que um preset e um efeito manual
signifiquem a mesma coisa: brilho -1..1 (0 = neutro), contraste e
saturacao 0..2 (1 = neutro), temperatura -1..1, desfoque 0..8,
vinheta 0..1. Nitidez e nova: 0..1.5 (0 = neutro).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .color_graph import (
    color_management_filters,
    curves_filter,
    hsl_secondary_filters,
    lut_filters,
    normalize_color_management,
    normalize_curves,
    normalize_hsl_secondary,
    normalize_wheels,
    wheels_filters,
)
from .render_graph import clamp, fmt, num

__all__ = [
    "GRADE_DEFAULTS",
    "GRADE_FIELD_KEYS",
    "GRADE_PRESET_LABELS",
    "GRADE_PRESETS",
    "TONE_MAP_MODES",
    "GRADE_RANGES",
    "GRADE_UI",
    "build_grade_filters",
    "grade_fields",
    "grade_is_neutral",
    "grade_payload",
    "grade_to_ui",
    "normalize_grade",
    "ui_to_grade",
]

GRADE_FIELD_KEYS: Tuple[str, ...] = (
    "exposure",
    "brightness",
    "contrast",
    "saturation",
    "temperature",
    "blur",
    "sharpen",
    "vignette",
)

# `enabled` desliga a camada sem apagar os valores: o usuario compara o
# antes/depois sem perder o que ajustou.
GRADE_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "exposure": 0.0,
    "brightness": 0.0,
    "contrast": 1.0,
    "saturation": 1.0,
    "temperature": 0.0,
    "blur": 0.0,
    "sharpen": 0.0,
    "vignette": 0.0,
}

GRADE_RANGES: Dict[str, Tuple[float, float]] = {
    "exposure": (-3.0, 3.0),
    "brightness": (-1.0, 1.0),
    "contrast": (0.0, 2.0),
    # 2.0 (e nao os 3.0 do `eq`) de proposito: acima disso a imagem vira
    # desenho animado. O efeito de clipe continua livre para exagerar.
    "saturation": (0.0, 2.0),
    "temperature": (-1.0, 1.0),
    "blur": (0.0, 8.0),
    "sharpen": (0.0, 1.5),
    "vignette": (0.0, 1.0),
}

# Itens 47/50/51/52: blocos de cor opcionais. Ausentes = neutros, entao um
# projeto antigo nao muda de comportamento e `normalize_grade({})` continua
# igual a antes.
COLOR_BLOCK_KEYS: Tuple[str, ...] = (
    "colorManagement",
    "curves",
    "wheels",
    "hslSecondary",
    "lut",
)


def _normalize_lut(raw: Any) -> Optional[Dict[str, Any]]:
    """Bloco de LUT de entrada (item 208): caminho do .cube + intensidade."""
    fonte = raw if isinstance(raw, dict) else {}
    caminho = str(fonte.get("path") or "").strip()
    if not caminho:
        return None
    intensidade = clamp(num(fonte.get("intensity"), 1.0), 0.0, 1.0)
    result={"path": caminho[:1024], "intensity": round(intensidade, 4)}
    if fonte.get('name'):result['name']=str(fonte['name'])[:160]
    digest=str(fonte.get('sha256') or '')
    if len(digest)==64 and all(c in '0123456789abcdef' for c in digest):result['sha256']=digest
    return result

# Item 48: tone mapping. Normaliza HDR/LOG/gamut para SDR (Rec.709).
TONE_MAP_MODES: Tuple[str, ...] = ("none", "hdr_to_sdr", "log_to_709", "wide_to_sdr")
_TONE_MAP_CHAIN: Dict[str, str] = {
    "hdr_to_sdr": (
        "setparams=color_primaries=bt2020:color_trc=smpte2084:"
        "colorspace=bt2020nc:range=tv,"
        "zscale=transfer=linear:npl=100,tonemap=hable:desat=0,"
        "zscale=transfer=bt709:primaries=bt709:matrix=bt709:range=tv,format=yuv420p"
    ),
    "log_to_709": (
        "setparams=color_primaries=bt709:color_trc=bt709:"
        "colorspace=bt709:range=tv,"
        "zscale=transfer=linear:npl=100,tonemap=hable:desat=0,"
        "zscale=transfer=bt709:primaries=bt709:matrix=bt709:range=tv,format=yuv420p"
    ),
    "wide_to_sdr": (
        "setparams=color_primaries=bt2020:color_trc=bt709:"
        "colorspace=bt2020nc:range=tv,"
        "zscale=transfer=bt709:primaries=bt709:matrix=bt709:range=tv,format=yuv420p"
    ),
}


# Campo -> (rotulo, minimo, maximo) na escala da INTERFACE (porcentagem).
# O frontend manda porcentagem e converte; o backend guarda sempre a escala
# do FFmpeg. Assim um projeto salvo continua valido se a interface mudar.
GRADE_UI: Dict[str, Tuple[str, float, float]] = {
    "exposure": ("Exposição", -3.0, 3.0),
    "brightness": ("Brilho", -100.0, 100.0),
    "contrast": ("Contraste", -100.0, 100.0),
    "saturation": ("Saturação", -100.0, 100.0),
    "temperature": ("Temperatura", -100.0, 100.0),
    "blur": ("Desfoque", 0.0, 100.0),
    "sharpen": ("Nitidez", 0.0, 100.0),
    "vignette": ("Vinheta", 0.0, 100.0),
}

# A conversao entre as duas escalas e linear e derivada de GRADE_UI +
# GRADE_RANGES (ver `ui_to_grade`): nao existe uma terceira tabela de
# fatores para sair de sincronia com estas duas.

# Presets. `neutro` e o reset -- os demais sao pontos de partida, o usuario
# sempre pode mexer nos sliders depois. Nenhum preset mexe em `enabled`:
# aplicar um preset liga a camada, mas desligar continua sendo um clique.
GRADE_PRESETS: Dict[str, Dict[str, float]] = {
    "neutro": {
        "exposure": 0.0,
        "brightness": 0.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "temperature": 0.0,
        "blur": 0.0,
        "sharpen": 0.0,
        "vignette": 0.0,
    },
    "cinema": {
        "exposure": 0.0,
        "brightness": -0.04,
        "contrast": 1.22,
        "saturation": 0.86,
        "temperature": -0.18,
        "blur": 0.0,
        "sharpen": 0.25,
        "vignette": 0.4,
    },
    "vibrante": {
        "exposure": 0.0,
        "brightness": 0.04,
        "contrast": 1.18,
        "saturation": 1.45,
        "temperature": 0.08,
        "blur": 0.0,
        "sharpen": 0.3,
        "vignette": 0.0,
    },
    "quente": {
        "exposure": 0.0,
        "brightness": 0.05,
        "contrast": 1.06,
        "saturation": 1.12,
        "temperature": 0.45,
        "blur": 0.0,
        "sharpen": 0.0,
        "vignette": 0.15,
    },
    "frio": {
        "exposure": 0.0,
        "brightness": 0.0,
        "contrast": 1.08,
        "saturation": 0.95,
        "temperature": -0.45,
        "blur": 0.0,
        "sharpen": 0.1,
        "vignette": 0.15,
    },
    "preto_e_branco": {
        "exposure": 0.0,
        "brightness": 0.0,
        "contrast": 1.15,
        "saturation": 0.0,
        "temperature": 0.0,
        "blur": 0.0,
        "sharpen": 0.2,
        "vignette": 0.1,
    },
    "desbotado": {
        "exposure": 0.0,
        "brightness": 0.12,
        "contrast": 0.85,
        "saturation": 0.7,
        "temperature": 0.12,
        "blur": 0.0,
        "sharpen": 0.0,
        "vignette": 0.0,
    },
    "sonho": {
        "exposure": 0.0,
        "brightness": 0.08,
        "contrast": 0.95,
        "saturation": 1.1,
        "temperature": 0.2,
        "blur": 1.2,
        "sharpen": 0.0,
        "vignette": 0.25,
    },
}

GRADE_PRESET_LABELS: Dict[str, str] = {
    "neutro": "Neutro (sem ajuste)",
    "cinema": "Cinema",
    "vibrante": "Vibrante",
    "quente": "Quente",
    "frio": "Frio",
    "preto_e_branco": "Preto e branco",
    "desbotado": "Desbotado",
    "sonho": "Sonho",
}


def normalize_grade(raw: Any) -> Dict[str, Any]:
    """Limpa a camada global de cor.

    Nunca levanta: um valor invalido nao pode impedir o render nem a
    leitura do projeto. O que estiver fora de faixa e trazido para dentro.
    """
    source = raw if isinstance(raw, dict) else {}
    result: Dict[str, Any] = {"enabled": bool(source.get("enabled"))}
    for key, default in GRADE_DEFAULTS.items():
        if key == "enabled":
            continue
        low, high = GRADE_RANGES[key]
        result[key] = round(clamp(num(source.get(key), default), low, high), 4)
    # Item 48: tone mapping (string). Desconhecido cai em "none".
    tone = str(source.get("toneMap") or "none").strip().lower()
    result["toneMap"] = tone if tone in TONE_MAP_MODES else "none"
    # Itens 47/50/51/52: blocos de cor. So entram quando ha algo a fazer, para
    # nao poluir o projeto (e os projetos antigos continuarem identicos).
    cm = normalize_color_management(source.get("colorManagement"))
    if (
        cm["enabled"]
        or cm.get('version') in (2, 3)
        or cm["input"] != "bt709"
        or cm["working"] != "bt709"
        or cm["output"] != "bt709"
        or cm["toneMap"] != "none"
    ):
        result["colorManagement"] = cm
    curvas = normalize_curves(source.get("curves"))
    if curves_filter(curvas):
        result["curves"] = {canal: pontos for canal, pontos in curvas.items() if pontos}
    rodas = normalize_wheels(source.get("wheels"))
    if any(abs(v) > 1e-6 for faixa in rodas.values() for v in faixa.values()):
        result["wheels"] = rodas
    hsl = normalize_hsl_secondary(source.get("hslSecondary"))
    if any(abs(v) > 1e-6 for faixa in hsl.values() for v in faixa.values()):
        result["hslSecondary"] = hsl
    lut = _normalize_lut(source.get("lut"))
    if lut:
        result["lut"] = lut
    return result


def grade_is_neutral(grade: Any) -> bool:
    """True quando nao ha nada a fazer (camada desligada ou tudo neutro)."""
    clean = normalize_grade(grade)
    if not clean["enabled"]:
        return True
    if clean.get("toneMap") not in (None, "none"):
        return False
    if any(key in clean for key in COLOR_BLOCK_KEYS):
        return False
    return all(abs(clean[key] - GRADE_DEFAULTS[key]) < 1e-6 for key in GRADE_FIELD_KEYS)


def ui_to_grade(key: str, value: Any) -> float:
    """Porcentagem da interface -> escala do FFmpeg (mapa linear).

    O neutro da interface e sempre 0 (inclusive para contraste e saturacao,
    cujo neutro no FFmpeg e 1): ninguem espera que o meio de um slider de
    saturacao seja 1.
    """
    low, high = GRADE_RANGES[key]
    _, ui_min, ui_max = GRADE_UI[key]
    percent = clamp(num(value, 0.0), ui_min, ui_max)
    ratio = (percent - ui_min) / (ui_max - ui_min)
    return round(clamp(low + ratio * (high - low), low, high), 4)


def grade_to_ui(key: str, value: Any) -> float:
    """Escala do FFmpeg -> porcentagem da interface (inverso de `ui_to_grade`)."""
    low, high = GRADE_RANGES[key]
    _, ui_min, ui_max = GRADE_UI[key]
    base = clamp(num(value, GRADE_DEFAULTS[key]), low, high)
    ratio = (base - low) / (high - low)
    return round(ui_min + ratio * (ui_max - ui_min), 2)


def grade_fields() -> List[Dict[str, Any]]:
    """Descricao dos controles para o painel montar os sliders."""
    fields: List[Dict[str, Any]] = []
    for key in GRADE_FIELD_KEYS:
        label, ui_min, ui_max = GRADE_UI[key]
        low, high = GRADE_RANGES[key]
        fields.append(
            {
                "key": key,
                "label": label,
                "min": ui_min,
                "max": ui_max,
                "step": 0.1 if key=='exposure' else 1.0,
                "unit": "EV" if key=='exposure' else "%",
                "default": grade_to_ui(key, GRADE_DEFAULTS[key]),
                "range": [low, high],
            }
        )
    return fields


def build_grade_filters(
    grade: Any,
    label_in: str,
    label_out: str = "vgrade",
) -> Tuple[List[str], str]:
    """Monta a cadeia de filtros da camada global.

    Devolve (filtros, rotulo_de_saida). Sem nada a fazer, devolve a lista
    vazia e o rotulo de entrada -- assim quem chama nao precisa de `if`.

    Ordem: `eq` (brilho/contraste/saturacao, um filtro so) -> `colorbalance`
    (temperatura) -> `gblur` -> `unsharp` -> `vignette`. A vinheta entra por
    ultimo porque escurecer a borda DEPOIS de nitidez e desfoque evita que
    o filtro de nitidez realce o ruido justamente na borda escurecida.
    """
    clean = normalize_grade(grade)
    if grade_is_neutral(clean):
        return [], label_in

    eq_parts: List[str] = []
    if abs(clean["brightness"]) > 1e-6:
        eq_parts.append(f"brightness={fmt(clean['brightness'])}")
    if abs(clean["contrast"] - 1.0) > 1e-6:
        eq_parts.append(f"contrast={fmt(clean['contrast'])}")
    if abs(clean["saturation"] - 1.0) > 1e-6:
        eq_parts.append(f"saturation={fmt(clean['saturation'])}")

    pieces: List[str] = []
    # Item 48: o tone mapping vem PRIMEIRO -- normaliza a entrada para 709
    # antes de qualquer ajuste criativo. Item 47: quando ha o bloco de
    # gerenciamento de cor, ele manda (inclui o proprio tone map).
    cm = clean.get("colorManagement")
    if cm and cm.get('version') in (2, 3):
        pass  # Technical input conversion is applied per source by render.py.
    elif cm:
        pieces.extend(color_management_filters(cm))
    else:
        tom = str(clean.get("toneMap") or "none")
        if tom in _TONE_MAP_CHAIN:
            pieces.append(_TONE_MAP_CHAIN[tom])
    if abs(clean['exposure'])>1e-6:
        pieces.append(f"exposure=exposure={fmt(clean['exposure'])}:black=0")
    if eq_parts:
        pieces.append("eq=" + ":".join(eq_parts))
    # Item 50: curvas (master + RGB).
    curvas = clean.get("curves")
    if curvas:
        filtro_curvas = curves_filter(curvas)
        if filtro_curvas:
            pieces.append(filtro_curvas)
    # Item 51: rodas de cor (lift/gamma/gain -> colorbalance).
    rodas = clean.get("wheels")
    if rodas:
        filtro_rodas = wheels_filters(rodas)
        if filtro_rodas:
            pieces.append(filtro_rodas)
    # Item 52: HSL secondary (um huesaturation por faixa).
    hsl = clean.get("hslSecondary")
    if hsl:
        pieces.extend(hsl_secondary_filters(hsl))
    if abs(clean["temperature"]) > 1e-6:
        # Valor positivo aquece (mais vermelho, menos azul), igual ao efeito
        # de clipe: um preset e um ajuste manual tem de significar o mesmo.
        #
        # Sombras, medios e altos (rs/rm/rh), nao so sombras: o `rs` do
        # colorbalance pesa pela luminosidade, e num quadro de tom medio o
        # peso da sombra e ~0 -- o filtro saia sem efeito visivel nenhum.
        quente = fmt(clean["temperature"] * 0.5)
        frio = fmt(-clean["temperature"] * 0.5)
        pieces.append(
            f"colorbalance=rs={quente}:rm={quente}:rh={quente}"
            f":bs={frio}:bm={frio}:bh={frio}"
        )
    if clean["blur"] > 1e-6:
        # `gblur` rejeita sigma 0: so entra quando ha o que desfocar.
        pieces.append(f"gblur=sigma={fmt(clean['blur'])}")
    if clean["sharpen"] > 1e-6:
        pieces.append(f"unsharp=5:5:{fmt(clean['sharpen'])}:5:5:0.0")
    if clean["vignette"] > 1e-6:
        angle = fmt(clamp(clean["vignette"], 0.0, 1.0) * (math.pi / 4))
        pieces.append(f"vignette=angle={angle}")
    lut = clean.get("lut")
    if not pieces and not lut:
        return [], label_in
    # O padrao e uma unica cadeia rotulada; a LUT (item 208) pode exigir um
    # ramo proprio (split+blend quando a intensidade e parcial), entao ela
    # entra como um segundo filtro rotulado.
    filtros: List[str] = []
    atual = label_in
    if pieces:
        filtros.append(f"[{atual}]" + ",".join(pieces) + f"[{label_out}]")
        atual = label_out
    if lut:
        intermediario = f"{label_out}lut" if atual == label_out else label_out
        filtros.extend(
            lut_filters(
                lut["path"],
                intensity=lut["intensity"],
                video_label=f"[{atual}]",
                prefix="vlut",
                out_label=f"[{intermediario}]",
            )
        )
        atual = intermediario
    return filtros, atual


def grade_payload(grade: Any) -> Dict[str, Any]:
    """Grade em escala do FFmpeg + a mesma grade em escala de interface.

    O painel precisa das duas: a primeira vai no PATCH, a segunda posiciona
    os sliders. Devolver as duas evita que o frontend reimplemente a
    conversao (e erre por conta propria).
    """
    clean = normalize_grade(grade)
    return {
        **clean,
        "ui": {key: grade_to_ui(key, clean[key]) for key in GRADE_FIELD_KEYS},
    }
