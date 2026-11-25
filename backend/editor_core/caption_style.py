"""Estilo de legenda (item 121 do plano Premiere).

Modelo de dados + builder puro de filtro FFmpeg `drawtext` estilizado.

Campos do estilo (`captionStyle`), todos opcionais (caem no default):

    font           str   caminho do .ttf/.otf ou "" (usa a fonte padrao do SO)
    fontSize       float razao da altura do video (0.055 = 5,5% da altura)
    fontColor      str   "#RRGGBB" ou "#RRGGBBAA"
    position       str   "top" | "center" | "bottom"  (ancoragem vertical)
    safeArea       bool  mantem a legenda dentro da margem de titulo (80%)
    background     bool  desenha caixa atras do texto
    backgroundColor str   "#RRGGBBAA"
    strokeWidth    int   espessura do contorno (outline) em pixels
    strokeColor    str   "#RRGGBB" ou "#RRGGBBAA"
    alignment      str   "left" | "center" | "right"
    animation      str   "none" | "fade" | "slide" | "pop"

O builder e puro (nao importa FFmpeg nem media_tools) para ser testavel sem o
ecossistema. Quem chama resolve a fonte (`font_file`) e as dimensoes do video.
"""

from __future__ import annotations

import os
import math
import re
from typing import Any, Dict, List

# Posicoes verticais relativas a altura do video (razao). O bloco de legenda e
# ancorado por baixo (y do drawtext aponta para a BASE da primeira linha).
_POSITION_RATIO = {"top": 0.08, "center": 0.46, "bottom": 0.86}

_ANIMATIONS = ("none", "fade", "slide", "pop")
_POSITIONS = ("top", "center", "bottom")
_ALIGNMENTS = ("left", "center", "right")

DEFAULT_CAPTION_STYLE: Dict[str, Any] = {
    "font": "",
    "fontSize": 0.055,
    "fontColor": "#FFFFFFFF",
    "position": "bottom",
    "safeArea": True,
    "background": True,
    "backgroundColor": "#000000B2",  # preto ~70%
    "strokeWidth": 2,
    "strokeColor": "#000000FF",
    "alignment": "center",
    "animation": "none",
}

# Nomes de cor aceitos pelo FFmpeg (av_parse_color) sem risco de parse.
_NAMED_COLORS = {
    "#000000": "black",
    "#ffffff": "white",
    "#ff0000": "red",
    "#00ff00": "green",
    "#0000ff": "blue",
    "#ffff00": "yellow",
    "#00ffff": "cyan",
    "#ff00ff": "magenta",
    "#808080": "gray",
}


# Largura media de um caractere em fonte bold sans-serif, em multiplos do
# tamanho da fonte. Estima quantos caracteres cabem numa linha.
_CHAR_WIDTH_FACTOR = 0.58
# Fracao da largura do quadro que o texto pode ocupar (margem lateral).
_TEXT_WIDTH_RATIO = 0.88


def _wrap_text(text: str, max_chars: int = 34) -> str:
    """Quebra o texto em linhas curtas."""
    words = re.split(r"\s+", " ".join((text or "").split()))
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return "\n".join(lines)


def _fontsize_ratio(preset: Dict[str, Any]) -> float:
    raw = str(preset.get("fontsize") or "").strip().lower()
    match = re.match(r"^h\s*\*\s*([0-9.]+)$", raw)
    if match:
        return float(match.group(1))
    try:
        return max(0.01, float(raw) / 1080.0)
    except ValueError:
        return 0.06


