"""Mapeamento completo do que o editor precisa para rodar nativamente.

Cada item responde: está presente? onde? qual versão? dá para instalar agora?
O resultado alimenta o assistente de instalação e os botões de "instalar".
"""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = BASE_DIR / ".venv"

FFMPEG_ENCODERS = {
    "h264_nvenc": "H.264 por GPU (NVENC)",
    "hevc_nvenc": "H.265/HEVC por GPU (NVENC)",
    "h264_amf": "H.264 por GPU AMD (AMF)",
    "h264_qsv": "H.264 por GPU Intel (QuickSync)",
    "libx264": "H.264 por CPU",
    "libx265": "H.265 por CPU",
    "libvpx-vp9": "VP9 (WebM)",
    "aac": "Áudio AAC",
    "libmp3lame": "Áudio MP3",
}

FFMPEG_FILTERS = {
    "drawtext": "Queimar texto no vídeo",
    "subtitles": "Legendas (SRT/ASS)",
    "ass": "Legendas avançadas ASS",
    "overlay": "Sobrepor camadas",
    "amix": "Misturar áudios",
    "concat": "Juntar clipes",
    "fps": "Ajustar FPS",
    "scale": "Redimensionar",
    "palettegen": "Gerar GIF",
}


def _run(command: List[str], timeout: int = 25) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(command, 1, "", str(exc))


def _which(name: str) -> str:
    return shutil.which(name) or ""


def _python_version() -> str:
    return sys.version.split()[0]


def _venv_python() -> str:
    exe = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    path = VENV_DIR / exe
    return str(path) if path.exists() else ""


def _ffmpeg_path(ffprobe: bool = False) -> str:
    name = "ffprobe" if ffprobe else "ffmpeg"
    found = _which(name)
    if found:
        return found
    local = BASE_DIR / "bin" / f"{name}.exe"
    if local.exists():
        return str(local)
    return ""


def _ffmpeg_property(kind: str, name: str, ffmpeg: str) -> bool:
    if not ffmpeg:
        return False
    flag = "-encoders" if kind == "encoder" else "-filters"
    result = _run([ffmpeg, "-hide_banner", "-loglevel", "error", flag])
    return name in (result.stdout or "")


def _ollama_info(base_url: str) -> Dict[str, Any]:
    import urllib.error
    import urllib.request

    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        request = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(request, timeout=6) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {"installed": False, "running": False, "models": [], "baseUrl": base_url}
    models = [item.get("name") for item in (payload.get("models") or []) if item.get("name")]
    return {"installed": True, "running": True, "models": models, "baseUrl": base_url}


