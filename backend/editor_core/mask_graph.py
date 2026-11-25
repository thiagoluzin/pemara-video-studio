"""Itens 36-41: mascaras, rotoscopia, chroma key e track matte.

Modulo PURO: monta filtros FFmpeg, nao roda nada. A prova de que o grafo e
aceito vem dos testes que EXECUTAM cada expressao (a regra da casa: um
`geq` inventado passa por qualquer comparacao de string e quebra no render).

O que existe aqui:

* **mascaras manuais** (item 37) -- retangulo (com cantos arredondados),
  elipse, caneta e mao livre (poligono). Todas com `feather`, `expansion`,
  `opacity` e `invert`.
* **tracking da mascara** (item 38) -- a mascara segue amostras de tracking,
  para a frente, para tras ou quadro a quadro.
* **rotoscopia** (item 39) -- mascara interpolada entre poses-chave, com
  gancho opcional para segmentacao por IA (`segment_provider`).
* **chroma key** (item 40) -- verde/azul/personalizado, com tolerancia,
  supressao de spill, borda, feather e vista de matte.
* **track matte** (item 41) -- alpha matte e luma matte.
* **object mask** (item 36) -- a mascara alimenta um efeito (blur, cor,
  remocao de fundo) atraves de `maskedmerge`/`alphamerge`.

Tres decisoes que valem registro:

1. **Rotulo unico por invocacao.** Toda funcao que monta um pedaco de grafo
   recebe um `prefix`. Sem isso, chamar a mesma funcao duas vezes num
   filtergraph produz rotulos repetidos e o FFmpeg recusa o grafo inteiro
   (foi um bug real no `build_video_track_layers`).
2. **`geq` so onde nao ha primitiva.** Elipse e retangulo arredondado nao
   existem no FFmpeg, entao viram equacao por pixel; retangulo de canto
   vivo e poligono... o poligono TAMBEM e `geq` (regra par-impar), porque
   nao ha primitiva de linha. Retangulo de canto vivo e o unico caso que
   usa `drawbox`, que e muito mais barato.
3. **`expansion` no poligono e por desfoque+limiar**, nao por `dilate`: o
   build deste projeto nao tem `dilate` nem `erode` (conferido com
   `ffmpeg -h filter=dilate`). No retangulo e na elipse a expansao e
   geometrica, que e exata e barata.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import math
import re

__all__ = [
    "CHROMA_PRESETS",
    "MASK_DEFAULTS",
    "MASK_SHAPES",
    "MASK_TRACK_MODES",
    "TRACK_MATTE_KINDS",
    "chroma_key_filters",
    "mask_alpha_filters",
    "mask_apply_filters",
    "mask_tracking_filters",
    "normalize_chroma_key",
    "normalize_mask",
    "normalize_track_matte",
    "normalize_track_mode",
    "rotoscope_interpolate",
    "segment_provider",
    "track_matte_filters",
]

MASK_SHAPES: Tuple[str, ...] = ("rectangle", "ellipse", "pen", "freehand")

MASK_DEFAULTS: Dict[str, Any] = {
    "shape": "rectangle",
    "x": 100.0,
    "y": 100.0,
    "w": 300.0,
    "h": 300.0,
    "points": [],
    "feather": 0.0,
    "expansion": 0.0,
    "opacity": 1.0,
    "invert": False,
    "roundness": 0.0,
}

MASK_TRACK_MODES: Tuple[str, ...] = ("forward", "backward", "frame_by_frame")

MAX_PONTOS = 16
MAX_FEATHER = 200.0
MAX_EXPANSION = 200.0


def _num(valor: Any, padrao: float) -> float:
    try:
        result = float(valor)
        return result if math.isfinite(result) else padrao
    except (TypeError, ValueError, OverflowError):
        return padrao


def _clamp(valor: float, baixo: float, alto: float) -> float:
    return max(baixo, min(alto, valor))


def normalize_mask(raw: Any, width: int = 1920, height: int = 1080, *, parameter_scale: float = 1.0) -> Dict[str, Any]:
    """Limpa uma mascara vinda do QML/JSON. Nunca levanta.

    A geometria fica dentro do quadro: uma mascara com centro fora da tela
    nao pode virar um `geq` com coordenada absurda.
    """
    fonte = raw if isinstance(raw, dict) else {}
    forma = str(fonte.get("shape") or "rectangle").strip().lower()
    if forma not in MASK_SHAPES:
        forma = "rectangle"
    largura, altura = max(2, int(width)), max(2, int(height))
    parameter_scale=_clamp(_num(parameter_scale,1.),.001,64.)
    pontos: List[Tuple[float, float]] = []
    cru = fonte.get("points")
    if isinstance(cru, (list, tuple)):
        for ponto in cru[:MAX_PONTOS]:
            if isinstance(ponto, (list, tuple)) and len(ponto) >= 2:
                pontos.append(
                    (
                        _clamp(_num(ponto[0], 0.0), 0.0, float(largura)),
                        _clamp(_num(ponto[1], 0.0), 0.0, float(altura)),
                    )
                )
    # Caneta/mao livre sem pontos suficientes nao e mascara nenhuma: cai
    # para retangulo em vez de gerar um poligono vazio (que pintaria tudo).
    if forma in ("pen", "freehand") and len(pontos) < 3:
        forma = "rectangle"
    return {
        "enabled": bool(fonte.get('enabled', True)),
        "shape": forma,
        "x": _clamp(_num(fonte.get("x"), MASK_DEFAULTS["x"]), -float(largura), float(largura)),
        "y": _clamp(_num(fonte.get("y"), MASK_DEFAULTS["y"]), -float(altura), float(altura)),
        "w": _clamp(_num(fonte.get("w"), MASK_DEFAULTS["w"]), 1.0, float(largura)),
        "h": _clamp(_num(fonte.get("h"), MASK_DEFAULTS["h"]), 1.0, float(altura)),
        "points": pontos,
        "feather": _clamp(_num(fonte.get("feather"), 0.0), 0.0, MAX_FEATHER*parameter_scale),
        "expansion": _clamp(_num(fonte.get("expansion"), 0.0), -MAX_EXPANSION*parameter_scale, MAX_EXPANSION*parameter_scale),
        "opacity": _clamp(_num(fonte.get("opacity"), 1.0), 0.0, 1.0),
        "invert": bool(fonte.get("invert", False)),
        "roundness": _clamp(_num(fonte.get("roundness"), 0.0), 0.0, 1.0),
    }


# -- expressoes de forma -----------------------------------------------
def _retangulo_arredondado_expr(
    x: float, y: float, w: float, h: float, raio: float
) -> str:
    """SDF do retangulo arredondado: `d <= 0` dentro.

    `d = sqrt(max(|X-cx|-(w/2-r),0)^2 + max(|Y-cy|-(h/2-r),0)^2) - r`.
    Sem `hypot` no avaliador do `geq`, entao a raiz vai explicita.
    """
    cx, cy = x + w / 2.0, y + h / 2.0
    bx, by = max(0.0, w / 2.0 - raio), max(0.0, h / 2.0 - raio)
    dx = f"max(abs(X-{cx:.2f})-{bx:.2f},0)"
    dy = f"max(abs(Y-{cy:.2f})-{by:.2f},0)"
    return f"sqrt({dx}*{dx}+{dy}*{dy})-{raio:.2f}"


def _elipse_expr(x: float, y: float, w: float, h: float) -> str:
    """1 dentro da elipse: `((X-cx)/a)^2 + ((Y-cy)/b)^2 <= 1`."""
    cx, cy = x + w / 2.0, y + h / 2.0
    a, b = max(0.5, w / 2.0), max(0.5, h / 2.0)
    ux = f"((X-{cx:.2f})/{a:.2f})"
    uy = f"((Y-{cy:.2f})/{b:.2f})"
    return f"lte({ux}*{ux}+{uy}*{uy},1)"


def _poligono_expr(pontos: Sequence[Tuple[float, float]]) -> str:
    """Regra par-impar: soma os cruzamentos e testa `mod(soma,2)`.

    Cada aresta contribui 1 quando o raio horizontal para a direita cruza
    ela. Soma impar = dentro.
    """
    termos = []
    total = len(pontos)
    for indice in range(total):
        ax, ay = pontos[indice]
        bx, by = pontos[(indice + 1) % total]
        if abs(by - ay) < 1e-9:
            # Aresta horizontal nao cruza raio horizontal: contribui 0.
            continue
        topo, base = (ay, by) if ay < by else (by, ay)
        if abs(bx - ax) < 1e-9:
            x_expr = f"{ax:.2f}"
        else:
            x_expr = f"({ax:.2f}+({bx - ax:.2f})*(Y-{ay:.2f})/{by - ay:.2f})"
        termos.append(f"lt({topo:.2f},Y)*lte(Y,{base:.2f})*lt(X,{x_expr})")
    if not termos:
        return "0"
    return "mod(" + "+".join(termos) + ",2)"


def mask_alpha_filters(
    mask: Any,
    width: int = 1920,
    height: int = 1080,
    *,
    prefix: str = "m",
    out_label: Optional[str] = None,
    duration: float = 1.0,
) -> List[str]:
    """Filtros que produzem a mascara como video EM ESCALA DE CINZA.

    Branco = dentro. A mascara nasce de um preto do tamanho do quadro, entao
    `feather`, `opacity` e `invert` valem sobre a forma ja desenhada.

    `prefix` isola os rotulos internos: duas mascaras no mesmo grafo com o
    prefixo padrao gerariam `[mb]` repetido e o FFmpeg recusaria tudo.
    """
    render_scale=mask.get('_renderScale',1.) if isinstance(mask,dict) else 1.
    limpa = normalize_mask(mask, width, height,parameter_scale=render_scale)
    x, y, w, h = limpa["x"], limpa["y"], limpa["w"], limpa["h"]
    expansao = limpa["expansion"]
    forma = limpa["shape"]
    alvo = out_label or f"[{prefix}out]"
    mb, mf = f"[{prefix}b]", f"[{prefix}f]"
    # `duration` importa quando a mascara alimenta um `alphamerge`: o preto
    # de 1 s acabaria antes do clipe e o merge nao teria com o que casar.
    segundos = max(0.04, float(duration))
    filtros = [f"color=c=black:s={int(width)}x{int(height)}:d={segundos:.3f}{mb}"]
    expr = ""

    if forma == "rectangle" and limpa["roundness"] <= 0.0:
        ex, ey = x - expansao, y - expansao
        ew, eh = max(1.0, w + 2 * expansao), max(1.0, h + 2 * expansao)
        filtros.append(
            f"{mb}drawbox=x={ex:.0f}:y={ey:.0f}:w={ew:.0f}:h={eh:.0f}"
            f":c=white:t=fill{mf}"
        )
    elif forma == "rectangle":
        raio = max(0.0, limpa["roundness"] * min(w, h) / 2.0 + expansao)
        expr = f"lte({_retangulo_arredondado_expr(x, y, w, h, raio)},0)"
    elif forma == "ellipse":
        expr = _elipse_expr(
            x - expansao, y - expansao, w + 2 * expansao, h + 2 * expansao
        )
    else:
        expr = _poligono_expr(limpa["points"])
        if abs(expansao) > 0.0:
            # Poligono nao tem "crescer" barato: desfoca e corta o limiar.
            corte = (
                max(1.0, 255 - expansao * 4) if expansao > 0
                else min(254.0, 4 * abs(expansao))
            )
            filtros.append(
                f"{mb}geq=lum='255*({expr})':cb=128:cr=128,"
                f"gblur=sigma={abs(expansao):.2f},"
                f"lutyuv=y='if(gt(val,{corte:.0f}),255,0)'{mf}"
            )
            expr = ""

    if expr:
        filtros.append(f"{mb}geq=lum='255*({expr})':cb=128:cr=128{mf}")

    # Normalize limited-range drawbox luma to full-range alpha BEFORE negate
    # or opacity. Negating 235 in TV range leaves 20, i.e. nonzero alpha.
    cauda: List[str] = ['format=gray']
    if limpa["feather"] > 0.0:
        cauda.append(f"gblur=sigma={limpa['feather']:.2f}")
    if limpa["invert"]:
        cauda.append("negate")
    if limpa["opacity"] < 1.0:
        cauda.append(f"lut=y='val*{limpa['opacity']:.6f}'")
    cauda.append(f"format=gray{alvo}")
    # `mf` ja e a entrada da cadeia: sem a concatenacao direta sobra uma
    # virgula solta no comeco (`[mf],format=gray`) e o FFmpeg responde
    # "No such filter: ''".
    filtros.append(mf + ",".join(cauda))
    return filtros


def mask_apply_filters(
    mask: Any,
    width: int = 1920,
    height: int = 1080,
    *,
    effect: str = "alpha",
    effect_filters: Optional[Sequence[str]] = None,
    video_label: str = "[0]",
    prefix: str = "mk",
    out_label: str = "[saida]",
) -> List[str]:
    """Aplica um efeito ATRAVES da mascara (item 36).

    `effect`:
      * ``alpha`` -- recorta o clipe (remove o que esta fora);
      * ``blur``/``color``/``vfx`` -- o efeito vale so DENTRO; fora fica o
        original, porque o `maskedmerge` recebe o video puro como base.

    `maskedmerge` quer tres entradas: base, com-efeito, mascara.
    """
    chave = str(effect or "alpha").strip().lower()
    if chave not in ("alpha", "blur", "color", "vfx"):
        raise ValueError("effect deve ser alpha, blur, color ou vfx.")
    filtros = mask_alpha_filters(
        mask, width, height, prefix=prefix, out_label=f"[{prefix}mask]"
    )
    if chave == "alpha":
        filtros.append(f"{video_label}format=rgba[{prefix}v]")
        filtros.append(f"[{prefix}v][{prefix}mask]alphamerge{out_label}")
        return filtros
    extras = list(effect_filters or [])
    if not extras:
        raise ValueError("blur/color/vfx exigem effect_filters (o que aplicar).")
    filtros.append(f"{video_label}split=2[{prefix}base][{prefix}ef]")
    filtros.append(f"[{prefix}ef]" + ",".join(extras) + f"[{prefix}feito]")
    filtros.append(
        f"[{prefix}base][{prefix}feito][{prefix}mask]maskedmerge{out_label}"
    )
    return filtros


# -- tracking da mascara (item 38) --------------------------------------
def normalize_track_mode(raw: Any) -> str:
    chave = str(raw or "forward").strip().lower().replace("-", "_").replace(" ", "_")
    return chave if chave in MASK_TRACK_MODES else "forward"


def mask_tracking_filters(
    track: Any,
    width: int = 1920,
    height: int = 1080,
    *,
    mode: str = "forward",
    base_mask: Any = None,
    prefix: str = "mt",
    out_label: str = "[saida]",
) -> List[str]:
    """Mascara que segue o tracking: um trecho por amostra (item 38).

    `forward` usa as amostras como estao; `backward` le a mesma trilha ao
    contrario (rastrear para tras e isso); `frame_by_frame` aceita uma
    mascara PROPRIA por amostra (`ponto["mask"]`), que e o modo do
    rotoscoping manual.

    A mascara de cada trecho nasce do preto; o corte no tempo vai num
    `overlay` com `enable`, porque `geq` nao aceita `enable` e o `drawbox`
    no meio da cadeia tambem nao.
    """
    if not isinstance(track, (list, tuple)) or not track:
        raise ValueError("Tracking vazio: nada para a mascara seguir.")
    modo = normalize_track_mode(mode)
    pontos = [
        p
        for p in track
        if isinstance(p, dict) and p.get("x") is not None and p.get("y") is not None
    ]
    if not pontos:
        raise ValueError("Tracking sem pontos validos.")
    if modo == "backward":
        pontos = list(reversed(pontos))
    pontos.sort(key=lambda p: float(p.get("t") or 0.0))

    trechos = []
    for indice, ponto in enumerate(pontos):
        inicio = float(ponto.get("t") or 0.0)
        fim = (
            float(pontos[indice + 1].get("t") or 0.0)
            if indice + 1 < len(pontos)
            else inicio + 3600.0
        )
        trechos.append((inicio, max(fim, inicio + 0.001), ponto))

    filtros: List[str] = [f"color=c=black:s={int(width)}x{int(height)}:d=1[{prefix}v0]"]
    atual = f"[{prefix}v0]"
    for indice, (inicio, fim, ponto) in enumerate(trechos):
        if modo == "frame_by_frame" and isinstance(ponto.get("mask"), dict):
            especifica = ponto["mask"]
        elif base_mask is not None:
            especifica = dict(base_mask)
            especifica["x"] = float(ponto["x"])
            especifica["y"] = float(ponto["y"])
            if ponto.get("w") is not None:
                especifica["w"] = float(ponto["w"])
            if ponto.get("h") is not None:
                especifica["h"] = float(ponto["h"])
        else:
            especifica = {
                "shape": "rectangle",
                "x": ponto["x"],
                "y": ponto["y"],
                "w": ponto.get("w") or 200.0,
                "h": ponto.get("h") or 200.0,
            }
        filtros.extend(
            mask_alpha_filters(
                especifica, width, height,
                prefix=f"{prefix}{indice}", out_label=f"[{prefix}k{indice}]",
            )
        )
        proximo = f"[{prefix}v{indice + 1}]"
        filtros.append(
            f"{atual}[{prefix}k{indice}]overlay=eof_action=pass"
            f":enable='between(t,{inicio:.3f},{fim:.3f})'{proximo}"
        )
        atual = proximo
    filtros.append(f"{atual}format=gray{out_label}")
    return filtros


# -- rotoscopia (item 39) ----------------------------------------------
def segment_provider() -> Optional[str]:
    """Gancho de segmentacao por IA: `None` quando nao ha nenhum.

    Nao empacotamos modelo de segmentacao. Sem ele, a rotoscopia usa o
    tracking planar como apoio e o usuario refina a mao -- o modo
    `frame_by_frame` do item 38 existe exatamente para isso.
    """
    return None


def rotoscope_interpolate(keyframes: Any, time: float) -> Dict[str, Any]:
    """Mascara interpolada entre poses-chave (rotoscopia, item 39).

    Interpolacao LINEAR na geometria e na suavidade: e o que o usuario
    espera ao arrastar a mascara entre dois pontos no tempo. Antes da
    primeira e depois da ultima pose, a mascara fica parada (nao extrapola).
    """
    if not isinstance(keyframes, (list, tuple)) or not keyframes:
        raise ValueError("Rotoscopia sem poses-chave.")
    poses = []
    for item in keyframes:
        if not isinstance(item, dict):
            continue
        poses.append((float(item.get("t") or 0.0), item.get("mask") or {}))
    if not poses:
        raise ValueError("Rotoscopia sem poses-chave validas.")
    poses.sort(key=lambda p: p[0])
    t = float(time)
    if t <= poses[0][0]:
        return dict(poses[0][1])
    if t >= poses[-1][0]:
        return dict(poses[-1][1])
    for indice in range(len(poses) - 1):
        t0, m0 = poses[indice]
        t1, m1 = poses[indice + 1]
        if t0 <= t <= t1:
            if abs(t1 - t0) < 1e-9:
                return dict(m1)
            u = (t - t0) / (t1 - t0)
            saida = dict(m0)
            for campo in ("x", "y", "w", "h", "feather", "expansion",
                          "opacity", "roundness"):
                if campo in m0 or campo in m1:
                    a = _num(m0.get(campo), MASK_DEFAULTS.get(campo, 0.0))
                    b = _num(m1.get(campo), MASK_DEFAULTS.get(campo, 0.0))
                    saida[campo] = a + (b - a) * u
            if m1.get("shape"):
                saida["shape"] = m1["shape"]
            if m1.get("points"):
                saida["points"] = m1["points"]
            return saida
    return dict(poses[-1][1])


# -- chroma key (item 40) ----------------------------------------------
CHROMA_PRESETS: Dict[str, Dict[str, Any]] = {
    "green": {"color": "0x00FF00", "similarity": 0.30, "blend": 0.10, "spill": "green"},
    "blue": {"color": "0x0000FF", "similarity": 0.30, "blend": 0.10, "spill": "blue"},
    "custom": {"color": "0x00FF00", "similarity": 0.25, "blend": 0.08, "spill": "green"},
}


def normalize_chroma_key(raw: Any) -> Dict[str, Any]:
    """Limpa os controles do chroma key. Nunca levanta.

    `tolerance` e o nome do Premiere para `similarity`; aceita os dois.
    `edge` vira `blend` (a suavidade da transicao da chave).
    """
    fonte = raw if isinstance(raw, dict) else {}
    preset = str(fonte.get("preset") or "green").strip().lower()
    if preset not in CHROMA_PRESETS:
        preset = "custom"
    base = dict(CHROMA_PRESETS[preset])
    cor = str(fonte.get("color") or base["color"])
    if not re.fullmatch('0x[0-9a-fA-F]{6}',cor):
        cor = base["color"]
    tolerancia = _clamp(
        _num(fonte.get("tolerance", fonte.get("similarity")), base["similarity"]),
        0.00001,
        1.0,
    )
    borda = _clamp(_num(fonte.get("edge", fonte.get("blend")), base["blend"]), 0.0, 1.0)
    spill = str(fonte.get("spill") or base["spill"]).strip().lower()
    if spill not in ("green", "blue"):
        spill = base["spill"]
    # Item 71: "luma" e um luma key (o brilho decide a chave), separado do
    # chroma key. "rgb"/"yuv" sao as chaves de cor. Item 72: "ultra" e a
    # chave de cor com os controles finos do Ultra Key (pedestal, shadow,
    # highlight, transparency, choke, soften e correcao de cor).
    engine = str(fonte.get("engine") or "rgb").strip().lower()
    if engine not in ("rgb", "yuv", "luma", "ultra"):
        engine = "yuv"
    # Item 71: garbage matte -- retangulo (fracoes do quadro) que LIMITA a
    # chave; fora dele o alfa vai a zero. Sem retangulo, nada e descartado.
    garbage = fonte.get("garbage")
    garbage_limpo = None
    if isinstance(garbage, dict):
        gx = _clamp(_num(garbage.get("x"), 0.0), 0.0, 0.99)
        gy = _clamp(_num(garbage.get("y"), 0.0), 0.0, 0.99)
        gw = _clamp(_num(garbage.get("w"), 1.0), 0.01, 1.0 - gx)
        gh = _clamp(_num(garbage.get("h"), 1.0), 0.01, 1.0 - gy)
        if gx > 0.0 or gy > 0.0 or gw < 1.0 or gh < 1.0:
            garbage_limpo = {
                "x": round(gx, 4),
                "y": round(gy, 4),
                "w": round(gw, 4),
                "h": round(gh, 4),
            }
    return {
        "enabled": bool(fonte.get('enabled', True)),
        "preset": preset,
        "color": cor,
        "similarity": tolerancia,
        "blend": borda,
        "spill": spill,
        "suppress": bool(fonte.get("suppress", True)),
        "feather": _clamp(_num(fonte.get("feather"), 0.0), 0.0, MAX_FEATHER),
        "matte": str(fonte.get("matte") or "none").strip().lower(),
        "engine": engine,
        "garbage": garbage_limpo,
        # Item 72 (Ultra Key): controles do matte e da cor.
        "pedestal": _clamp(_num(fonte.get("pedestal"), 0.0), -0.5, 0.5),
        "shadow": _clamp(_num(fonte.get("shadow"), 0.0), 0.0, 0.95),
        "highlight": _clamp(_num(fonte.get("highlight"), 1.0), 0.05, 1.0),
        "transparency": _clamp(_num(fonte.get("transparency"), 1.0), 0.0, 1.0),
        "choke": _clamp(_num(fonte.get("choke"), 0.0), 0.0, 1.0),
        "soften": _clamp(_num(fonte.get("soften"), 0.0), 0.0, 50.0),
        "correctHue": _clamp(_num(fonte.get("correctHue"), 0.0), -180.0, 180.0),
        "correctSaturation": _clamp(_num(fonte.get("correctSaturation"), 0.0), -1.0, 1.0),
    }


def _garbage_boxes(garbage: Any) -> str:
    """Item 71: 4 `drawbox` transparentes apagando tudo FORA do retangulo.

    Devolve a string com virgula inicial (para encaixar na cadeia), ou "".
    """
    if not isinstance(garbage, dict):
        return ""
    x, y, w, h = garbage["x"], garbage["y"], garbage["w"], garbage["h"]
    caixas = [
        f"drawbox=x=0:y=0:w=iw:h=ih*{y:.4f}:color=black@0:t=fill:replace=1",
        f"drawbox=x=0:y=ih*{y + h:.4f}:w=iw:h=ih*{max(0.0, 1.0 - y - h):.4f}"
        ":color=black@0:t=fill:replace=1",
        f"drawbox=x=0:y=ih*{y:.4f}:w=iw*{x:.4f}:h=ih*{h:.4f}:color=black@0:t=fill:replace=1",
        f"drawbox=x=iw*{x + w:.4f}:y=ih*{y:.4f}:w=iw*{max(0.0, 1.0 - x - w):.4f}"
        f":h=ih*{h:.4f}:color=black@0:t=fill:replace=1",
    ]
    return "," + ",".join(caixas)


def _ultra_alpha_chain(
    cfg: Dict[str, Any], prefix: str, entrada: str
) -> Tuple[List[str], str]:
    """Item 72: niveis do matte (pedestal/shadow/highlight/transparency),
    soften, choke e correcao de cor do Ultra Key."""
    filtros = [f"{entrada}split=2[{prefix}ur][{prefix}ua]"]
    # Correcao de cor no RAMO RGB (nao mexe no matte).
    rgb = [f"[{prefix}ur]format=rgba"]
    if abs(cfg["correctHue"]) > 1e-3:
        rgb.append("format=yuv444p")
        rgb.append(f"hue=h={cfg['correctHue']:.3f}")
        rgb.append("format=rgba")
    if abs(cfg["correctSaturation"]) > 1e-3:
        if not any("yuv444p" in item for item in rgb):
            rgb.append("format=yuv444p")
        rgb.append(f"eq=saturation={1.0 + cfg['correctSaturation']:.4f}")
        rgb.append("format=rgba")
    filtros.append(",".join(rgb) + f"[{prefix}ur2]")
    # Niveis do matte: normaliza sombra/alta-luz e aplica pedestal/transparencia.
    faixa = max(1.0 / 255.0, cfg["highlight"] - cfg["shadow"])
    expr = (
        f"clip((val/255+({cfg['pedestal']:.5f})-({cfg['shadow']:.5f}))"
        f"/{faixa:.5f}*{cfg['transparency']:.5f}*255,0,255)"
    )
    matte = [f"[{prefix}ua]alphaextract,format=gray", f"lutyuv=y='{expr}'"]
    if cfg["soften"] > 1e-3:
        matte.append(f"gblur=sigma={cfg['soften']:.2f}")
    if cfg["choke"] > 1e-3:
        # Choke = erode: desfoca o matte e corta num limiar ALTO (encolhe a
        # borda). O build nao tem `erode`/`dilate`.
        corte = 128.0 + cfg["choke"] * 110.0
        matte.append(f"gblur=sigma={cfg['choke'] * 4.0:.2f}")
        matte.append(f"lutyuv=y='if(gt(val,{corte:.1f}),255,0)'")
    filtros.append(",".join(matte) + f"[{prefix}ua2]")
    saida = f"[{prefix}um]"
    filtros.append(f"[{prefix}ur2][{prefix}ua2]alphamerge{saida}")
    return filtros, saida


def chroma_key_filters(
    raw: Any,
    *,
    video_label: str = "[0]",
    prefix: str = "ck",
    out_label: str = "[saida]",
) -> List[str]:
    """Chave de cor completa: key -> spill -> borda -> feather -> matte.

    `engine=rgb` usa `colorkey` (opera em RGB, que e o que o conta-gotas do
    usuario ve); `engine=yuv` usa `chromakey`. `matte=alpha` devolve so o
    canal alfa -- a "vista de matte" do Premiere -- em vez do video recortado.

    O `despill` vem ANTES do feather: a cor que sobra na borda e justamente
    a que o desfoque espalharia para dentro do recorte.
    """
    cfg = normalize_chroma_key(raw)
    # Item 72: o engine "ultra" e a chave de cor (colorkey) com os controles
    # finos aplicados depois.
    engine = cfg["engine"]
    if engine == "luma":
        # Luma key: o brilho acima do limiar fica. Sem despill (nao ha cor).
        key = (
            f"lumakey=threshold=0.10:tolerance={cfg['similarity']:.5f}"
            f":softness={cfg['blend']:.5f}"
        )
    elif engine in ("rgb", "ultra"):
        key = (
            f"colorkey=color={cfg['color']}:similarity={cfg['similarity']:.5f}"
            f":blend={cfg['blend']:.5f}"
        )
    else:
        key = (
            f"chromakey=color={cfg['color']}:similarity={cfg['similarity']:.5f}"
            f":blend={cfg['blend']:.5f}"
        )
    filtros = [f"{video_label}format=rgba,{key}{_garbage_boxes(cfg['garbage'])}[{prefix}key]"]
    atual = f"[{prefix}key]"
    if cfg["suppress"] and engine != "luma":
        filtros.append(f"{atual}despill=type={cfg['spill']}:mix=0.5[{prefix}dsp]")
        atual = f"[{prefix}dsp]"
    if engine == "ultra":
        ultra_filtros, atual = _ultra_alpha_chain(cfg, prefix, atual)
        filtros.extend(ultra_filtros)
    if cfg["feather"] > 0.0:
        filtros.append(f"{atual}split=2[{prefix}f1][{prefix}f2]")
        filtros.append(
            f"[{prefix}f1]alphaextract,gblur=sigma={cfg['feather']:.2f}[{prefix}fe]"
        )
        filtros.append(f"[{prefix}f2]format=rgba,colorchannelmixer=aa=1[{prefix}fb]")
        filtros.append(f"[{prefix}fb][{prefix}fe]alphamerge[{prefix}fim]")
        atual = f"[{prefix}fim]"
    if cfg["matte"] == "alpha":
        filtros.append(f"{atual}alphaextract,format=gray{out_label}")
    else:
        filtros.append(f"{atual}format=rgba{out_label}")
    return filtros


# -- track matte (item 41) ---------------------------------------------
TRACK_MATTE_KINDS: Tuple[str, ...] = ("alpha", "luma", "none")


def normalize_track_matte(raw: Any) -> str:
    chave = str(raw or "none").strip().lower()
    return chave if chave in TRACK_MATTE_KINDS else "none"


def track_matte_filters(
    kind: Any = "alpha",
    *,
    base_label: str = "[0]",
    matte_label: str = "[1]",
    prefix: str = "tm",
    out_label: str = "[saida]",
    invert: bool = False,
) -> List[str]:
    """Track matte: a faixa de cima vira a mascara da de baixo.

    * ``alpha`` -- usa o ALFA da faixa de cima;
    * ``luma``  -- usa a LUMINANCIA (branco revela, preto esconde), o que
      permite usar um video qualquer como mascara sem canal alfa.

    Sem matte (`none`), devolve vazio: o chamador segue sem camada extra.
    """
    chave = normalize_track_matte(kind)
    if chave == "none":
        return []
    # `alphaextract` exige entrada COM alfa: sem o `format=rgba` antes, um
    # matte yuv420p (o caso comum) faz o grafo inteiro nao produzir pacote.
    filters = []
    if chave == 'alpha':
        filters.append(f'{matte_label}format=rgba,alphaextract[{prefix}raw]')
    else:
        filters.extend([
            f'{matte_label}format=rgba,split=2[{prefix}lum][{prefix}alp]',
            f'[{prefix}lum]format=gray[{prefix}gray]',
            f'[{prefix}alp]alphaextract[{prefix}alpha]',
            f'[{prefix}gray][{prefix}alpha]blend=all_mode=multiply[{prefix}raw]',
        ])
    filters.append(f'[{prefix}raw]' + ('negate,' if invert else '') + f'format=gray[{prefix}matte]')
    filters.extend(intersect_alpha_filters(base_label, f'[{prefix}matte]', prefix=prefix+'mix', out_label=out_label))
    return filters


def intersect_alpha_filters(base_label, mask_label, *, prefix, out_label):
    """A mask narrows existing alpha; it must never restore keyed pixels."""
    return [
        f'{base_label}format=rgba,split=2[{prefix}rgb][{prefix}asrc]',
        f'[{prefix}asrc]alphaextract[{prefix}old]',
        f'[{prefix}old]{mask_label}blend=all_mode=multiply[{prefix}combined]',
        f'[{prefix}rgb][{prefix}combined]alphamerge{out_label}',
    ]


def scale_mask(raw, source_width, source_height, width, height):
    if not isinstance(raw,dict):return raw
    clean=normalize_mask(raw,source_width,source_height)
    sx=width/max(1,source_width);sy=height/max(1,source_height)
    for key in ('x','w'):clean[key]*=sx
    for key in ('y','h'):clean[key]*=sy
    clean['points']=[(x*sx,y*sy) for x,y in clean['points']]
    for key in ('feather','expansion'):clean[key]*=min(sx,sy)
    clean['_renderScale']=min(sx,sy)
    return clean