def _fit_text(
    text: str,
    preset: Dict[str, Any],
    width: int,
    height: int,
    max_height_ratio: float = 0.5,
) -> "tuple[str, int]":
    """Quebra o texto e ajusta a fonte ate caber no quadro (copia do
    algoritmo de `text_overlay`, aqui para manter `caption_style` puro e sem
    dependencia do `media_tools`)."""
    paragraphs = [" ".join(line.split()) for line in (text or "").replace('\r\n','\n').replace('\r','\n').split('\n')]
    limpo = "\n".join(paragraphs).strip()
    largura = width or 1920
    altura_video = height or 1080
    if not limpo:
        return "", max(12, int(round(altura_video * _fontsize_ratio(preset))))

    disponivel_w = largura * _TEXT_WIDTH_RATIO
    disponivel_h = altura_video * max_height_ratio
    fonte = altura_video * _fontsize_ratio(preset)

    linhas: List[str] = [limpo]
    for _ in range(16):
        max_chars = max(6, int(disponivel_w / (_CHAR_WIDTH_FACTOR * fonte)))
        linhas = "\n".join(_wrap_text(line,max_chars) for line in limpo.split('\n')).split("\n")
        ocupado = len(linhas) * fonte * 1.25
        if ocupado <= disponivel_h or fonte <= 14:
            break
        fonte *= 0.92

    maior = max((len(linha) for linha in linhas), default=0)
    if maior and maior * _CHAR_WIDTH_FACTOR * fonte > disponivel_w:
        fonte = disponivel_w / (maior * _CHAR_WIDTH_FACTOR)

    return "\n".join(linhas), max(12, int(round(fonte)))


def normalize_caption_style(value: Any) -> Dict[str, Any]:
    """Preenche defaults e forca tipos/clamps. Nunca levanta: um estilo torto
    cai no default (uma legenda ilegivel nao pode quebrar o render)."""
    src = value if isinstance(value, dict) else {}
    out: Dict[str, Any] = dict(DEFAULT_CAPTION_STYLE)

    if isinstance(src.get("font"), str):
        out["font"] = src["font"].strip()

    try:
        fs = float(src.get("fontSize", out["fontSize"]))
    except (TypeError, ValueError):
        fs = float(out["fontSize"])
    out["fontSize"] = max(0.02, min(0.25, fs))

    if _is_hex_color(src.get("fontColor")):
        out["fontColor"] = _norm_hex(src["fontColor"])
    if _is_hex_color(src.get("backgroundColor")):
        out["backgroundColor"] = _norm_hex(src["backgroundColor"])
    if _is_hex_color(src.get("strokeColor")):
        out["strokeColor"] = _norm_hex(src["strokeColor"])

    pos = str(src.get("position", out["position"])).strip().lower()
    out["position"] = pos if pos in _POSITIONS else out["position"]

    ali = str(src.get("alignment", out["alignment"])).strip().lower()
    out["alignment"] = ali if ali in _ALIGNMENTS else out["alignment"]

    anim = str(src.get("animation", out["animation"])).strip().lower()
    out["animation"] = anim if anim in _ANIMATIONS else out["animation"]

    out["safeArea"] = bool(src.get("safeArea", out["safeArea"]))
    out["background"] = bool(src.get("background", out["background"]))

    try:
        sw = int(round(float(src.get("strokeWidth", out["strokeWidth"]))))
    except (TypeError, ValueError):
        sw = int(out["strokeWidth"])
    out["strokeWidth"] = max(0, min(20, sw))

    for color in ('fontColor','backgroundColor','strokeColor'):
        out[color]=_norm_hex(out[color])

    return out


def _is_hex_color(value: Any) -> bool:
    return isinstance(value, str) and bool(
        re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", value.strip())
    )


# Mapa de nome de familia (Windows) -> arquivo em C:/Windows/Fonts. Best-effort:
# se o nome nao mapear ou o arquivo nao existir, o builder cai no Arial.
_WIN_FONT_FILES = {
    "arial": "arial.ttf",
    "verdana": "verdana.ttf",
    "times new roman": "times.ttf",
    "georgia": "georgia.ttf",
    "courier new": "cour.ttf",
    "tahoma": "tahoma.ttf",
    "trebuchet ms": "trebuc.ttf",
    "comic sans ms": "comic.ttf",
    "segoe ui": "segoeui.ttf",
    "calibri": "calibri.ttf",
    "cambria": "cambria.ttf",
    "consolas": "consol.ttf",
}


