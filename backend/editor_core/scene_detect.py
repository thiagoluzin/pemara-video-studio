"""Deteccao de corte de cena (item 21): FFmpeg `scene` + `showinfo`.

Puro (so parsing) + um helper de filtro. Quem executa o FFmpeg e a suite
(`detect_asset_scenes`). O `select=gt(scene,T)` mantem apenas os quadros cujo
score de mudanca supera T; o `showinfo` imprime o `pts_time` de cada um -- que
e o instante do corte.
"""

from __future__ import annotations

import re

from .common import *  # noqa: F401,F403

__all__ = [
    "parse_showinfo_scenes",
    "parse_blackdetect",
    "parse_freezedetect",
    "parse_flashdetect",
    "parse_frame_times",
    "scene_filter",
    "black_filter",
    "freeze_filter",
    "flash_filter",
]

_PTS = re.compile(r"pts_time:\s*([0-9]+(?:\.[0-9]+)?)")
_BLACK = re.compile(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)")
_FREEZE_START = re.compile(r"freeze_start:\s*([0-9.]+)")
_FREEZE_END = re.compile(r"freeze_end:\s*([0-9.]+)")


def scene_filter(threshold: float) -> str:
    """Filtro de selecao de cortes por limiar de score (0..1)."""
    valor = max(0.01, min(1.0, float(threshold)))
    return f"select='gt(scene,{valor:.4f})',showinfo"


def parse_showinfo_scenes(output: Any) -> List[float]:
    """Timestamps (segundos) dos quadros de corte no stderr do `showinfo`."""
    tempos: List[float] = []
    for linha in str(output or "").splitlines():
        if "pts_time:" not in linha:
            continue
        achado = _PTS.search(linha)
        if achado is None:
            continue
        try:
            instante = float(achado.group(1))
        except ValueError:
            continue
        if instante >= 0.0:
            tempos.append(round(instante, 3))
    return sorted(set(tempos))


def black_filter(min_duration: float = 0.3, pixel_threshold: float = 0.10) -> str:
    """Item 348: trechos pretos (blackdetect)."""
    dur = max(0.05, float(min_duration))
    pix = max(0.0, min(1.0, float(pixel_threshold)))
    return f"blackdetect=d={dur:.3f}:pic_th={pix:.3f}"


def freeze_filter(noise_db: float = -60.0, min_duration: float = 0.5) -> str:
    """Item 346: quadros congelados/repetidos (freezedetect)."""
    ruido = max(-100.0, min(-1.0, float(noise_db)))
    dur = max(0.1, float(min_duration))
    return f"freezedetect=n={ruido:.1f}dB:d={dur:.3f}"


def parse_blackdetect(output: Any) -> List[Dict[str, float]]:
    """Trechos pretos: [{start, end}]."""
    achados: List[Dict[str, float]] = []
    for linha in str(output or "").splitlines():
        achado = _BLACK.search(linha)
        if achado is None:
            continue
        try:
            inicio = max(0.0, float(achado.group(1)))
            fim = max(inicio, float(achado.group(2)))
        except ValueError:
            continue
        achados.append({"start": round(inicio, 3), "end": round(fim, 3)})
    achados.sort(key=lambda item: (item["start"], item["end"]))
    return achados


def parse_freezedetect(output: Any) -> List[Dict[str, float]]:
    """Trechos congelados: pareia freeze_start/freeze_end (em ordem)."""
    textos = str(output or "")
    inicios = [float(m.group(1)) for m in _FREEZE_START.finditer(textos)]
    fins = [float(m.group(1)) for m in _FREEZE_END.finditer(textos)]
    achados: List[Dict[str, float]] = []
    for indice, inicio in enumerate(inicios):
        fim = fins[indice] if indice < len(fins) else inicio
        achados.append(
            {"start": round(max(0.0, inicio), 3), "end": round(max(inicio, fim), 3)}
        )
    achados.sort(key=lambda item: (item["start"], item["end"]))
    return achados


def flash_filter(min_duration: float = 0.02, pixel_threshold: float = 0.90) -> str:
    """Item 350: quadros claros (flash) -- inverte e usa blackdetect.

    O `negate` transforma o quadro branco em preto e o `blackdetect` o acha;
    o `pic_th` alto evita confundir cena clara com flash.
    """
    dur = max(0.01, float(min_duration))
    pix = max(0.0, min(1.0, float(pixel_threshold)))
    return f"negate,blackdetect=d={dur:.3f}:pic_th={pix:.3f}"


def parse_flashdetect(output: Any) -> List[Dict[str, float]]:
    """Trechos claros (saida ja invertida do `flash_filter`)."""
    return parse_blackdetect(output)


def parse_frame_times(output: Any, fps: float, tolerance: float = 1.5) -> List[Dict[str, Any]]:
    """Item 347: buracos na sequencia de timestamps (quadros perdidos).

    Recebe o CSV do FFprobe (`best_effort_timestamp_time`, um por linha) e
    marca cada salto maior que ``tolerance`` quadros esperados.
    """
    taxa = float(fps) if float(fps or 0.0) > 0.0 else 30.0
    esperado = 1.0 / taxa
    tempos: List[float] = []
    for linha in str(output or "").splitlines():
        texto = linha.strip().split(",")[0] if linha.strip() else ""
        try:
            tempos.append(float(texto))
        except ValueError:
            continue
    tempos.sort()
    buracos: List[Dict[str, Any]] = []
    for anterior, atual in zip(tempos, tempos[1:], strict=False):
        delta = atual - anterior
        if delta > esperado * max(1.0, float(tolerance)):
            faltando = max(1, int(round(delta / esperado)) - 1)
            buracos.append(
                {
                    "start": round(anterior, 3),
                    "end": round(atual, 3),
                    "missing": faltando,
                }
            )
    buracos.sort(key=lambda item: (item["start"], item["end"]))
    return buracos
