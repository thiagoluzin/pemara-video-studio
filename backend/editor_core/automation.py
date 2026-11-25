"""Automacao de parametros (itens 344/345) -- nucleo PURO.

Os cinco modos do Premiere decidem o que fazer com os keyframes de um
parametro quando a reproducao (ou o usuario) captura amostras ``{t, v}``:

* ``off``   -- ignora a automacao; o valor estatico manda;
* ``read``  -- toca a automacao existente e NAO grava;
* ``write`` -- grava por cima de TUDO (substitui a faixa inteira do parametro);
* ``latch`` -- igual a ``write`` para um lote de captura (grava ate parar);
* ``touch`` -- grava so o trecho tocado; fora da faixa, os pontos antigos ficam.

Sem Qt, sem FFmpeg, sem arquivo: testavel na suite rapida. A interpolacao
continua sendo a de ``keyframes.py`` (a mesma do render).
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

from .keyframe_editor import MIN_KEYFRAME_GAP, keyframe_range
from .keyframes import normalize_keyframes
from .render_graph import clamp, num

__all__ = [
    "AUTOMATION_MODES",
    "normalize_automation_mode",
    "automation_records",
    "apply_automation",
]

AUTOMATION_MODES = ("off", "read", "write", "latch", "touch")
_RECORDING_MODES = ("write", "latch", "touch")


def normalize_automation_mode(value: Any) -> str:
    """Modo valido ou ``off`` (nunca levanta: a UI manda qualquer coisa)."""
    modo = str(value or "").strip().lower()
    return modo if modo in AUTOMATION_MODES else "off"


def automation_records(mode: Any) -> bool:
    """True se o modo grava keyframes a partir das amostras."""
    return normalize_automation_mode(mode) in _RECORDING_MODES


def _samples_to_points(samples: Iterable[Any], prop: str) -> List[Dict[str, Any]]:
    """Amostras {t, v} -> pontos normalizados, ordenados e sem sobreposicao."""
    low, high = keyframe_range(prop)
    pontos: List[Dict[str, Any]] = []
    for amostra in samples or []:
        origem = amostra if isinstance(amostra, dict) else {}
        t = num(origem.get("t"), None)
        v = num(origem.get("v"), None)
        if t is None or v is None:
            continue
        t = max(0.0, float(t))
        v = clamp(float(v), low, high)
        kind = str(origem.get("kind") or "linear").strip().lower() or "linear"
        if pontos and abs(pontos[-1]["t"] - t) <= MIN_KEYFRAME_GAP:
            pontos[-1] = {"t": pontos[-1]["t"], "v": v, "kind": kind}
            continue
        pontos.append({"t": t, "v": v, "kind": kind})
    pontos.sort(key=lambda ponto: ponto["t"])
    return pontos


def _replace_prop(
    keyframes: Any, prop: str, points: List[Dict[str, Any]]
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for chave, valor in normalize_keyframes(keyframes).items():
        if chave != prop:
            out[chave] = valor
    if points:
        out[prop] = points
    return normalize_keyframes(out)


def apply_automation(
    keyframes: Any,
    prop: str,
    samples: Iterable[Any],
    mode: Any = "write",
) -> Dict[str, Any]:
    """Devolve os keyframes novos conforme o modo de automacao.

    ``off``/``read`` nao gravam (devolve o que ja havia). ``write``/``latch``
    substituem a faixa do parametro. ``touch`` troca apenas os pontos dentro
    do intervalo capturado, preservando os de fora.
    """
    base = normalize_keyframes(keyframes)
    modo = normalize_automation_mode(mode)
    if modo not in _RECORDING_MODES:
        return base
    novos = _samples_to_points(samples, prop)
    if not novos:
        return base
    if modo in ("write", "latch"):
        return _replace_prop(base, prop, novos)
    # touch: preserva o que esta fora da janela capturada.
    inicio = novos[0]["t"]
    fim = novos[-1]["t"]
    antigos = list(base.get(prop, []))
    mantidos = [
        ponto
        for ponto in antigos
        if ponto["t"] < inicio - MIN_KEYFRAME_GAP
        or ponto["t"] > fim + MIN_KEYFRAME_GAP
    ]
    combinados = sorted(mantidos + novos, key=lambda ponto: ponto["t"])
    return _replace_prop(base, prop, combinados)