def _resolve_font_file(font_name: str) -> str:
    """Resolve um nome de fonte para um .ttf/.otf real (item 121).

    Retorna "" se nao conseguir — o builder entao usa Arial (validado).
    No Windows mapeia familias comuns; em outro SO devolve o proprio nome
    para o fontconfig tentar, mas nunca quebra o render.
    """
    name = (font_name or "").strip()
    if not name:
        return ""
    low = name.lower()
    if (low.endswith(".ttf") or low.endswith(".otf")) and os.path.exists(name):
        return name
    if os.name == "nt":
        fname = _WIN_FONT_FILES.get(low)
        if fname:
            cand = os.path.join("C:/Windows/Fonts", fname)
            if os.path.exists(cand):
                return cand
        return ""
    return name


def _norm_hex(value: str) -> str:
    value = value.strip().lower()
    if len(value) == 7:
        return value + "ff"
    return value


def _ffmpeg_color(hex_color: str) -> str:
    """Hex (#RRGGBB ou #RRGGBBAA) -> sintaxe aceita pelo FFmpeg.

    Usa o formato `0xRRGGBBAA` (8 digitos), que o `av_parse_color` aceita
    de forma consistente entre builds Windows/Linux, com ou sem alpha.
    """
    hex_color = _norm_hex(hex_color)
    rgb = hex_color[1:7]
    alpha = hex_color[7:9]
    return f"0x{rgb}{alpha}"


def _anchor_ratio(style: Dict[str, Any]) -> float:
    return _POSITION_RATIO.get(style["position"], _POSITION_RATIO["bottom"])


def _x_expression(alignment: str, safe: bool, margin_ratio: float = 0.05) -> str:
    """Expressao do eixo X para o drawtext.

    `text_w` e a largura da linha desenhada; o drawtext desenha a partir do X.
    A margem de seguranca (acao 90%) recua `margin_ratio` nas laterais.
    """
    if safe:
        limite = f"(w*{(1 - 2 * margin_ratio):.4f}-text_w)/2+w*{margin_ratio:.4f}"
    else:
        limite = "(w-text_w)/2"
    if alignment == "left":
        return limite
    if alignment == "right":
        return f"w-{limite}-text_w" if not safe else f"w*{margin_ratio:.4f}+text_w"
    # center
    return limite if not safe else "(w-text_w)/2"


def _y_base_expression(style: Dict[str, Any], height: int, block_height: int = 0) -> str:
    """Y da PRIMEIRA linha (base do texto), antes do deslocamento por linha."""
    anchor = _anchor_ratio(style)
    if style["safeArea"]:
        # Mantem a base dentro da margem de titulo (recuo de 10% em cima/baixo).
        recuo = 0.10
        if style["position"] == "top":
            base = f"h*{recuo:.4f}"
        elif style["position"] == "center":
            base = "h*0.5"
        else:  # bottom: a base fica acima do limite inferior de titulo
            base = f"h*(1-{recuo:.4f})"
    else:
        base = f"h*{anchor:.4f}"
    if block_height and style['position']=='bottom':base=f'({base})-{block_height}'
    elif block_height and style['position']=='center':base=f'({base})-{block_height}/2'
    return base


def _alpha_expression(animation: str, start: float, end: float) -> str:
    """Expressao `alpha=` para a animacao; '' = sem alpha (none)."""
    duration = max(0.1, end - start)
    fade = min(0.4, duration / 3.0)
    slide = min(0.5, duration / 3.0)
    if animation == "fade":
        return (
            f"if(lt(t-{start},{fade:.4f}),(t-{start})/{fade:.4f},"
            f"if(lt({end:.6f}-t,{fade:.4f}),({end:.6f}-t)/{fade:.4f},1))"
        )
    if animation in ("slide", "pop"):
        pop = animation == "pop"
        dur = (slide * 0.6) if pop else slide
        return (
            f"if(lt(t-{start},{dur:.4f}),(t-{start})/{dur:.4f},"
            f"if(lt({end:.6f}-t,{fade:.4f}),({end:.6f}-t)/{fade:.4f},1))"
        )
    return ""