def _gpu_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {"available": False, "name": "", "memoryTotalGb": 0.0, "driver": ""}
    nvidia_smi = shutil.which("nvidia-smi") or str(Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "nvidia-smi.exe")
    if not Path(nvidia_smi).exists():
        return info
    result = _run([nvidia_smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"], timeout=30)
    if result.returncode != 0:
        return info
    line = (result.stdout or "").strip().splitlines()
    if not line:
        return info
    parts = [item.strip() for item in line[0].split(",")]
    info["available"] = True
    info["name"] = parts[0] if parts else ""
    try:
        info["memoryTotalGb"] = round(float(parts[1]) / 1024.0, 1) if len(parts) > 1 else 0.0
    except ValueError:
        info["memoryTotalGb"] = 0.0
    info["driver"] = parts[2] if len(parts) > 2 else ""
    return info


def _font_info() -> Dict[str, Any]:
    fonts_dir = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
    candidates = {
        "arialbd.ttf": "Arial Bold",
        "arial.ttf": "Arial",
        "seguisb.ttf": "Segoe UI Semibold",
        "segoeui.ttf": "Segoe UI",
        "verdanab.ttf": "Verdana Bold",
        "impact.ttf": "Impact",
    }
    found = {name: str(fonts_dir / file) for file, name in candidates.items() if (fonts_dir / file).exists()}
    return {"available": bool(found), "fonts": found, "default": found.get("Arial Bold") or (list(found.values())[0] if found else "")}


def _disk_info() -> Dict[str, Any]:
    try:
        usage = shutil.disk_usage(BASE_DIR)
        return {
            "freeGb": round(usage.free / (1024 ** 3), 1),
            "totalGb": round(usage.total / (1024 ** 3), 1),
            "low": usage.free < 5 * 1024 ** 3,
        }
    except OSError:
        return {"freeGb": 0.0, "totalGb": 0.0, "low": True}


def _python_package(name: str, venv_python: str) -> bool:
    if importlib.util.find_spec(name) is not None:
        return True
    if not venv_python:
        return False
    result = _run([venv_python, "-c", f"import {name}"], timeout=60)
    return result.returncode == 0


def scan(ollama_url: str = "http://127.0.0.1:11434") -> Dict[str, Any]:
    """Varre a máquina e devolve o mapa completo de requisitos."""
    ffmpeg = _ffmpeg_path()
    ffprobe = _ffmpeg_path(ffprobe=True)
    venv_python = _venv_python()

    encoders = {
        key: _ffmpeg_property("encoder", key, ffmpeg) for key in FFMPEG_ENCODERS
    }
    filters = {
        key: _ffmpeg_property("filter", key, ffmpeg) for key in FFMPEG_FILTERS
    }

    whisper_ok = _python_package("faster_whisper", venv_python)
    try:
        from setup_tools import installed_whisper_models

        whisper_models = installed_whisper_models()
    except Exception:
        whisper_models = []
    ollama = _ollama_info(ollama_url)

    return {
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "python": {
            "version": _python_version(),
            "ok": sys.version_info >= (3, 10),
            "venv": bool(venv_python),
            "venvPython": venv_python,
        },
        "ffmpeg": {
            "present": bool(ffmpeg),
            "path": ffmpeg,
            "ffprobe": bool(ffprobe),
            "ffprobePath": ffprobe,
            "encoders": encoders,
            "filters": filters,
            "gpuEncoding": any(encoders.get(k) for k in ("h264_nvenc", "h264_amf", "h264_qsv")),
        },
        "gpu": _gpu_info(),
        "whisper": {
            "present": whisper_ok,
            "models": whisper_models,
            "ready": bool(whisper_ok and whisper_models),
            "purpose": "Legendas automáticas e transcrição, em CPU",
            "installable": True,
        },
        "ollama": {**ollama, "purpose": "IA local na GPU (copiloto e roteiro)"},
        "fonts": _font_info(),
        "disk": _disk_info(),
        "voiceClone": {
            "present": bool(os.environ.get("MAESTRO_CHATTERBOX_PYTHON")),
            "purpose": "Clonagem de voz (Chatterbox)",
            "installable": False,
        },
    }


def requirements(scan_result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Transforma o scan em uma lista de requisitos com status e ação."""
    ffmpeg = scan_result.get("ffmpeg", {})
    whisper = scan_result.get("whisper", {})
    ollama = scan_result.get("ollama", {})
    python = scan_result.get("python", {})
    disk = scan_result.get("disk", {})

    items: List[Dict[str, Any]] = [
        {
            "id": "python",
            "label": "Python 3.10+",
            "purpose": "Roda o servidor do editor",
            "status": "ok" if python.get("ok") else "missing",
            "detail": python.get("version", ""),
            "installable": False,
        },
        {
            "id": "venv",
            "label": "Ambiente isolado (.venv)",
            "purpose": "Dependências sem poluir o sistema",
            "status": "ok" if python.get("venv") else "missing",
            "detail": python.get("venvPython") or "rode INSTALAR.bat",
            "installable": False,
        },
        {
            "id": "ffmpeg",
            "label": "FFmpeg + FFprobe",
            "purpose": "Exportar, converter, cortar, juntar e queimar texto",
            "status": "ok" if ffmpeg.get("present") and ffmpeg.get("ffprobe") else "missing",
            "detail": ffmpeg.get("path") or "não encontrado",
            "installable": True,
        },
        {
            "id": "nvenc",
            "label": "Codificação por GPU (NVENC)",
            "purpose": "Exportar muito mais rápido usando a placa de vídeo",
            "status": "ok" if ffmpeg.get("gpuEncoding") else "optional",
            "detail": (
                "NVENC disponível" if ffmpeg.get("encoders", {}).get("h264_nvenc")
                else "não detectado — o editor usa CPU, sem prejuízo de função"
            ),
            "installable": False,
        },
        {
            "id": "drawtext",
            "label": "Filtro drawtext",
            "purpose": "Inserir texto no vídeo (roteiro, títulos, chamadas)",
            "status": "ok" if ffmpeg.get("filters", {}).get("drawtext") else "missing",
            "detail": "disponível" if ffmpeg.get("filters", {}).get("drawtext") else "FFmpeg sem drawtext",
            "installable": False,
        },
        {
            "id": "whisper",
            "label": "Faster Whisper",
            "purpose": "Motor de legendas automáticas e transcrição local",
            "status": "ok" if whisper.get("present") else "recommended",
            "detail": "instalado" if whisper.get("present") else "não instalado (legendas desativadas)",
            "installable": True,
        },
        {
            "id": "whisper-model",
            "label": "Modelo de legendas (Whisper)",
            "purpose": "Pesos do modelo usados para transcrever a fala",
            "status": "ok" if whisper.get("models") else "recommended",
            "detail": (
                "modelo(s): " + ", ".join(whisper.get("models") or [])
                if whisper.get("models")
                else "nenhum modelo baixado — as legendas vão falhar até baixar"
            ),
            "installable": True,
        },
        {
            "id": "ollama",
            "label": "Ollama + modelo local",
            "purpose": "Copiloto e geração de texto do roteiro, na sua GPU",
            "status": "ok" if ollama.get("running") else "recommended",
            "detail": (
                f"rodando com {len(ollama.get('models') or [])} modelo(s)"
                if ollama.get("running") else "não está rodando"
            ),
            "installable": True,
        },
        {
            "id": "disk",
            "label": "Espaço em disco",
            "purpose": "Render e exportação",
            "status": "ok" if not disk.get("low") else "warning",
            "detail": f"{disk.get('freeGb', 0)} GB livres de {disk.get('totalGb', 0)} GB",
            "installable": False,
        },
    ]
    return items
