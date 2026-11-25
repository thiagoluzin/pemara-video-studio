"""Item 32: graficos responsivos -- a mesma arte em 16:9, 9:16, 1:1 e 4:5.

O Premiere tem "Responsive Design": ao trocar a proporcao do quadro, a
marca d'agua, o titulo e o lower third acompanham, em vez de ficarem
gigantes num quadro estreito ou sumirem num largo.

Aqui a regra e uma so e ela mora neste modulo (puro: sem disco, sem FFmpeg):

**o grafico guarda o tamanho como fracao da largura do quadro, mas o que
tem de se preservar ao reenquadrar e o tamanho relativo ao lado MENOR.**

Por que o lado menor? Porque os quatro presets tem o lado menor em 1080
(1920x1080, 1080x1920, 1080x1080, 1080x1350). Preservar a fracao da largura
faria um logo de 346 px virar 194 px ao passar de 16:9 para 9:16 -- ele
"encolheria" exatamente quando o quadro ficou mais estreito, que e o
oposto do que o usuario espera. Preservando o lado menor, o logo continua
com os mesmos 346 px e a composicao continua legivel.

Os presets sao resolucoes, nao so proporcoes: o projeto precisa de
width/height concretos para renderizar.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .overlay_graph import OVERLAY_DEFAULTS, OVERLAY_RANGES
from .render_graph import clamp, num

__all__ = [
    "ASPECT_PRESETS",
    "ASPECT_PRESET_IDS",
    "aspect_of",
    "normalize_aspect",
    "preset_dimensions",
    "reframe_overlays",
    "responsive_scale",
]

# id -> (largura, altura, rotulo). Todos com o lado menor em 1080: trocar de
# preset nao muda a qualidade, so o enquadramento.
ASPECT_PRESETS: Dict[str, Tuple[int, int, str]] = {
    "16:9": (1920, 1080, "16:9 horizontal"),
    "9:16": (1080, 1920, "9:16 vertical"),
    "1:1": (1080, 1080, "1:1 quadrado"),
    "4:5": (1080, 1350, "4:5 retrato"),
}

ASPECT_PRESET_IDS: Tuple[str, ...] = ("16:9", "9:16", "1:1", "4:5")

# Tolerancia para casar uma resolucao com um preset (o render pode arredondar).
_TOLERANCIA = 1e-6


def normalize_aspect(raw: Any) -> str:
    """Id de preset a partir do que vier (UI, JSON, teste). Nunca levanta."""
    chave = str(raw or "").strip().lower().replace(" ", "")
    if chave in ASPECT_PRESETS:
        return chave
    # Apelidos que a UI pode mandar sem querer.
    apelidos = {
        "horizontal": "16:9",
        "landscape": "16:9",
        "vertical": "9:16",
        "portrait": "9:16",
        "stories": "9:16",
        "quadrado": "1:1",
        "square": "1:1",
        "retrato": "4:5",
    }
    return apelidos.get(chave, "")


def preset_dimensions(preset: Any) -> Optional[Tuple[int, int]]:
    """(largura, altura) de um preset; None se nao existir."""
    chave = normalize_aspect(preset)
    if not chave:
        return None
    largura, altura, _rotulo = ASPECT_PRESETS[chave]
    return largura, altura


def aspect_of(width: Any, height: Any) -> str:
    """Preset que casa com uma resolucao; `""` se for uma proporcao propria."""
    largura, altura = num(width, 0.0), num(height, 0.0)
    if largura <= 0 or altura <= 0:
        return ""
    alvo = largura / altura
    for chave in ASPECT_PRESET_IDS:
        pw, ph, _rotulo = ASPECT_PRESETS[chave]
        if abs((pw / ph) - alvo) <= _TOLERANCIA:
            return chave
    return ""


def responsive_scale(
    scale: Any,
    origem: Tuple[float, float],
    destino: Tuple[float, float],
) -> float:
    """Novo `overlayScale` que mantem o grafico do mesmo tamanho EM PIXELS.

    A fracao da largura muda; o tamanho relativo ao lado menor, nao.
    """
    baixo, alto = OVERLAY_RANGES["overlayScale"]
    atual = clamp(num(scale, OVERLAY_DEFAULTS["overlayScale"]), baixo, alto)
    ow, oh = max(1.0, num(origem[0], 1.0)), max(1.0, num(origem[1], 1.0))
    dw, dh = max(1.0, num(destino[0], 1.0)), max(1.0, num(destino[1], 1.0))
    # largura_em_px / lado_menor  ==  constante
    # (ow * atual) / min(ow, oh)  ==  (dw * novo) / min(dw, dh)
    novo = atual * (ow / min(ow, oh)) * (min(dw, dh) / dw)
    return round(clamp(novo, baixo, alto), 4)


def reframe_overlays(
    clips: Any,
    origem: Tuple[float, float],
    destino: Tuple[float, float],
) -> List[Dict[str, Any]]:
    """Sobrepoe o novo `overlayScale` de cada clipe de sobreposicao.

    Devolve `[{clipId, overlayScale}]` -- quem chama decide como gravar, o
    que mantem este modulo sem efeito colateral. Clipes fora da V2 nao tem
    `overlayScale` e sao ignorados.
    """
    if not isinstance(clips, list):
        return []
    saida: List[Dict[str, Any]] = []
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        if str(clip.get("track") or "") != "overlay":
            continue
        cid = str(clip.get("clipId") or "")
        if not cid:
            continue
        saida.append(
            {
                "clipId": cid,
                "overlayScale": responsive_scale(
                    clip.get("overlayScale"), origem, destino
                ),
            }
        )
    return saida
