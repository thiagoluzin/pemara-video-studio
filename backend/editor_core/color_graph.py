"""Itens 47-57: o motor de cor completo (o que faltava do painel Lumetri).

`grade_graph.py` cobre a correcao BASICA (brilho, contraste, saturacao,
temperatura, desfoque, nitidez, vinheta). Aqui entram os paineis que
faltavam:

======  ====================================================
47      Color Management: espaco de entrada / trabalho / saida
48      Tone Mapping (HDR -> SDR) com escolha de algoritmo
50      Curvas (master + RGB)
51      Rodas de cor (lift / gamma / gain)
52      HSL Secondary (seis faixas de cor)
54      LUT (arquivo .cube)
55      Color Match (casamento por ganhos medidos)
56      Scopes (waveform, parade, vectorscope, histograma)
57      Comparison View (split, wipe, lado a lado)
======  ====================================================

Modulo PURO, com uma excecao declarada: `average_rgb` chama o FFmpeg para
medir a cor media de um quadro. Tudo o mais so monta string.

Duas decisoes que valem registro:

1. **Rodas de cor viram UM `colorbalance`.** O filtro ja tem nove campos --
   sombras (`rs`/`gs`/`bs`), medios (`rm`/`gm`/`bm`) e altos
   (`rh`/`gh`/`bh`) -- que sao exatamente lift/gamma/gain. Nao ha por que
   inventar `colorlevels` para isso.
2. **HSL Secondary vira um `huesaturation` POR FAIXA.** O filtro aceita
   selecionar quais cores ele afeta (`colors=r+y+...`), mas so um ajuste
   por vez; seis faixas independentes exigem seis filtros.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

__all__ = [
    "COMPARE_MODES",
    "CURVE_CHANNELS",
    "HSL_BANDS",
    "SCOPE_KINDS",
    "TONE_MAP_ALGOS",
    "WHEEL_BANDS",
    "average_rgb",
    "color_management_filters",
    "color_match_filters",
    "color_match_gains",
    "comparison_filters",
    "curves_filter",
    "hsl_secondary_filters",
    "lut_filters",
    "normalize_color_management",
    "normalize_curves",
    "normalize_hsl_secondary",
    "normalize_wheels",
    "scopes_filters",
    "wheels_filters",
]

CURVE_CHANNELS: Tuple[str, ...] = ("master", "red", "green", "blue")
WHEEL_BANDS: Tuple[str, ...] = ("lift", "gamma", "gain")
HSL_BANDS: Tuple[str, ...] = ("red", "yellow", "green", "cyan", "blue", "magenta")
SCOPE_KINDS: Tuple[str, ...] = ("waveform", "parade", "vectorscope", "histogram")
COMPARE_MODES: Tuple[str, ...] = ("split", "wipe", "side_by_side")
TONE_MAP_ALGOS: Tuple[str, ...] = ("none", "linear", "gamma", "clip", "reinhard", "hable", "mobius")

# Letra de cada faixa no `colors=` do huesaturation.
_HSL_LETRA = {
    "red": "r", "yellow": "y", "green": "g",
    "cyan": "c", "blue": "b", "magenta": "m",
}

# Espacos que o `iall`/`all` do `colorspace` aceita (conferido no build com
# `ffmpeg -h filter=colorspace`). Sao os nomes do `all`, NAO os do `space`:
# `bt2020nc` existe no `space` e derruba o filtro no `all`.
COLOR_SPACES: Tuple[str, ...] = (
    "bt470m", "bt470bg", "bt601-6-525", "bt601-6-625",
    "bt709", "smpte170m", "smpte240m", "bt2020",
)

# O `trc`/`itrc` NAO usa os mesmos nomes do `all`: `itrc=bt2020` e recusado
# ("Invalid argument"). `bt2020-10` é a transferência SDR BT.2020; não PQ.
# PQ/HLG são interpretados explicitamente pelo pipeline v2 antes da composição.
TRC_POR_ESPACO: Dict[str, str] = {
    "bt470m": "gamma22",
    "bt470bg": "gamma28",
    "bt601-6-525": "smpte170m",
    "bt601-6-625": "bt470bg",
    "bt709": "bt709",
    "smpte170m": "smpte170m",
    "smpte240m": "smpte240m",
    "bt2020": "bt2020-10",
}

MAX_PONTOS_CURVA = 16


def _num(valor: Any, padrao: float) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return padrao


def _clamp(valor: float, baixo: float, alto: float) -> float:
    return max(baixo, min(alto, valor))


def _fmt(valor: float) -> str:
    return f"{valor:.4f}".rstrip("0").rstrip(".") or "0"


# ----------------------------------------------------------------------
# 50 -- curvas
# ----------------------------------------------------------------------
def normalize_curves(raw: Any) -> Dict[str, List[Tuple[float, float]]]:
    """Pontos de curva por canal, sempre ordenados por X e dentro de 0..1.

    Ponto fora de ordem ou fora da faixa estragaria o filtro inteiro: o
    `curves` recusa e a exportacao cai. Aqui nada passa.
    """
    fonte = raw if isinstance(raw, dict) else {}
    saida: Dict[str, List[Tuple[float, float]]] = {}
    for canal in CURVE_CHANNELS:
        pontos: List[Tuple[float, float]] = []
        cru = fonte.get(canal)
        if isinstance(cru, (list, tuple)):
            for ponto in cru[:MAX_PONTOS_CURVA]:
                if isinstance(ponto, (list, tuple)) and len(ponto) >= 2:
                    pontos.append(
                        (
                            round(_clamp(_num(ponto[0], 0.0), 0.0, 1.0), 4),
                            round(_clamp(_num(ponto[1], 0.0), 0.0, 1.0), 4),
                        )
                    )
        pontos.sort(key=lambda p: p[0])
        saida[canal] = pontos
    return saida


def curves_filter(raw: Any) -> Optional[str]:
    """`curves` com os canais que tiverem pontos. None se nao houver nenhum."""
    canais = normalize_curves(raw)
    partes = []
    for canal in CURVE_CHANNELS:
        pontos = canais[canal]
        if len(pontos) < 2:
            # Um ponto so nao e curva: o filtro nao teria por onde passar.
            continue
        # A identidade (0/0 1/1) nao muda pixel nenhum: fica de fora.
        if canal == "master" and pontos == [(0.0, 0.0), (1.0, 1.0)]:
            continue
        expressao = " ".join(f"{_fmt(x)}/{_fmt(y)}" for x, y in pontos)
        partes.append(f"{canal}='{expressao}'")
    if not partes:
        return None
    return "curves=" + ":".join(partes)


# ----------------------------------------------------------------------
# 51 -- rodas de cor (lift / gamma / gain)
# ----------------------------------------------------------------------
def normalize_wheels(raw: Any) -> Dict[str, Dict[str, float]]:
    """Lift/gamma/gain, cada um com R/G/B em -1..1 (0 = neutro)."""
    fonte = raw if isinstance(raw, dict) else {}
    saida: Dict[str, Dict[str, float]] = {}
    for faixa in WHEEL_BANDS:
        valores = fonte.get(faixa) if isinstance(fonte.get(faixa), dict) else {}
        saida[faixa] = {
            canal: round(_clamp(_num(valores.get(canal), 0.0), -1.0, 1.0), 4)
            for canal in ("r", "g", "b")
        }
    return saida


def wheels_filters(raw: Any) -> Optional[str]:
    """UM `colorbalance` com as nove posicoes (lift/gamma/gain x RGB).

    A escala da interface (-1..1) vira -1..1 no `colorbalance`, que e a
    faixa que ele aceita -- sem conversao, sem surpresa.
    """
    rodas = normalize_wheels(raw)
    campos: List[str] = []
    for faixa, prefixo in (("lift", "s"), ("gamma", "m"), ("gain", "h")):
        for canal in ("r", "g", "b"):
            valor = rodas[faixa][canal]
            if abs(valor) > 1e-6:
                campos.append(f"{canal}{prefixo}={_fmt(valor)}")
    if not campos:
        return None
    return "colorbalance=" + ":".join(campos)


# ----------------------------------------------------------------------
# 52 -- HSL secondary
# ----------------------------------------------------------------------
def normalize_hsl_secondary(raw: Any) -> Dict[str, Dict[str, float]]:
    """Seis faixas; cada uma com hue (-180..180), sat e luz (-1..1)."""
    fonte = raw if isinstance(raw, dict) else {}
    saida: Dict[str, Dict[str, float]] = {}
    for faixa in HSL_BANDS:
        valores = fonte.get(faixa) if isinstance(fonte.get(faixa), dict) else {}
        saida[faixa] = {
            "hue": round(_clamp(_num(valores.get("hue"), 0.0), -180.0, 180.0), 3),
            "saturation": round(_clamp(_num(valores.get("saturation"), 0.0), -1.0, 1.0), 4),
            "lightness": round(_clamp(_num(valores.get("lightness"), 0.0), -1.0, 1.0), 4),
        }
    return saida


def hsl_secondary_filters(raw: Any) -> List[str]:
    """Um `huesaturation` por faixa que tenha ajuste.

    `colors=` e o que faz o filtro valer so para aquela faixa: sem ele o
    ajuste viraria uma correcao global, que e outro painel.
    """
    faixas = normalize_hsl_secondary(raw)
    filtros: List[str] = []
    for faixa in HSL_BANDS:
        valores = faixas[faixa]
        if (
            abs(valores["hue"]) < 1e-6
            and abs(valores["saturation"]) < 1e-6
            and abs(valores["lightness"]) < 1e-6
        ):
            continue
        filtros.append(
            f"huesaturation=hue={_fmt(valores['hue'])}"
            f":saturation={_fmt(valores['saturation'])}"
            f":intensity={_fmt(valores['lightness'])}"
            f":colors={_HSL_LETRA[faixa]}"
        )
    return filtros


# ----------------------------------------------------------------------
# 47/48 -- gerenciamento de cor e tone mapping
# ----------------------------------------------------------------------
def normalize_color_management(raw: Any) -> Dict[str, Any]:
    """Legacy descriptors remain tolerant; explicit pipeline v2/v3 is strict."""
    fonte = raw if isinstance(raw, dict) else {}
    if fonte.get('version') in (2, 3) or (
        'version' not in fonte
        and any(k in fonte for k in ('inputTransfer', 'inputRange', 'outputTransfer', 'gamutCompression'))
    ):
        from .color_pipeline import normalize_pipeline
        return normalize_pipeline(fonte)
    if fonte.get('version') not in (None, 1):
        raise ValueError('Versão de gerenciamento de cor não suportada.')

    def espaco(campo: str, padrao: str) -> str:
        valor = str(fonte.get(campo) or padrao).strip().lower()
        return valor if valor in COLOR_SPACES else padrao

    algoritmo = str(fonte.get("toneMap") or "none").strip().lower()
    if algoritmo not in TONE_MAP_ALGOS:
        algoritmo = "none"
    return {
        "enabled": bool(fonte.get("enabled", False)),
        "input": espaco("input", "bt709"),
        "working": espaco("working", "bt709"),
        "output": espaco("output", "bt709"),
        "toneMap": algoritmo,
        "toneMapParam": round(_clamp(_num(fonte.get("toneMapParam"), 1.0), 0.01, 100.0), 4),
    }


def color_management_filters(raw: Any) -> List[str]:
    """`colorspace` para os espacos e a cadeia de `tonemap` para HDR.

    O tone mapping exige luz LINEAR na entrada: sem o `trc=linear` antes, o
    `tonemap` opera em gama e o resultado sai lavado. Depois volta para o
    espaco de saida.

    O descritor legado usa `colorspace`. A antiga investigação de `zscale`
    sem parâmetros suficientes não restringe o pipeline v2: este interpreta
    matriz/faixa/transferência explícitas e usa float linear, antes dos clipes.

    **O `iall`/`all` e obrigatorio.** `colorspace=itrc=bt709:trc=linear`
    sozinho da "Error opening output files: Invalid argument": sem espaco
    explicito o filtro monta uma configuracao invalida.
    """
    cfg = normalize_color_management(raw)
    if not cfg["enabled"]:
        return []
    if cfg.get('version') in (2, 3):
        from .color_pipeline import resolve_profile,source_filters
        return source_filters(resolve_profile({},cfg),cfg)
    if cfg["toneMap"] == "none":
        if cfg["input"] == cfg["working"] == cfg["output"]:
            return []
        return [f"colorspace=iall={cfg['input']}:all={cfg['output']}"]
    return [
        f"colorspace=iall={cfg['input']}:all={cfg['working']}"
        f":itrc={TRC_POR_ESPACO[cfg['input']]}:trc=linear",
        f"tonemap=tonemap={cfg['toneMap']}:param={_fmt(cfg['toneMapParam'])}",
        f"colorspace=iall={cfg['working']}:all={cfg['output']}"
        f":itrc=linear:trc={TRC_POR_ESPACO[cfg['output']]}",
    ]


# ----------------------------------------------------------------------
# 54 -- LUT
# ----------------------------------------------------------------------
def lut_filters(
    path: Any,
    *,
    intensity: float = 1.0,
    video_label: str = "[0]",
    prefix: str = "lut",
    out_label: str = "[saida]",
) -> List[str]:
    """`lut3d` com o arquivo .cube.

    O `:` do drive quebraria o filtro ("No option name near ..."), entao o
    caminho vai com o dois-pontos escapado e entre aspas, igual ao
    `fontfile` do drawtext.

    Intensidade < 1 mistura a LUT com a imagem ORIGINAL: para isso o quadro
    e dividido em dois ramos (o `blend` precisa de duas entradas) e o
    `all_opacity` faz a mistura.
    """
    if not path:
        return []
    texto = str(Path(str(path)))
    if not texto:
        return []
    # UM backslash antes do dois-pontos, dentro de aspas simples: medido --
    # com dois backslashes, `lut3d` da "Error opening output files: Invalid
    # argument"; sem escape nenhum, tambem.
    texto=texto.replace('\\','/')
    option=''.join('\\'+c if c in "\\':" else c for c in texto)
    seguro=''.join('\\'+c if c in "\\'[],;" else c for c in option)
    aplica = f"lut3d=file={seguro}"
    mistura = _clamp(_num(intensity, 1.0), 0.0, 1.0)
    if mistura >= 1.0:
        return [f"{video_label}{aplica}{out_label}"]
    return [
        f"{video_label}split=2[{prefix}a][{prefix}b]",
        f"[{prefix}b]{aplica}[{prefix}cor]",
        f"[{prefix}cor][{prefix}a]blend=all_mode=normal"
        f":all_opacity={_fmt(mistura)}{out_label}",
    ]


# ----------------------------------------------------------------------
# 55 -- color match
# ----------------------------------------------------------------------
def color_match_gains(
    origem: Sequence[float], referencia: Sequence[float], *, forca: float = 1.0
) -> Dict[str, float]:
    """Ganhos por canal que levam a cor media de `origem` ate `referencia`.

    Ganho = referencia/origem, com protecao contra divisao por zero e
    limite em 0.25..4 (fora disso o casamento vira um estouro de cor).
    `forca` interpola entre "nao mexe" (0) e "casamento cheio" (1).
    """
    mistura = _clamp(_num(forca, 1.0), 0.0, 1.0)
    saida: Dict[str, float] = {}
    for indice, canal in enumerate(("r", "g", "b")):
        a = max(1.0, _num(origem[indice] if indice < len(origem) else None, 1.0))
        b = max(1.0, _num(referencia[indice] if indice < len(referencia) else None, a))
        ganho = _clamp(b / a, 0.25, 4.0)
        saida[canal] = round(1.0 + (ganho - 1.0) * mistura, 4)
    return saida


def color_match_filters(
    origem: Sequence[float], referencia: Sequence[float], *, forca: float = 1.0
) -> Optional[str]:
    """Measured RGB ratios applied uniformly to the source channels."""
    ganhos = color_match_gains(origem, referencia, forca=forca)
    campos = []
    for canal in ("r", "g", "b"):
        if abs(ganhos[canal]-1)>1e-6:
            campos.append(f"{canal}='val*{_fmt(ganhos[canal])}'")
    if not campos:
        return None
    return "lutrgb=" + ":".join(campos)


def average_rgb(ffmpeg: str, source: Path, *, at: float = 0.0, cancel_event=None) -> Tuple[float, float, float]:
    """Cor MEDIA do quadro em `at` segundos (0..255 por canal).

    Converte primeiro para RGB, reduz por área a64x64 e calcula a média.
    Evita a quantização do caminho1x1 do scaler. É a única função que executa
    algo -- as outras so montam string.
    """
    from engines.media.process import run_media_process
    proc = run_media_process(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, float(at)):.3f}", "-i", str(source),
            "-frames:v", "1", "-vf", "format=rgb24,scale=64:64:flags=area", "-pix_fmt", "rgb24",
            "-f", "rawvideo", "-",
        ],
        timeout=30,cancel_event=cancel_event,
    )
    if proc.returncode != 0 or len(proc.stdout) != 64*64*3:
        raise RuntimeError("Nao consegui medir a cor media do quadro.")
    return tuple(sum(proc.stdout[channel::3])/(64*64) for channel in range(3))


# ----------------------------------------------------------------------
# 56 -- scopes
# ----------------------------------------------------------------------
def scopes_filters(kind: Any = "waveform") -> List[str]:
    """Filtros que desenham o scope. `parade` e o waveform em tres faixas."""
    chave = str(kind or "waveform").strip().lower()
    if chave not in SCOPE_KINDS:
        raise ValueError(f"Scope desconhecido: {kind}. Use {list(SCOPE_KINDS)}.")
    if chave == "waveform":
        return ["waveform=display=stack:intensity=0.08"]
    if chave == "parade":
        return ["waveform=display=parade:intensity=0.08"]
    if chave == "vectorscope":
        return ["vectorscope=mode=color3:intensity=0.006"]
    return ["histogram=display_mode=stack:levels_mode=linear"]


# ----------------------------------------------------------------------
# 57 -- comparison view
# ----------------------------------------------------------------------
def comparison_filters(
    mode: Any = "split",
    *,
    position: float = 0.5,
    original_label: str = "[0]",
    graded_label: str = "[1]",
    out_label: str = "[saida]",
) -> List[str]:
    """Antes/depois numa tela so.

    * ``split`` -- metade esquerda original, metade direita corrigida;
    * ``wipe`` -- uma linha divisoria em `position` (0..1);
    * ``side_by_side`` -- os dois quadros inteiros, cada um com metade da
      largura, para comparar enquadramento alem da cor.

    `original_label` e `graded_label` precisam ter o MESMO tamanho: o
    `hstack`/`overlay` nao reescala sozinho.
    """
    chave = str(mode or "split").strip().lower()
    if chave not in COMPARE_MODES:
        raise ValueError(f"Modo de comparacao desconhecido: {mode}.")
    posicao = _clamp(_num(position, 0.5), 0.02, 0.98)
    if chave == "side_by_side":
        return [
            f"{original_label}scale=iw/2:ih[orig_meio]",
            f"{graded_label}scale=iw/2:ih[grad_meio]",
            f"[orig_meio][grad_meio]hstack=inputs=2{out_label}",
        ]
    if chave == "wipe":
        # A correcao entra por cima, recortada ate a linha divisoria.
        return [
            f"{graded_label}crop=iw*{_fmt(posicao)}:ih:0:0[grad_ate]",
            f"{original_label}null[orig_wipe]",
            f"[orig_wipe][grad_ate]overlay=x=0:y=0{out_label}",
        ]
    return [
        f"{original_label}crop=iw/2:ih:0:0[orig_esq]",
        f"{graded_label}crop=iw/2:ih:iw/2:0[grad_dir]",
        f"[orig_esq][grad_dir]hstack=inputs=2{out_label}",
    ]