def build_caption_filters(
    text: str,
    style: Dict[str, Any],
    *,
    text_paths: List[str],
    font_file: str = "",
    width: int = 1920,
    height: int = 1080,
    start: float = 0.0,
    end: float = 1.0,
    max_height_ratio: float = 0.35,
    escape_path: Any = None,
    enable: bool = True,
) -> List[str]:
    """Igual a `build_caption_lines`, mas recebe `text_paths` (um arquivo .txt
    por linha, ja gravado) e devolve os fragmentos `drawtext=...` prontos.

    `text_paths[i]` corresponde a `linhas[i]`. O `escape_path` prepara o
    caminho para dentro do filtergraph (padrao: `/` e `\\:` do Windows).
    """
    style = normalize_caption_style(style)
    raw = str(text or '').strip()
    if not raw:
        return []
    if not text_paths:
        return []

    fit_preset = {
        "fontsize": f"h*{style['fontSize']:.4f}",
        "line_spacing": 6,
    }
    ajustado, fonte = _fit_text(raw, fit_preset, width, height, max_height_ratio=max_height_ratio)
    linhas = [linha for linha in ajustado.split("\n") if linha.strip()]
    if not linhas:
        return []
    # Se o texto quebrou em menos linhas que os arquivos, usamos as linhas
    # reais; os arquivos extras (se houver) sao ignorados.
    if len(text_paths) < len(linhas):
        linhas = linhas[: len(text_paths)]

    if escape_path is None:
        def escape_path(p: str) -> str:
            return p.replace("\\", "/").replace(":", "\\:")

    fonte_arquivo = font_file.strip()
    # Item 121: o campo `font` do estilo tambem pode resolver a fonte (no
    # Windows, via mapa de familia -> arquivo).
    if not fonte_arquivo:
        resolvido = _resolve_font_file(style.get("font") or "")
        if resolvido:
            fonte_arquivo = resolvido
    from font_paths import render_font_file
    fonte_arquivo = render_font_file(fonte_arquivo)
    prefixo = (
        f"fontfile='{escape_path(fonte_arquivo)}':" if fonte_arquivo else "font=Arial:"
    )

    altura_linha = int(round(fonte * 1.18)) + 6
    y_base = _y_base_expression(style, height, (len(linhas)-1)*altura_linha+fonte)
    x_expr = _x_expression(style["alignment"], style["safeArea"])
    alpha = _alpha_expression(style["animation"], start, end)
    font_color = _ffmpeg_color(style["fontColor"])
    stroke_color = _ffmpeg_color(style["strokeColor"])
    bg_color = _ffmpeg_color(style["backgroundColor"])

    fragmentos: List[str] = []
    for indice, _linha in enumerate(linhas):
        path = escape_path(text_paths[indice])
        y_expr = f"{y_base}+{indice * altura_linha}" if indice else y_base
        partes = [
            f"textfile='{path}'",
            f"fontsize={fonte}",
            f"fontcolor={font_color}",
            f"x={x_expr}",
            f"y={y_expr}",
        ]
        if style["strokeWidth"] > 0:
            partes += [
                f"borderw={style['strokeWidth']}",
                f"bordercolor={stroke_color}",
            ]
        if style["background"]:
            partes += ["box=1", f"boxcolor={bg_color}", "boxborderw=14"]
        if alpha:
            partes.append(f"alpha='{alpha}'")
        if enable:
            partes.append(
                f"enable='gte(t,{math.nextafter(start,-math.inf):.17g})*lt(t,{math.nextafter(end,-math.inf):.17g})'"
            )
        fragmentos.append("drawtext=" + prefixo + ":".join(partes))
    return fragmentos
