"""Instalador do Editor de Vídeo com IA da Pemara.

Prepara todo o ambiente em uma única passada:
  1. cria a venv isolada (.venv)
  2. instala as dependências (requirements.txt)
  3. garante o FFmpeg/FFprobe
  4. instala o Ollama e baixa um modelo local (IA na GPU)
  5. cria as pastas de dados
  6. instala o Faster Whisper e baixa o modelo de legendas
  7. explica a clonagem de voz opcional

Uso:
    python instalar.py            # modo interativo
    python instalar.py --yes      # aceita os padrões
    python instalar.py --no-ai    # pula Ollama/modelo
    python instalar.py --no-extras  # pula legendas e voz
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VENV_DIR = BASE_DIR / ".venv"
DATA_DIR = BASE_DIR / "dados"

MIN_PYTHON = (3, 10)

# Tamanho do modelo Faster Whisper baixado pelo instalador.
# 'small' é o melhor custo/benefício para português rodando em CPU.
WHISPER_SIZE = "small"


def title(text: str) -> None:
    print("\n" + "=" * 62)
    print(f"  {text}")
    print("=" * 62)


def step(number: int, total: int, text: str) -> None:
    print(f"\n[{number}/{total}] {text}")


def ask(question: str, default: bool = True) -> bool:
    suffix = " [S/n]" if default else " [s/N]"
    try:
        answer = input(f"{question}{suffix}: ").strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer in ("s", "sim", "y", "yes")


def run(command: list[str], capture: bool = True, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=capture, text=True, timeout=timeout)


def find_ffmpeg() -> tuple[str, str]:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if ffmpeg and ffprobe:
        return ffmpeg, ffprobe
    for candidate in (
        r"C:\ffmpeg\bin",
        r"C:\Program Files\ffmpeg\bin",
        str(BASE_DIR / "bin"),
    ):
        exe = Path(candidate) / "ffmpeg.exe"
        probe = Path(candidate) / "ffprobe.exe"
        if exe.exists() and probe.exists():
            return str(exe), str(probe)
    return ffmpeg or "", ffprobe or ""


def install_ffmpeg(auto: bool) -> bool:
    ffmpeg, ffprobe = find_ffmpeg()
    if ffmpeg and ffprobe:
        print(f"    FFmpeg encontrado: {ffmpeg}")
        return True

    print("    FFmpeg não encontrado. Ele é obrigatório para exportar e converter.")
    if not (auto or ask("    Tentar instalar o FFmpeg agora (winget)?")):
        print("    Pulando. Instale manualmente depois: https://ffmpeg.org/download.html")
        return False

    winget = shutil.which("winget")
    if not winget:
        print("    winget não disponível. Instale o FFmpeg manualmente.")
        return False
    print("    Instalando FFmpeg (pode levar alguns minutos)...")
    result = run([winget, "install", "-e", "--id", "Gyan.FFmpeg", "--accept-source-agreements",
                  "--accept-package-agreements"], timeout=1200)
    if result.returncode == 0:
        print("    FFmpeg instalado. Pode ser necessário reabrir o terminal.")
        return True
    print(f"    Não foi possível instalar automaticamente (código {result.returncode}).")
    return False


def ollama_present() -> bool:
    return bool(shutil.which("ollama")) or bool(
        shutil.which(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"))
    )


def ollama_executable() -> str:
    found = shutil.which("ollama")
    if found:
        return found
    candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(candidate) if candidate.exists() else ""


MODELS = [
    ("gemma3:4b", "~3 GB", "rápido e leve, sobra muita GPU para o render"),
    ("gemma3:12b", "~8 GB", "melhor qualidade em português (recomendado para 16 GB)"),
    ("qwen2.5:7b-instruct", "~4,7 GB", "excelente em instruções e JSON"),
]


def gpu_vram_gb() -> float:
    """VRAM em GB, ou 0 quando não consegue medir."""
    nvidia_smi = shutil.which("nvidia-smi") or str(
        Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "nvidia-smi.exe"
    )
    if not Path(nvidia_smi).exists():
        return 0.0
    result = run([nvidia_smi, "--query-gpu=memory.total", "--format=csv,noheader,nounits"], timeout=40)
    try:
        return float((result.stdout or "0").strip().splitlines()[0].strip()) / 1024.0
    except (ValueError, IndexError):
        return 0.0


def has_nvidia() -> bool:
    return bool(
        shutil.which("nvidia-smi")
        or (Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "nvidia-smi.exe").exists()
    )


def recommended_model() -> str:
    """Escolhe o modelo local a partir da VRAM.

    O copiloto só precisa gerar JSON curto em português, então de 4B a 12B
    resolve. O critério é sobrar VRAM para o render e para o NVENC.
    """
    vram = gpu_vram_gb()
    if vram >= 12:
        return "gemma3:12b"
    if vram >= 6:
        return "gemma3:4b"
    # Sem medir: se há placa NVIDIA, assume moderna e vai de 12b.
    return "gemma3:12b" if has_nvidia() else "gemma3:4b"


def choose_model(auto: bool) -> str:
    """Deixa o usuário escolher o modelo quando a instalação é interativa."""
    vram = gpu_vram_gb()
    suggested = recommended_model()
    print(f"    VRAM detectada: {vram:.1f} GB" if vram else "    Não consegui medir a VRAM.")
    print(f"    Sugestão: {suggested}")
    if auto:
        return suggested
    print("    Modelos disponíveis:")
    for index, (name, size, note) in enumerate(MODELS, start=1):
        print(f"      {index}) {name:22s} {size:10s} {note}")
    try:
        answer = input(f"    Escolha (Enter = {suggested}): ").strip()
    except EOFError:
        return suggested
    if not answer:
        return suggested
    if answer.isdigit() and 1 <= int(answer) <= len(MODELS):
        return MODELS[int(answer) - 1][0]
    return answer


def install_ollama(auto: bool, install_model: bool) -> None:
    if ollama_present():
        print("    Ollama já está instalado.")
    else:
        print("    Ollama não encontrado. Ele roda a IA local na sua GPU.")
        if not (auto or ask("    Instalar o Ollama agora (winget)?", default=True)):
            print("    Pulando. Você pode usar IA na nuvem no assistente de instalação.")
            return
        winget = shutil.which("winget")
        if not winget:
            print("    winget não disponível. Instale em https://ollama.com")
            return
        print("    Instalando Ollama (escopo de usuário, sem precisar de admin)...")
        result = run([winget, "install", "-e", "--id", "Ollama.Ollama", "--scope", "user",
                      "--accept-source-agreements", "--accept-package-agreements"], timeout=1800)
        if result.returncode != 0:
            print(f"    Falha ao instalar o Ollama (código {result.returncode}).")
            print("    Se aparecer 'Acesso negado', rode o INSTALAR.bat como administrador.")
            return
        print("    Ollama instalado.")

    if not install_model:
        return
    model = choose_model(auto)
    if not (auto or ask(f"    Baixar o modelo {model} agora?", default=True)):
        print(f"    Depois rode: ollama pull {model}")
        return
    exe = ollama_executable()
    if not exe:
        print("    Ollama não encontrado no PATH após instalar. Reabra o terminal.")
        return
    print(f"    Baixando {model} (pode levar alguns minutos)...")
    result = run([exe, "pull", model], timeout=5400)
    if result.returncode == 0:
        print(f"    Modelo {model} baixado.")
    else:
        print(f"    Não foi possível baixar agora. Faça depois com: ollama pull {model}")


def install_captions(venv_python: Path, auto: bool) -> None:
    """Legendas automáticas 100% locais (Faster Whisper, CPU/int8).

    São duas partes: a biblioteca (motor) e os pesos do modelo. Só a biblioteca
    não basta — sem os pesos a transcrição falha com OFFLINE_ASR_UNAVAILABLE.
    """
    try:
        result = run([str(venv_python), "-c", "import faster_whisper"], timeout=60)
        library_ok = result.returncode == 0
    except Exception:  # noqa: BLE001
        library_ok = False

    if library_ok:
        print("    Motor Faster Whisper já está instalado.")
    else:
        print("    Legendas automáticas usam o Faster Whisper em CPU (roda offline).")
        if not (auto or ask("    Instalar o faster-whisper agora?", default=True)):
            print("    Pulando. As legendas ficam desativadas até instalar.")
            return
        result = run([str(venv_python), "-m", "pip", "install", "faster-whisper"], timeout=2400)
        if result.returncode != 0:
            print("    Não foi possível instalar agora. Faça depois:")
            print(f"      {venv_python} -m pip install faster-whisper")
            return
        print("    Motor faster-whisper instalado.")

    # Pesos do modelo -------------------------------------------------------
    existing = existing_whisper_models()
    if existing:
        print(f"    Modelo de legendas já baixado: {', '.join(existing)}")
        return

    size = WHISPER_SIZE
    print(f"    Baixando o modelo de legendas '{size}' (~500 MB, uma única vez)...")
    if not (auto or ask(f"    Baixar o modelo '{size}' agora?", default=True)):
        print("    Pulando. Sem o modelo, as legendas não funcionam.")
        print(f"      Depois rode: {venv_python} -c \"from faster_whisper.utils import download_model; download_model('{size}')\"")
        return
    script = (
        "from faster_whisper.utils import download_model;"
        f"p = download_model('{size}');"
        "print('MODELO PRONTO EM:', p)"
    )
    result = run([str(venv_python), "-c", script], timeout=5400)
    if result.returncode == 0:
        print(f"    Modelo '{size}' pronto — legendas automáticas ativadas.")
    else:
        print("    Não foi possível baixar o modelo agora. Faça depois:")
        print(f"      {venv_python} -c \"from faster_whisper.utils import download_model; download_model('{size}')\"")


def existing_whisper_models() -> list[str]:
    """Lista os tamanhos de modelo Faster Whisper já presentes no cache local."""
    roots: list[Path] = []
    for raw in (
        os.environ.get("HUGGINGFACE_HUB_CACHE", ""),
        (str(Path(os.environ["HF_HOME"]).expanduser() / "hub") if os.environ.get("HF_HOME") else ""),
        str(Path.home() / ".cache" / "huggingface" / "hub"),
    ):
        if raw:
            path = Path(raw).expanduser()
            if path not in roots:
                roots.append(path)
    found: list[str] = []
    for root in roots:
        if not root.is_dir():
            continue
        for repo in root.glob("models--Systran--faster-whisper-*"):
            size = repo.name.split("faster-whisper-", 1)[-1]
            if size in found:
                continue
            snapshots = repo / "snapshots"
            if not snapshots.is_dir():
                continue
            for snapshot in snapshots.glob("*"):
                if (snapshot / "model.bin").is_file() and (snapshot / "config.json").is_file():
                    found.append(size)
                    break
    return found


def voice_clone_notes() -> None:
    print("    Clonagem de voz usa o Chatterbox Multilingual V3 (instalação própria).")
    print("    Até instalar, a narração usa a voz pt-BR do Windows (Microsoft Maria).")
    print("    Guia oficial do Chatterbox: https://github.com/resemble-ai/chatterbox")
    print("    Depois de instalado, aponte o ambiente com a variável")
    print("    MAESTRO_CHATTERBOX_PYTHON para o python do ambiente do Chatterbox.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Instalador do Editor de Vídeo com IA da Pemara.")
    parser.add_argument("--yes", action="store_true", help="aceita os padrões sem perguntar")
    parser.add_argument("--no-ai", action="store_true", help="não instala Ollama nem modelo")
    parser.add_argument("--no-extras", action="store_true", help="não instala legendas nem voz")
    args = parser.parse_args()

    title("Pemara · Editor de Vídeo com IA — instalação")

    if sys.version_info < MIN_PYTHON:
        print(f"É necessário Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} ou superior.")
        print(f"Versão detectada: {sys.version.split()[0]}")
        return 1

    print(f"Python {sys.version.split()[0]} — OK")

    total = 7
    venv_python = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    step(1, total, "Criando o ambiente isolado (.venv)")
    if not venv_python.exists():
        result = run([sys.executable, "-m", "venv", str(VENV_DIR)])
        if result.returncode != 0:
            print(result.stderr or result.stdout)
            print("Falha ao criar a venv.")
            return 1
        print(f"    venv criada em {VENV_DIR}")
    else:
        print("    venv já existe — reaproveitando.")

    step(2, total, "Instalando dependências")
    result = run([str(venv_python), "-m", "pip", "install", "--upgrade", "pip"], timeout=600)
    result = run([str(venv_python), "-m", "pip", "install", "-r", str(BASE_DIR / "requirements.txt")], timeout=1800)
    if result.returncode != 0:
        print(result.stdout[-3000:] if result.stdout else "")
        print(result.stderr[-2000:] if result.stderr else "")
        print("Falha ao instalar as dependências.")
        return 1
    print("    dependências instaladas.")

    step(3, total, "Verificando o FFmpeg")
    install_ffmpeg(args.yes)

    step(4, total, "IA local na GPU (Ollama + modelo)")
    if args.no_ai:
        print("    Pulando por --no-ai.")
    else:
        install_ollama(args.yes, True)

    step(5, total, "Preparando pastas de dados")
    (DATA_DIR / "editor_suite" / "projects").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "editor_suite" / "jobs").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "editor_suite" / "voices").mkdir(parents=True, exist_ok=True)
    print(f"    dados prontos em {DATA_DIR}")

    if args.no_extras:
        print("\n[6/7] Legendas e clonagem de voz — pulando por --no-extras.")
    else:
        step(6, total, "Legendas automáticas (Faster Whisper)")
        install_captions(venv_python, args.yes)
        step(7, total, "Clonagem de voz (opcional)")
        voice_clone_notes()

    title("Instalação concluída")
    print("  Para abrir o editor:")
    print("    INICIAR.bat")
    print("  ou:")
    print(f"    {venv_python} backend\\server.py")
    print()
    print("  No primeiro acesso o navegador abre o assistente de instalação,")
    print("  onde você escolhe se a IA roda local (GPU) ou na nuvem.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
