"""Audio Meters (item 188) -- niveis por canal via `astats`.

`parse_astats` e PURO e testavel sem FFmpeg: le a saida do filtro `astats` e
devolve, por canal, o pico e o RMS em dB e em escala linear (0..1). O valor
linear e o que alimenta a barra do medidor; o dB e o que o usuario le.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .common import EditorSuiteError

__all__ = ["audio_meters", "db_to_linear", "parse_astats"]

_CANAL = re.compile(r"Channel:\s*(\d+)")
_PICO = re.compile(r"Peak level dB:\s*(-?[0-9.]+|inf|-inf)")
_RMS = re.compile(r"RMS level dB:\s*(-?[0-9.]+|inf|-inf)")
_SILENCIO_DB = -120.0


def db_to_linear(db: Any) -> float:
    """dB -> 0..1 (abaixo de -120 dB e silencio)."""
    try:
        valor = float(db)
    except (TypeError, ValueError):
        return 0.0
    if valor != valor or valor <= _SILENCIO_DB:  # NaN ou silencio
        return 0.0
    return round(min(1.0, 10 ** (valor / 20.0)), 6)


def _para_db(texto: str) -> float:
    limpo = texto.strip().lower()
    if limpo in ("-inf", "inf"):
        return _SILENCIO_DB
    try:
        return round(float(limpo), 3)
    except ValueError:
        return _SILENCIO_DB


def parse_astats(texto: Any) -> Dict[str, Any]:
    """Le a saida do `astats` e monta os canais + o resumo geral."""
    canais: List[Dict[str, Any]] = []
    atual: Optional[Dict[str, Any]] = None
    overall: Optional[Dict[str, Any]] = None
    for linha in str(texto or "").splitlines():
        canal = _CANAL.search(linha)
        if canal:
            atual = {"channel": int(canal.group(1))}
            canais.append(atual)
            continue
        if "Overall" in linha:
            overall = {}
            continue
        alvo = overall if overall is not None else atual
        if alvo is None:
            continue
        pico = _PICO.search(linha)
        if pico:
            db = _para_db(pico.group(1))
            alvo["peakDb"] = db
            alvo["peak"] = db_to_linear(db)
            continue
        rms = _RMS.search(linha)
        if rms:
            db = _para_db(rms.group(1))
            alvo["rmsDb"] = db
            alvo["rms"] = db_to_linear(db)
    for item in canais:
        item.setdefault("peakDb", _SILENCIO_DB)
        item.setdefault("rmsDb", _SILENCIO_DB)
        item.setdefault("peak", 0.0)
        item.setdefault("rms", 0.0)
    return {
        "channels": canais,
        "overall": overall or {},
        "count": len(canais),
        "clipping": any(item["peak"] >= 0.999 for item in canais),
    }


def audio_meters(ffmpeg: str, source: Path) -> Dict[str, Any]:
    """Roda o `astats` no arquivo e devolve os niveis."""
    cmd = [
        ffmpeg, "-hide_banner", "-nostats", "-i", str(source),
        "-af", "astats=metadata=1:reset=0", "-f", "null", "-",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=1200,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EditorSuiteError(
            "AUDIO_METERS_FAILED", f"FFmpeg falhou: {exc}", 500
        ) from exc
    if proc.returncode != 0:
        raise EditorSuiteError(
            "AUDIO_METERS_FAILED",
            "Nao foi possivel medir os niveis do audio.",
            422,
            {"stderr": (proc.stderr or "")[-400:]},
        )
    return parse_astats(proc.stderr)
