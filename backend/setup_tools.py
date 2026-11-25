"""Instalação autônoma dos componentes que o editor precisa.

Cada componente sabe se verificar e quais comandos executar. A instalação roda
em uma tarefa com progresso, para a interface não ficar travada.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = BASE_DIR / ".venv"


def venv_python() -> str:
    exe = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    path = VENV_DIR / exe
    if path.exists():
        return str(path)
    return sys.executable


def ollama_executable() -> str:
    found = shutil.which("ollama")
    if found:
        return found
    candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(candidate) if candidate.exists() else ""


def _winget() -> str:
    return shutil.which("winget") or ""


def check_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def check_whisper() -> bool:
    exe = venv_python()
    result = subprocess.run([exe, "-c", "import faster_whisper"], capture_output=True, timeout=180)
    return result.returncode == 0


# Tamanhos de modelo aceitos pelo Faster Whisper (CPU). Ordem = qualidade crescente.
WHISPER_SIZES = ("tiny", "base", "small", "medium", "large-v3")
# Tamanho padrao: bom equilibrio entre qualidade em portugues e uso de CPU.
WHISPER_DEFAULT_SIZE = "small"


def whisper_cache_roots() -> List[Path]:
    roots: List[Path] = []
    for raw in (
        os.environ.get("HUGGINGFACE_HUB_CACHE", ""),
        (str(Path(os.environ["HF_HOME"]).expanduser() / "hub") if os.environ.get("HF_HOME") else ""),
        str(Path.home() / ".cache" / "huggingface" / "hub"),
    ):
        if raw:
            path = Path(raw).expanduser()
            if path not in roots:
                roots.append(path)
    return roots


def installed_whisper_models() -> List[str]:
    """Lista os tamanhos de modelo Faster Whisper ja baixados e validos."""
    found: List[str] = []
    for root in whisper_cache_roots():
        if not root.is_dir():
            continue
        for repo in root.glob("models--Systran--faster-whisper-*"):
            size = repo.name.split("faster-whisper-", 1)[-1]
            if size in found:
                continue
            for snapshot in (repo / "snapshots").glob("*") if (repo / "snapshots").is_dir() else []:
                if (snapshot / "model.bin").is_file() and (snapshot / "config.json").is_file():
                    found.append(size)
                    break
    return found


def check_whisper_model() -> bool:
    """True quando existe pelo menos um modelo de legendas pronto para uso."""
    return bool(installed_whisper_models())


def check_ollama() -> bool:
    return bool(ollama_executable())


def _whisper_size(model: str) -> str:
    """Aceita tanto um tamanho ('small') quanto uma tag de LLM ('gemma3:4b')."""
    candidate = (model or "").strip().lower()
    if candidate in WHISPER_SIZES:
        return candidate
    return WHISPER_DEFAULT_SIZE


def build_commands(component: str, model: str = "gemma3:4b") -> List[List[str]]:
    winget = _winget()
    if component == "ffmpeg":
        if not winget:
            return []
        # --scope user evita exigir permissão de administrador
        return [[winget, "install", "-e", "--id", "Gyan.FFmpeg", "--scope", "user",
                 "--accept-source-agreements", "--accept-package-agreements"]]
    if component == "whisper":
        return [[venv_python(), "-m", "pip", "install", "--upgrade", "faster-whisper"]]
    if component == "whisper-model":
        # Baixa os pesos do modelo para o cache do Hugging Face. Sem isso a lib
        # fica instalada mas as legendas falham com OFFLINE_ASR_UNAVAILABLE.
        size = _whisper_size(model)
        script = (
            "from faster_whisper.utils import download_model;"
            f"p = download_model('{size}');"
            "print('MODELO PRONTO EM:', p)"
        )
        return [[venv_python(), "-c", script]]
    if component == "ollama":
        if not winget:
            return []
        return [[winget, "install", "-e", "--id", "Ollama.Ollama",
                 "--accept-source-agreements", "--accept-package-agreements"]]
    if component == "ollama-model":
        exe = ollama_executable()
        if not exe:
            return []
        return [[exe, "pull", model]]
    if component == "deps":
        return [[venv_python(), "-m", "pip", "install", "-r", str(BASE_DIR / "requirements.txt")]]
    return []


COMPONENTS: Dict[str, Dict[str, Any]] = {
    "ffmpeg": {"label": "FFmpeg", "check": check_ffmpeg, "installable": True},
    "whisper": {"label": "Faster Whisper", "check": check_whisper, "installable": True},
    "whisper-model": {"label": "Modelo de legendas", "check": check_whisper_model, "installable": True},
    "ollama": {"label": "Ollama", "check": check_ollama, "installable": True},
    "ollama-model": {"label": "Modelo local", "check": lambda: False, "installable": True},
    "deps": {"label": "Dependências Python", "check": lambda: True, "installable": True},
}


def install(
    component: str,
    model: str = "gemma3:4b",
    on_progress: Optional[Callable[[str, int], None]] = None,
    timeout: int = 3600,
) -> Dict[str, Any]:
    """Executa a instalação de um componente, reportando progresso."""
    commands = build_commands(component, model)
    if not commands:
        return {"ok": False, "error": "Não há como instalar este componente nesta máquina."}

    log: List[str] = []
    for index, command in enumerate(commands, start=1):
        if on_progress:
            on_progress(f"Executando passo {index} de {len(commands)}", 10)
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert process.stdout is not None
        for line in process.stdout:
            line = line.rstrip()
            if line:
                log.append(line)
                if on_progress and len(log) % 5 == 0:
                    on_progress(f"Executando passo {index} de {len(commands)}", min(90, 10 + len(log) // 2))
        process.wait(timeout=timeout)
        if process.returncode != 0:
            return {
                "ok": False,
                "error": f"O comando terminou com código {process.returncode}.",
                "log": log[-40:],
            }

    if on_progress:
        on_progress("Concluído", 100)
    return {"ok": True, "log": log[-40:]}
