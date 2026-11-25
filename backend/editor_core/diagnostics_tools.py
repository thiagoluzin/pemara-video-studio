"""Diagnosticos de audio e de plugins (itens 416/417).

O de audio lista os dispositivos de captura/entrada que o FFmpeg enxerga
(dshow no Windows, avfoundation no macOS, alsa no Linux). O parser e puro e
testavel; a chamada ao FFmpeg e best-effort (nunca derruba a UI).

O de plugins resume o que esta carregado (efeitos, transicoes, efeitos de
audio, motores de voz) e aponta pastas de plugins externos, se existirem.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

from .common import *  # noqa: F401,F403

__all__ = ["DiagnosticsMixin", "parse_dshow_devices", "parse_decoders"]

# Item 260: codecs de camera/RAW comuns. O editor so promete o que o FFmpeg
# local tem (o plano diz "somente quando houver decoder local legalmente
# disponivel").
CAMERA_CODECS = (
    "prores",
    "dnxhd",
    "cfhd",
    "dpx",
    "exr",
    "rawvideo",
    "v210",
    "qdraw",
    "mjpeg",
    "ffv1",
)


def parse_decoders(texto: Any) -> List[str]:
    """Nomes das PRIMEIRAS colunas de `ffmpeg -decoders` (o codec em si)."""
    nomes: List[str] = []
    for linha in str(texto or "").splitlines():
        partes = linha.split()
        if len(partes) >= 2 and len(partes[0]) == 6 and partes[0][0] in "VAS":
            nomes.append(partes[1])
    return nomes

_DSHOW = re.compile(r'"([^"]+)"\s*\((audio|video)\)')


def parse_dshow_devices(texto: Any) -> List[Dict[str, str]]:
    """Extrai `"Nome" (audio|video)` da listagem do dshow."""
    achados: List[Dict[str, str]] = []
    vistos: set[str] = set()
    for nome, kind in _DSHOW.findall(str(texto or "")):
        chave = f"{kind}:{nome}"
        if chave in vistos:
            continue
        vistos.add(chave)
        achados.append({"name": nome, "kind": kind})
    return achados


def _audio_device_command(ffmpeg: str, platform: str) -> List[str]:
    if platform.startswith("win"):
        return [
            ffmpeg, "-hide_banner", "-list_devices", "true",
            "-f", "dshow", "-i", "dummy",
        ]
    if platform == "darwin":
        return [
            ffmpeg, "-hide_banner", "-f", "avfoundation",
            "-list_devices", "true", "-i", "",
        ]
    return [ffmpeg, "-hide_banner", "-sources", "alsa"]


class DiagnosticsMixin:
    def audio_diagnostics(self) -> Dict[str, Any]:
        """Item 416: dispositivos de audio de entrada vistos pelo FFmpeg."""
        cmd = _audio_device_command(
            str(getattr(self, "ffmpeg", "ffmpeg")), sys.platform
        )
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=20,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "platform": sys.platform, "devices": [], "error": str(exc)[:200]}
        texto = (proc.stderr or "") + (proc.stdout or "")
        dispositivos = parse_dshow_devices(texto)
        if not dispositivos and sys.platform.startswith("linux"):
            dispositivos = [
                {"name": linha.strip(), "kind": "audio"}
                for linha in texto.splitlines()
                if linha.strip() and "ALSA" not in linha
            ]
        return {
            "ok": True,
            "platform": sys.platform,
            "devices": dispositivos,
            "count": len(dispositivos),
        }

    def camera_formats(self) -> Dict[str, Any]:
        """Item 260: quais codecs de camera/RAW o FFmpeg local decodifica."""
        cmd = [str(getattr(self, "ffmpeg", "ffmpeg")), "-hide_banner", "-decoders"]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=20,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "formats": [], "error": str(exc)[:200]}
        disponiveis = set(parse_decoders(proc.stdout))
        formatos = [
            {"codec": codec, "supported": codec in disponiveis}
            for codec in CAMERA_CODECS
        ]
        return {
            "ok": True,
            "formats": formatos,
            "supportedCount": sum(1 for f in formatos if f["supported"]),
        }

    def plugin_diagnostics(self) -> Dict[str, Any]:
        """Item 417: o que esta carregado no editor."""
        from .effects_registry import EFFECTS
        from .transitions_registry import TRANSITIONS
        from .audio_registry import AUDIO_EFFECTS

        externos: List[Dict[str, str]] = []
        for base in (self.root.parent / "plugins", Path.home() / ".pemara" / "plugins"):
            if base.is_dir():
                for arquivo in sorted(base.glob("*.pyscript")):
                    externos.append({"name": arquivo.name, "path": str(arquivo)})
        return {
            "ok": True,
            "videoEffects": len(EFFECTS),
            "transitions": len(TRANSITIONS),
            "audioEffects": len(AUDIO_EFFECTS),
            "external": externos,
            "count": len(EFFECTS) + len(TRANSITIONS) + len(AUDIO_EFFECTS),
        }
