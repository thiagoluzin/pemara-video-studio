"""Item 43: registry de efeitos por categoria (o "Effects Browser").

O Premiere anuncia mais de 100 efeitos. **Nao copiamos os numeros**: cada
efeito daqui existe de verdade neste build do FFmpeg, foi EXECUTADO e tem
teste. Um catalogo de 100 nomes em que metade nao renderiza e pior que um
de 40 que renderiza -- o usuario descobre a diferenca no primeiro export.

As treze categorias do plano estao todas representadas:

Blur, Sharpen, Noise, Distort, Stylize, Generate, Transform, Keying,
Color, Perspective, Time, VR, Utility.

Modulo puro: monta string, nao roda nada. Quem executa e o FFmpeg.

**Efeitos ESTRUTURAIS.** Alguns mexem na contagem/ordem dos quadros
(`reverse`, `minterpolate`, `tblend`) e por isso nao podem entrar no meio de
uma cadeia de clipe sem mudar o significado do que vem depois. Eles vem
marcados com `estrutural=True` e o construtor avisa quando um deles nao e o
ultimo da pilha.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Sequence, Tuple

__all__ = [
    "CATEGORIAS",
    "EFFECTS",
    "Effect",
    "Param",
    "build_effect",
    "category_specs",
    "effect_specs",
    "list_by_category",
    "normalize_effect_values",
    "normalize_stack",
]

CATEGORIAS: Tuple[str, ...] = (
    "Blur", "Sharpen", "Noise", "Distort", "Stylize", "Generate", "Transform",
    "Keying", "Color", "Perspective", "Time", "VR", "Utility",
)


@dataclass(frozen=True)
class Param:
    """Um controle do efeito. `min`/`max` sao o que o slider mostra."""

    key: str
    label: str
    minimo: float
    maximo: float
    padrao: float


@dataclass(frozen=True)
class Effect:
    id: str
    label: str
    categoria: str
    params: Tuple[Param, ...]
    build: Callable[[Dict[str, float]], str]
    # Mexe na contagem/ordem de quadros: so vale como ultimo da pilha.
    estrutural: bool = False


def _p(key: str, label: str, minimo: float, maximo: float, padrao: float) -> Param:
    return Param(key, label, minimo, maximo, padrao)


def _f(valor: float) -> str:
    return f"{valor:.4f}".rstrip("0").rstrip(".") or "0"


def _clamp01(valor: float) -> float:
    return max(0.0, min(1.0, float(valor)))


_HSL_CORES: Tuple[str, ...] = ("r", "y", "g", "c", "b", "m")

_FALSE_COLOR: Tuple[str, ...] = ("turbo", "magma", "inferno", "viridis")


def _curves_build(valores: Dict[str, float]) -> str:
    """Item 50 (RGB): curva mestre em S + ajuste de meio por canal."""
    mestre = valores["master"]
    pontos = (
        f"0/0 0.25/{_f(_clamp01(0.25 - mestre * 0.08))} "
        f"0.75/{_f(_clamp01(0.75 + mestre * 0.08))} 1/1"
    )
    partes = [f"master='{pontos}'"]
    for canal in ("red", "green", "blue"):
        desvio = valores[canal]
        if abs(desvio) > 1e-4:
            texto = f"0/0 0.5/{_f(_clamp01(0.5 + desvio * 0.2))} 1/1"
            partes.append(f"{canal}='{texto}'")
    return "curves=" + ":".join(partes)


def _color_match_build(valores: Dict[str, float]) -> str:
    """Apply the measured channel ratios to every RGB level, not highlights only."""
    campos = []
    for canal, prefixo in (("red", "r"), ("green", "g"), ("blue", "b")):
        gain=valores[canal]
        if abs(gain-1)>1e-4:
            campos.append(f"{prefixo}='val*{_f(gain)}'")
    if not campos:
        return "null"
    return "lutrgb=" + ":".join(campos)


_GRADIENT_TONES: Tuple[Tuple[int, int, int], ...] = (
    (0, 0, 0),        # preto
    (255, 255, 255),  # branco
    (255, 0, 0),      # vermelho
    (0, 255, 0),      # verde
    (0, 0, 255),      # azul
    (255, 140, 0),    # quente
    (0, 140, 255),    # frio
)


def _gradient_build(valores: Dict[str, float]) -> str:
    """Item 224: degradê linear misturado com a imagem original.

    O fator `f` e a projecao do pixel na direcao do angulo, normalizada pelo
    tamanho da diagonal -- `clip` prende em 0..1. O `gbrp` poe R/G/B em
    planos separados para o `geq` misturar cor com cor.
    """
    angulo = float(valores["angle"]) * math.pi / 180.0
    ca, sa = math.cos(angulo), math.sin(angulo)
    fator = f"clip((X*{ca:.5f}+Y*{sa:.5f})/(W*{abs(ca):.5f}+H*{abs(sa):.5f}+0.0001),0,1)"
    forca = _clamp01(valores["strength"])
    tom = _GRADIENT_TONES[int(round(valores["tone"])) % len(_GRADIENT_TONES)]
    r, g, b = tom
    expr_r = f"r(X,Y)+({r}-r(X,Y))*{forca:.4f}*{fator}"
    expr_g = f"g(X,Y)+({g}-g(X,Y))*{forca:.4f}*{fator}"
    expr_b = f"b(X,Y)+({b}-b(X,Y))*{forca:.4f}*{fator}"
    return (
        "format=gbrp,"
        f"geq=r='{expr_r}':g='{expr_g}':b='{expr_b}',"
        "format=yuv420p"
    )


def _hsl_secondary(valores: Dict[str, float]) -> str:
    """Item 52: HSL secundario -- mexe so na faixa de cor escolhida."""
    cor = _HSL_CORES[int(round(valores["hue"])) % len(_HSL_CORES)]
    # `huesaturation` nao aceita yuv420p subsampleado; converte para 444p e
    # volta para 420p (o encoder do build nao abre 444p).
    return (
        f"format=yuv444p,huesaturation=hue={_f(valores['hueShift'])}"
        f":saturation={_f(valores['saturation'])}"
        f":intensity={_f(valores['intensity'])}"
        f":colors={cor}:strength={_f(valores['strength'])}"
        f",format=yuv420p"
    )


def _convolution_relevo(intensidade: float) -> str:
    """Matriz de relevo nos TRES planos (Y, U e V).

    Com so o plano 0 o efeito fica pela metade: o croma passa reto e o
    relevo sai colorido.
    """
    matriz = " ".join(
        _f(valor * intensidade) for valor in (-2, -1, 0, -1, 1, 1, 0, 1, 2)
    )
    return (
        f"convolution=0m='{matriz}':1m='{matriz}':2m='{matriz}'"
        ":0rdiv=1:1rdiv=1:2rdiv=1"
    )


# ----------------------------------------------------------------------
# Blur
# ----------------------------------------------------------------------
_BLUR = (
    Effect(
        "gaussian_blur", "Desfoque gaussiano", "Blur",
        (_p("sigma", "Intensidade", 0.1, 40.0, 4.0),),
        lambda v: f"gblur=sigma={_f(v['sigma'])}",
    ),
    Effect(
        "box_blur", "Desfoque de caixa", "Blur",
        (_p("radius", "Raio", 1.0, 60.0, 8.0), _p("power", "Passadas", 1.0, 4.0, 1.0)),
        lambda v: f"boxblur=luma_radius={_f(v['radius'])}:luma_power={int(v['power'])}",
    ),
    Effect(
        "motion_blur", "Desfoque de movimento", "Blur",
        (_p("frames", "Quadros", 2.0, 12.0, 5.0),),
        lambda v: f"tmix=frames={int(v['frames'])}:weights=1",
    ),
    Effect(
        "directional_blur", "Desfoque direcional", "Blur",
        (_p("alpha", "Angulo (graus)", -180.0, 180.0, 0.0), _p("sigma", "Forca", 1.0, 30.0, 8.0)),
        lambda v: f"gblur=sigma={_f(v['sigma'])}:sigmaV={_f(max(0.1, v['sigma'] * abs(v['alpha']) / 90.0))}",
    ),
)

# ----------------------------------------------------------------------
# Sharpen
# ----------------------------------------------------------------------
_SHARPEN = (
    Effect(
        "sharpen", "Nitidez", "Sharpen",
        (_p("amount", "Quantidade", 0.0, 3.0, 1.0),),
        lambda v: f"unsharp=5:5:{_f(v['amount'])}:5:5:0.0",
    ),
    Effect(
        "cas", "Nitidez CAS", "Sharpen",
        (_p("strength", "Forca", 0.0, 1.0, 0.5),),
        lambda v: f"cas=strength={_f(v['strength'])}",
    ),
    Effect(
        "smart_sharpen", "Nitidez inteligente", "Sharpen",
        (_p("radius", "Raio", 0.5, 10.0, 2.0), _p("strength", "Forca", -1.0, 1.0, 0.6)),
        lambda v: f"smartblur=luma_radius={_f(v['radius'])}:luma_strength={_f(v['strength'])}",
    ),
)

# ----------------------------------------------------------------------
# Noise
# ----------------------------------------------------------------------
_NOISE = (
    Effect(
        "film_grain", "Granulado", "Noise",
        (_p("strength", "Intensidade", 1.0, 60.0, 12.0), _p("seed", "Semente", 0.0, 9999.0, 7.0)),
        # A opcao e `all_seed`, nao `seed`: com o nome errado o FFmpeg
        # responde "Option not found" e o efeito nunca renderiza.
        lambda v: f"noise=alls={int(v['strength'])}:allf=t+u:all_seed={int(v['seed'])}",
    ),
    Effect(
        "denoise_temporal", "Reducao de ruido temporal", "Noise",
        (_p("frames", "Quadros", 3.0, 33.0, 9.0),),
        lambda v: f"atadenoise=s={int(v['frames'])}",
    ),
    Effect(
        "denoise_spatial", "Reducao de ruido espacial", "Noise",
        (_p("luma", "Luma", 0.0, 20.0, 4.0), _p("chroma", "Croma", 0.0, 20.0, 3.0)),
        lambda v: f"hqdn3d={_f(v['luma'])}:{_f(v['chroma'])}",
    ),
)

# ----------------------------------------------------------------------
# Distort
# ----------------------------------------------------------------------
_DISTORT = (
    Effect(
        "barrel", "Distorcao barril", "Distort",
        (_p("k1", "Curvatura", -1.0, 1.0, 0.15),),
        lambda v: f"lenscorrection=k1={_f(v['k1'])}:k2=0",
    ),
    Effect(
        "pincushion", "Distorcao almofada", "Distort",
        (_p("k1", "Curvatura", -1.0, 1.0, -0.15),),
        lambda v: f"lenscorrection=k1={_f(v['k1'])}:k2=0",
    ),
    Effect(
        "shear", "Cisalhamento", "Distort",
        (_p("x", "Horizontal", -2.0, 2.0, 0.2), _p("y", "Vertical", -2.0, 2.0, 0.0)),
        lambda v: f"shear=shx={_f(v['x'])}:shy={_f(v['y'])}:fillcolor=black",
    ),
    Effect(
        "chroma_shift", "Deslocamento de croma", "Distort",
        (_p("shift", "Deslocamento", -20.0, 20.0, 4.0),),
        lambda v: f"chromashift=cbh={int(v['shift'])}:crh={int(-v['shift'])}",
    ),
)

# ----------------------------------------------------------------------
# Stylize
# ----------------------------------------------------------------------
_STYLIZE = (
    Effect(
        "edge_detect", "Deteccao de bordas", "Stylize",
        (_p("mode", "Modo", 0.0, 4.0, 1.0),),
        lambda v: f"edgedetect=mode={int(v['mode'])}:high=0.4",
    ),
    Effect(
        "emboss", "Relevo", "Stylize",
        (_p("intensity", "Intensidade", 0.1, 4.0, 1.0),),
        # A matriz vai como UMA string entre aspas por plano (`0m='...'`),
        # nao como nove opcoes soltas.
        lambda v: _convolution_relevo(v["intensity"]),
    ),
    Effect(
        "posterize", "Posterizar", "Stylize",
        (_p("cores", "Cores", 2.0, 64.0, 8.0),),
        lambda v: f"elbg=codebook_length={int(v['cores'])}",
    ),
    Effect(
        "pixelate", "Pixelizar", "Stylize",
        (_p("size", "Tamanho do bloco", 2.0, 64.0, 12.0),),
        lambda v: f"pixelize=w={int(v['size'])}:h={int(v['size'])}",
    ),
    Effect(
        "sobel_edges", "Bordas Sobel", "Stylize",
        (),
        lambda v: "sobel=scale=2",
    ),
    Effect(
        "kirsch_edges", "Bordas Kirsch", "Stylize",
        (),
        lambda v: "kirsch=scale=2",
    ),
)

# ----------------------------------------------------------------------
# Generate
# ----------------------------------------------------------------------
_GENERATE = (
    Effect(
        "grid_overlay", "Grade sobreposta", "Generate",
        (_p("size", "Espacamento", 8.0, 240.0, 48.0), _p("thickness", "Espessura", 1.0, 8.0, 1.0)),
        lambda v: f"drawgrid=w={int(v['size'])}:h={int(v['size'])}"
                  f":t={int(v['thickness'])}:c=white@0.35",
    ),
    Effect(
        "scanlines", "Linhas de varredura", "Generate",
        (_p("spacing", "Espacamento", 2.0, 12.0, 4.0),),
        lambda v: f"drawgrid=w=iw:h={int(v['spacing'])}:t=1:c=black@0.45",
    ),
    Effect(
        "solid_overlay", "Camada de cor", "Generate",
        (_p("alpha", "Opacidade", 0.0, 1.0, 0.25),),
        lambda v: f"drawbox=x=0:y=0:w=iw:h=ih:c=black@{_f(v['alpha'])}:t=fill",
    ),
)

# ----------------------------------------------------------------------
# Transform
# ----------------------------------------------------------------------
_TRANSFORM = (
    Effect("flip_horizontal", "Espelhar horizontal", "Transform", (),
           lambda v: "hflip"),
    Effect("flip_vertical", "Espelhar vertical", "Transform", (),
           lambda v: "vflip"),
    Effect(
        "rotate", "Rotacionar", "Transform",
        (_p("angle", "Angulo", -180.0, 180.0, 5.0),),
        lambda v: f"rotate={_f(v['angle'] * 3.141592653589793 / 180.0)}:c=black",
    ),
    Effect(
        "zoom", "Zoom", "Transform",
        (_p("factor", "Fator", 1.0, 4.0, 1.25),),
        lambda v: f"crop=iw/{_f(v['factor'])}:ih/{_f(v['factor'])}:"
                  f"(iw-iw/{_f(v['factor'])})/2:(ih-ih/{_f(v['factor'])})/2,"
                  f"scale=iw*{_f(v['factor'])}:ih*{_f(v['factor'])}",
    ),
    Effect(
        "transpose", "Transpor", "Transform",
        (_p("mode", "Modo", 0.0, 3.0, 1.0),),
        lambda v: f"transpose={int(v['mode'])}",
    ),
    Effect(
        # Item 232: estabilizador de um passe (`deshake`). O `vidstab` do
        # FFmpeg exige DUAS passadas (detectar + transformar), o que nao cabe
        # numa pilha de efeitos sem mudar o significado do que vem depois.
        "stabilizer", "Estabilizador", "Transform",
        (
            _p("range", "Busca (px)", 4.0, 64.0, 16.0),
            _p("blocksize", "Bloco", 4.0, 32.0, 8.0),
            _p("edge", "Borda (0=preenche 1=preta)", 0.0, 1.0, 0.0),
        ),
        lambda v: (
            f"deshake=rx={int(v['range'])}:ry={int(v['range'])}"
            f":blocksize={int(v['blocksize'])}"
            f":edge={'blank' if v['edge'] >= 0.5 else 'clamp'}"
        ),
    ),
)

# ----------------------------------------------------------------------
# Keying
# ----------------------------------------------------------------------
_KEYING = (
    Effect(
        "chroma_key", "Chroma key", "Keying",
        (_p("similarity", "Tolerancia", 0.01, 1.0, 0.3), _p("blend", "Borda", 0.0, 1.0, 0.1)),
        lambda v: f"format=rgba,chromakey=color=0x00FF00"
                  f":similarity={_f(v['similarity'])}:blend={_f(v['blend'])}",
    ),
    Effect(
        "color_key", "Chave de cor", "Keying",
        (_p("similarity", "Tolerancia", 0.01, 1.0, 0.25), _p("blend", "Borda", 0.0, 1.0, 0.08)),
        lambda v: f"format=rgba,colorkey=color=0x00FF00"
                  f":similarity={_f(v['similarity'])}:blend={_f(v['blend'])}",
    ),
    Effect(
        "despill", "Suprimir spill", "Keying",
        (_p("mix", "Mistura", 0.0, 1.0, 0.5),),
        lambda v: f"despill=type=green:mix={_f(v['mix'])}",
    ),
)

# ----------------------------------------------------------------------
# Color
# ----------------------------------------------------------------------
_COLOR = (
    Effect(
        "brightness_contrast", "Brilho e contraste", "Color",
        (_p("brightness", "Brilho", -1.0, 1.0, 0.0), _p("contrast", "Contraste", 0.0, 3.0, 1.0)),
        lambda v: f"eq=brightness={_f(v['brightness'])}:contrast={_f(v['contrast'])}",
    ),
    Effect(
        "saturation", "Saturacao", "Color",
        (_p("value", "Saturacao", 0.0, 3.0, 1.3),),
        lambda v: f"eq=saturation={_f(v['value'])}",
    ),
    Effect(
        "hue", "Matiz", "Color",
        (_p("degrees", "Angulo", -180.0, 180.0, 20.0),),
        lambda v: f"hue=h={_f(v['degrees'])}",
    ),
    Effect(
        "exposure", "Exposicao", "Color",
        (_p("value", "Exposicao", -3.0, 3.0, 0.3),),
        lambda v: f"exposure=exposure={_f(v['value'])}",
    ),
    Effect(
        "highlights", "Altas-luzes", "Color",
        (_p("value", "Altas-luzes", -1.0, 1.0, 0.0),),
        lambda v: "curves=master='0/0 0.75/"
        f"{_f(_clamp01(0.75 + v['value'] * 0.15))} 1/1'",
    ),
    Effect(
        "shadows", "Sombras", "Color",
        (_p("value", "Sombras", -1.0, 1.0, 0.0),),
        lambda v: "curves=master='0/0 0.25/"
        f"{_f(_clamp01(0.25 + v['value'] * 0.15))} 1/1'",
    ),
    Effect(
        "whites", "Brancos", "Color",
        (_p("value", "Brancos", 0.55, 1.0, 1.0),),
        lambda v: f"colorlevels=romax={_f(v['value'])}"
        f":gomax={_f(v['value'])}:bomax={_f(v['value'])}",
    ),
    Effect(
        "blacks", "Pretos", "Color",
        (_p("value", "Pretos", 0.0, 0.45, 0.0),),
        lambda v: f"colorlevels=romin={_f(v['value'])}"
        f":gomin={_f(v['value'])}:bomin={_f(v['value'])}",
    ),
    Effect(
        "tint", "Tonalidade (verde-magenta)", "Color",
        (_p("value", "Verde-magenta", -1.0, 1.0, 0.0),),
        lambda v: f"colorbalance=gm={_f(v['value'])}:pl=1",
    ),
    Effect(
        "hsl_secondary", "HSL secundario", "Color",
        (
            _p("hue", "Cor (0=r 1=y 2=g 3=c 4=b 5=m)", 0.0, 5.0, 0.0),
            _p("hueShift", "Deslocar matiz", -180.0, 180.0, 0.0),
            _p("saturation", "Saturacao", -1.0, 1.0, 0.2),
            _p("intensity", "Luminancia", -1.0, 1.0, 0.0),
            _p("strength", "Forca", 0.0, 1.0, 0.5),
        ),
        _hsl_secondary,
    ),
    Effect(
        "curves", "Curvas (RGB)", "Color",
        (
            _p("master", "Curva mestre (S)", -1.0, 1.0, 0.15),
            _p("red", "Meio R", -1.0, 1.0, 0.0),
            _p("green", "Meio G", -1.0, 1.0, 0.0),
            _p("blue", "Meio B", -1.0, 1.0, 0.0),
        ),
        _curves_build,
    ),
    Effect(
        "false_color", "Falsa cor (exposicao)", "Color",
        (_p("preset", "Paleta (0=turbo 1=magma 2=inferno 3=viridis)", 0.0, 3.0, 0.0),),
        lambda v: "pseudocolor=preset="
        f"{_FALSE_COLOR[int(round(v['preset'])) % len(_FALSE_COLOR)]}",
    ),
    Effect(
        "gradient", "Degrade", "Generate",
        (
            _p("angle", "Angulo", 0.0, 360.0, 0.0),
            _p("strength", "Forca", 0.0, 1.0, 0.6),
            _p("tone", "Tom (0=preto 1=branco 2=verm 3=verd 4=azul 5=quente 6=frio)", 0.0, 6.0, 2.0),
        ),
        _gradient_build,
    ),
    Effect(
        "crop", "Corte (crop)", "Transform",
        (_p("escala", "Escala do quadro", 0.2, 1.0, 0.8),),
        # crop centraliza por padrao; o grafo escala/pad depois, entao a
        # geometria final do quadro nao muda.
        lambda v: f"crop=iw*{_f(v['escala'])}:ih*{_f(v['escala'])}",
    ),
    Effect(
        "levels", "Niveis", "Color",
        (_p("black", "Preto", 0.0, 0.45, 0.05), _p("white", "Branco", 0.55, 1.0, 0.95)),
        lambda v: f"colorlevels=rimin={_f(v['black'])}:rimax={_f(v['white'])}"
                  f":gimin={_f(v['black'])}:gimax={_f(v['white'])}"
                  f":bimin={_f(v['black'])}:bimax={_f(v['white'])}",
    ),
    Effect(
        "color_balance", "Equilibrio de cor", "Color",
        (_p("red", "Vermelho", -1.0, 1.0, 0.1), _p("green", "Verde", -1.0, 1.0, 0.0),
         _p("blue", "Azul", -1.0, 1.0, -0.1)),
        lambda v: f"colorbalance=rm={_f(v['red'])}:gm={_f(v['green'])}:bm={_f(v['blue'])}",
    ),
    Effect(
        "color_wheels", "Rodas de cor", "Color",
        (
            _p("shadowRed", "Sombra R", -1.0, 1.0, 0.0),
            _p("shadowGreen", "Sombra G", -1.0, 1.0, 0.0),
            _p("shadowBlue", "Sombra B", -1.0, 1.0, 0.0),
            _p("midRed", "Meio-tom R", -1.0, 1.0, 0.0),
            _p("midGreen", "Meio-tom G", -1.0, 1.0, 0.0),
            _p("midBlue", "Meio-tom B", -1.0, 1.0, 0.0),
            _p("highRed", "Alta-luz R", -1.0, 1.0, 0.0),
            _p("highGreen", "Alta-luz G", -1.0, 1.0, 0.0),
            _p("highBlue", "Alta-luz B", -1.0, 1.0, 0.0),
            _p("preserveLuma", "Preservar luma", 0.0, 1.0, 1.0),
        ),
        # Item 51: uma roda por faixa tonal (sombras/meios-tons/altas-luzes),
        # cada uma com R/G/B; `pl` preserva a luminancia original.
        lambda v: (
            "colorbalance="
            f"rs={_f(v['shadowRed'])}:gs={_f(v['shadowGreen'])}:bs={_f(v['shadowBlue'])}:"
            f"rm={_f(v['midRed'])}:gm={_f(v['midGreen'])}:bm={_f(v['midBlue'])}:"
            f"rh={_f(v['highRed'])}:gh={_f(v['highGreen'])}:bh={_f(v['highBlue'])}:"
            f"pl={'1' if v['preserveLuma'] >= 0.5 else '0'}"
        ),
    ),
    Effect(
        "color_match", "Correspondencia de cor", "Color",
        (
            _p("red", "Ganho R", 0.25, 4.0, 1.0),
            _p("green", "Ganho G", 0.25, 4.0, 1.0),
            _p("blue", "Ganho B", 0.25, 4.0, 1.0),
        ),
        _color_match_build,
    ),
)

# ----------------------------------------------------------------------
# Perspective
# ----------------------------------------------------------------------
_PERSPECTIVE = (
    Effect(
        "perspective", "Perspectiva", "Perspective",
        (_p("amount", "Inclinacao", -0.5, 0.5, 0.12),),
        # As variaveis do `perspective` sao `W`/`H`, nao `iw`/`ih`: com as
        # erradas o filtro nao produz pacote nenhum.
        lambda v: f"perspective=x0=0:y0={_f(max(0.0, v['amount']) * 200)}"
                  f":x1=W:y1=0:x2=0:y2=H:x3=W:y3=H:interpolation=cubic",
    ),
    Effect(
        "corner_pin", "Corner pin", "Perspective",
        (_p("top", "Topo", -0.5, 0.5, 0.1), _p("left", "Esquerda", -0.5, 0.5, 0.0),
         _p("right", "Direita", -0.5, 0.5, 0.0)),
        lambda v: f"perspective=x0={_f(max(0.0, v['left']) * 300)}"
                  f":y0={_f(max(0.0, v['top']) * 200)}:x1=W:y1={_f(max(0.0, v['right']) * 200)}"
                  f":x2=0:y2=H:x3=W:y3=H:interpolation=cubic",
    ),
    Effect(
        "lens_correction", "Correcao de lente", "Perspective",
        (_p("k1", "Curvatura", -1.0, 1.0, 0.1), _p("k2", "Curvatura fina", -1.0, 1.0, 0.0)),
        lambda v: f"lenscorrection=k1={_f(v['k1'])}:k2={_f(v['k2'])}",
    ),
)

# ----------------------------------------------------------------------
# Time
# ----------------------------------------------------------------------
_TIME = (
    Effect(
        "speed", "Velocidade", "Time",
        (_p("factor", "Fator", 0.25, 4.0, 1.5),),
        lambda v: f"setpts=PTS/{_f(v['factor'])}",
        estrutural=True,
    ),
    Effect("reverse", "Inverter", "Time", (), lambda v: "reverse", estrutural=True),
    Effect(
        "frame_blend", "Mistura de quadros", "Time",
        (_p("mode", "Modo", 0.0, 3.0, 0.0),),
        # `blend` NAO e um modo valido do `tblend` ("Error opening output
        # files: Invalid argument"): os modos vem do mesmo conjunto do
        # `blend` de video, e `average` e `difference` estao entre eles.
        lambda v: "tblend=all_mode="
                  + ("average", "difference", "multiply", "lighten")[int(v["mode"])],
        estrutural=True,
    ),
    Effect(
        "interpolate", "Interpolar quadros", "Time",
        (_p("fps", "Quadros/s", 24.0, 120.0, 60.0),),
        lambda v: f"minterpolate=fps={int(v['fps'])}:mi_mode=mci",
        estrutural=True,
    ),
)

# ----------------------------------------------------------------------
# VR
# ----------------------------------------------------------------------
_VR = (
    Effect(
        "v360_equirect", "Vista equirretangular", "VR",
        (_p("yaw", "Giro", -180.0, 180.0, 0.0), _p("pitch", "Inclinacao", -90.0, 90.0, 0.0)),
        lambda v: f"v360=input=equirect:output=flat:yaw={_f(v['yaw'])}:pitch={_f(v['pitch'])}",
    ),
    Effect(
        "v360_flatten", "Achatar 360", "VR",
        (),
        lambda v: "v360=input=equirect:output=flat:h_fov=90:v_fov=60",
    ),
)

# ----------------------------------------------------------------------
# Utility
# ----------------------------------------------------------------------
_UTILITY = (
    Effect(
        "histogram", "Histograma", "Utility",
        (_p("mode", "Modo", 0.0, 1.0, 1.0),),
        lambda v: "histogram=display_mode=stack:levels_mode=linear",
    ),
    Effect("signal_stats", "Estatisticas do sinal", "Utility", (),
           lambda v: "signalstats"),
    Effect(
        "sharpness_guard", "Guarda de nitidez", "Utility",
        (),
        lambda v: "unsharp=5:5:0.0:5:5:0.0",
    ),
    # Item 235: remove entrelacamento (yadif, mode=send_frame: um quadro
    # por entrada, entao NAO e estrutural).
    Effect("deinterlace", "Desentrelacar", "Utility", (),
           lambda v: "yadif=mode=0:parity=-1:deint=0"),
    # Item 234: remove cintilacao de brilho quadro a quadro (deflicker).
    Effect(
        "deflicker", "Remover cintilacao", "Utility",
        (_p("size", "Janela", 1.0, 20.0, 10.0),),
        lambda v: f"deflicker=mode=pm:size={int(round(v['size']))}",
    ),
)


def _registrar(*grupos: Sequence[Effect]) -> Dict[str, Effect]:
    registro: Dict[str, Effect] = {}
    for grupo in grupos:
        for efeito in grupo:
            if efeito.id in registro:
                raise RuntimeError(f"efeito duplicado: {efeito.id}")
            registro[efeito.id] = efeito
    return registro


EFFECTS: Dict[str, Effect] = _registrar(
    _BLUR, _SHARPEN, _NOISE, _DISTORT, _STYLIZE, _GENERATE, _TRANSFORM,
    _KEYING, _COLOR, _PERSPECTIVE, _TIME, _VR, _UTILITY,
)


def normalize_effect_values(effect_id: Any, values: Any) -> Dict[str, float]:
    """Valores presos na faixa de cada parametro. Nunca levanta.

    Um slider que manda 900 num parametro de 0..1 nao pode virar filtro
    invalido: o efeito sai da faixa e o usuario perde o render inteiro.
    """
    efeito = EFFECTS.get(str(effect_id or ""))
    if efeito is None:
        raise ValueError(f"Efeito desconhecido: {effect_id}")
    fonte = values if isinstance(values, dict) else {}
    saida: Dict[str, float] = {}
    for parametro in efeito.params:
        try:
            numero = float(fonte.get(parametro.key, parametro.padrao))
        except (TypeError, ValueError):
            numero = parametro.padrao
        saida[parametro.key] = max(parametro.minimo, min(parametro.maximo, numero))
    return saida


def build_effect(effect_id: Any, values: Any = None) -> str:
    """Cadeia de filtros do efeito, com os valores ja normalizados."""
    efeito = EFFECTS.get(str(effect_id or ""))
    if efeito is None:
        raise ValueError(f"Efeito desconhecido: {effect_id}")
    return efeito.build(normalize_effect_values(effect_id, values))


def normalize_stack(pilha: Any) -> List[str]:
    """Uma pilha de efeitos vira a cadeia de filtros, na ordem.

    Recusa um efeito ESTRUTURAL que nao seja o ultimo: ele muda a contagem
    ou a ordem dos quadros, entao tudo depois dele passaria a valer para
    outro video. Errar isso em silencio daria um export errado.
    """
    if not isinstance(pilha, (list, tuple)):
        raise ValueError("A pilha de efeitos precisa ser uma lista.")
    saida: List[str] = []
    for indice, item in enumerate(pilha):
        if isinstance(item, str):
            efeito_id, valores = item, {}
        elif isinstance(item, dict):
            efeito_id = str(item.get("type") or item.get("id") or "")
            valores = item.get("value") if isinstance(item.get("value"), dict) else item
        else:
            raise ValueError(f"Item {indice} da pilha invalido.")
        if efeito_id not in EFFECTS:
            raise ValueError(f"Efeito desconhecido na pilha: {efeito_id}")
        efeito = EFFECTS[efeito_id]
        if efeito.estrutural and indice != len(pilha) - 1:
            raise ValueError(
                f"'{efeito.label}' muda a contagem de quadros: tem de ser o "
                "ultimo efeito da pilha."
            )
        saida.append(build_effect(efeito_id, valores))
    return saida


def list_by_category() -> Dict[str, List[str]]:
    """`{categoria: [ids]}` -- consulta em Python.

    NAO e isto que atravessa para o QML: a ponte precisa de lista (ver
    `category_specs`). O irmao de transicoes ja devolvia lista e os dois
    ficaram com formas diferentes -- foi assim que a arvore de categorias
    chegou VAZIA na interface.
    """
    return {
        categoria: [e.id for e in EFFECTS.values() if e.categoria == categoria]
        for categoria in CATEGORIAS
    }


def category_specs() -> List[Dict[str, Any]]:
    """`[{id, label, effectIds}]` -- a forma que atravessa para o QML.

    Mesma forma do registro de transicoes (`list_by_category` de la), porque
    e a mesma interface que consome as duas.

    Entregar o dict de `list_by_category` a uma propriedade `QVariantList` nao
    da erro visivel: o Shiboken escreve um aviso no stderr, a conversao falha
    e o QML recebe **lista vazia**. O navegador de efeitos ficava sem nenhuma
    categoria e a culpa parecia do QML.
    """
    return [
        {
            "id": categoria,
            "label": categoria,
            "effectIds": [
                e.id for e in EFFECTS.values() if e.categoria == categoria
            ],
        }
        for categoria in CATEGORIAS
    ]


def effect_specs() -> List[Dict[str, Any]]:
    """Ficha serializavel de cada efeito (a funcao de build nao atravessa)."""
    return [
        {
            "id": efeito.id,
            "label": efeito.label,
            "category": efeito.categoria,
            "estrutural": efeito.estrutural,
            "params": [
                {
                    "key": parametro.key,
                    "label": parametro.label,
                    "min": parametro.minimo,
                    "max": parametro.maximo,
                    "default": parametro.padrao,
                }
                for parametro in efeito.params
            ],
        }
        for efeito in EFFECTS.values()
    ]
