"""Provisionamento autonomo de IA local.

Responde "qual modelo roda nesta maquina?" sem ninguem precisar saber o nome
da placa de video. O motor nao conhece marcas: trabalha apenas com grandezas
medidas (VRAM utilizavel, RAM, disco livre) e com uma escada de modelos
descrita por tamanho em GB.

Fluxo: medir -> calcular orcamento -> eleger -> instalar -> provar -> gravar.

A prova e obrigatoria: depois de instalar, o motor gera tokens de verdade e
mede a velocidade. Se ficar abaixo do minimo, desce um degrau na escada e
tenta de novo sozinho. Se nada servir, desliga a IA local e oferece nuvem --
o editor continua funcionando.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
OLLAMA_URL = "http://127.0.0.1:11434"

# Abaixo disso o copiloto vira castigo: resposta leva mais de 20 s.
MIN_TOKENS_PER_SECOND = 6.0
PROBE_TOKENS = 96
# Espaco que precisa sobrar no disco alem dos modelos.
MIN_DISK_RESERVE_GB = 2.0
# Modelo minusculo usado para descobrir se a GPU realmente assumiu o trabalho.
CANARY_TAGS = ("qwen2.5:0.5b-instruct", "tinyllama")


@dataclass(frozen=True)
class ModelSpec:
    tag: str
    label: str
    gb: float
    min_budget_gb: float
    min_ram_gb: float
    gpu_tokens: float
    cpu_tokens: float


# Escada em ordem decrescente: o motor pega o maior que couber.
# Qwen 2.5 em todos os degraus -- melhor portugues por GB da categoria.
MODEL_LADDER: tuple = (
    ModelSpec("qwen2.5:14b-instruct-q4_K_M", "Qwen 2.5 14B", 9.0, 8.5, 16, 16.0, 1.5),
    ModelSpec("qwen2.5:7b-instruct-q4_K_M", "Qwen 2.5 7B", 4.7, 4.4, 12, 26.0, 4.0),
    ModelSpec("qwen2.5:3b-instruct-q4_K_M", "Qwen 2.5 3B", 2.0, 1.8, 8, 45.0, 8.0),
    ModelSpec("qwen2.5:1.5b-instruct-q4_K_M", "Qwen 2.5 1.5B", 1.0, 0.9, 6, 70.0, 13.0),
)

# Legendas rodam em CPU e nao competem por VRAM: sempre vale instalar.
WHISPER_LADDER: tuple = (("small", 0.5, 8), ("base", 0.15, 6), ("tiny", 0.08, 4))

_VENDOR_PATTERNS = (
    ("nvidia", re.compile(r"nvidia|geforce|rtx|gtx|quadro|tesla", re.I)),
    ("amd", re.compile(r"amd|radeon|vega|rdna|\brx ?\d", re.I)),
    ("intel", re.compile(r"intel|arc|iris|uhd graphics|hd graphics", re.I)),
)


class ProvisionError(RuntimeError):
    def __init__(self, code: str, message: str, details: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


# --------------------------------------------------------------------------
# Medindo a maquina
# --------------------------------------------------------------------------


def _run(command: List[str], timeout: int = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(command, 1, "", str(exc))


def _ram_gb() -> float:
    if os.name == "nt":
        try:

            class MemStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemStatus()
            status.dwLength = ctypes.sizeof(MemStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return round(status.ullTotalPhys / (1024 ** 3), 1)
        except Exception:  # noqa: BLE001
            return 0.0
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024 ** 3), 1)
    except Exception:  # noqa: BLE001
        return 0.0


def _video_controllers() -> List[Dict[str, Any]]:
    """Nomes de GPU via WMI. So usado quando o nvidia-smi nao responde."""
    shell = shutil.which("powershell") or shutil.which("pwsh") or ""
    if not shell:
        return []
    result = _run(
        [
            shell, "-NoProfile", "-NonInteractive", "-Command",
            "Get-CimInstance Win32_VideoController | "
            "Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress",
        ],
        timeout=40,
    )
    raw = (result.stdout or "").strip()
    if not raw or raw[0] not in "[{":
        return []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    items = payload if isinstance(payload, list) else [payload]
    found: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        if not name:
            continue
        ram_bytes = 0
        try:
            ram_bytes = int(item.get("AdapterRAM") or 0)
        except (TypeError, ValueError):
            ram_bytes = 0
        found.append(
            {
                "name": name,
                "vendor": _vendor_of(name),
                "wmiRamGb": round(ram_bytes / (1024 ** 3), 1) if 0 < ram_bytes < 128 * 1024 ** 3 else 0.0,
                "driver": str(item.get("DriverVersion") or "").strip(),
            }
        )
    return found


def _vendor_of(name: str) -> str:
    for vendor, pattern in _VENDOR_PATTERNS:
        if pattern.search(name):
            return vendor
    return "unknown"


def _nvidia_vram() -> Dict[str, Any]:
    nvidia_smi = shutil.which("nvidia-smi") or str(
        Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "nvidia-smi.exe"
    )
    if not Path(nvidia_smi).exists():
        return {}
    result = _run(
        [nvidia_smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
        timeout=30,
    )
    if result.returncode != 0:
        return {}
    line = (result.stdout or "").strip().splitlines()
    if not line:
        return {}
    parts = [item.strip() for item in line[0].split(",")]
    try:
        total = round(float(parts[1]) / 1024.0, 1) if len(parts) > 1 else 0.0
    except ValueError:
        total = 0.0
    return {
        "name": parts[0] if parts else "",
        "vramGb": total,
        "driver": parts[2] if len(parts) > 2 else "",
        "vendor": "nvidia",
        "source": "nvidia-smi",
    }


def gpu_profile() -> Dict[str, Any]:
    """GPU, VRAM e quao confiavel e a informacao."""
    nvidia = _nvidia_vram()
    controllers = _video_controllers()
    discrete = [item for item in controllers if _vendor_of(item["name"]) != "unknown"]

    if nvidia.get("vramGb"):
        gpu = nvidia
        gpu["confidence"] = "high" if gpu["vramGb"] >= 3 else "low"
        gpu["backend"] = "cuda"
    else:
        candidate = None
        for item in discrete:
            if item["vendor"] in ("amd", "intel") and item.get("wmiRamGb", 0) >= 4:
                candidate = item
                break
        if not candidate and discrete:
            candidate = discrete[0]
        if not candidate:
            gpu = {
                "name": controllers[0]["name"] if controllers else "nao identificada",
                "vramGb": 0.0,
                "driver": "",
                "vendor": "unknown",
                "source": "nenhuma",
                "confidence": "low",
                "backend": "cpu",
            }
        else:
            gpu = {
                "name": candidate["name"],
                "vramGb": candidate.get("wmiRamGb", 0.0),
                "driver": candidate.get("driver", ""),
                "vendor": candidate["vendor"],
                "source": "wmi",
                # WMI erra VRAM com frequencia e AMD/Intel dependem de driver:
                # nunca confie, prove.
                "confidence": "medium" if candidate.get("wmiRamGb", 0) >= 4 else "low",
                "backend": "vulkan" if candidate.get("wmiRamGb", 0) >= 4 else "cpu",
            }
    gpu["controllers"] = [item["name"] for item in controllers]
    return gpu


def vram_budget(total_gb: float) -> float:
    """Quanto da VRAM pode ir para o modelo.

    O resto fica para Windows, preview do editor e NVENC na hora do render.
    Esquecer isso e o motivo classico de estourar memoria ao exportar.
    """
    if total_gb <= 0:
        return 0.0
    reserve = 1.0 if total_gb <= 6 else (2.0 if total_gb <= 10 else 3.0)
    return round(max(0.0, total_gb - reserve), 2)


OVERRIDES_PATH = BASE_DIR / "backend" / "hardware_overrides.json"
_OVERRIDES_CACHE: Optional[Dict[str, Any]] = None


def load_overrides(force: bool = False) -> Dict[str, Any]:
    """Regras de excecao por maquina.

    A regra geral acerta na maioria, mas sempre aparece uma placa com driver
    ruin, VRAM compartilhada ou sensor mentiroso. Em vez de mudar codigo,
    publica-se uma atualizacao deste JSON.
    """
    global _OVERRIDES_CACHE
    if _OVERRIDES_CACHE is not None and not force:
        return _OVERRIDES_CACHE
    try:
        payload = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
        _OVERRIDES_CACHE = payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError):
        _OVERRIDES_CACHE = {}
    return _OVERRIDES_CACHE


def apply_overrides(profile: Dict[str, Any]) -> List[str]:
    """Ajusta o perfil medido conforme as excecoes conhecidas."""
    rules = load_overrides().get("rules") or []
    if not rules:
        return []
    name = str((profile.get("gpu") or {}).get("name") or "")
    notes: List[str] = []
    vram_override: Optional[float] = None
    budget_cap: Optional[float] = None
    force_cpu = False
    disable = False

    for rule in rules:
        if not isinstance(rule, dict):
            continue
        pattern = str(rule.get("match") or "")
        if not pattern:
            continue
        try:
            if not re.search(pattern, name, re.I):
                continue
        except re.error:
            continue
        if rule.get("vramGb") is not None:
            try:
                vram_override = float(rule["vramGb"])
            except (TypeError, ValueError):
                pass
        if rule.get("maxBudgetGb") is not None:
            try:
                budget_cap = float(rule["maxBudgetGb"])
            except (TypeError, ValueError):
                pass
        if str(rule.get("forceBackend") or "").lower() == "cpu":
            force_cpu = True
        if rule.get("disableLocal"):
            disable = True
        if rule.get("note"):
            notes.append(str(rule["note"]))

    if not notes and vram_override is None and budget_cap is None and not force_cpu and not disable:
        return []

    gpu = profile.setdefault("gpu", {})
    if vram_override is not None:
        gpu["vramGb"] = vram_override
        gpu["source"] = "override"
        gpu["confidence"] = "high" if vram_override >= 4 else "low"
        profile["gpuConfidence"] = gpu["confidence"]
        profile["vramBudgetGb"] = vram_budget(vram_override)
    if force_cpu:
        gpu["backend"] = "cpu"
        gpu["confidence"] = "low"
        profile["gpuConfidence"] = "low"
        profile["vramBudgetGb"] = 0.0
    if budget_cap is not None:
        profile["vramBudgetGb"] = min(profile.get("vramBudgetGb", 0.0), budget_cap)
    if disable:
        profile["disableLocal"] = True
    return notes


def hardware_profile() -> Dict[str, Any]:
    gpu = gpu_profile()
    try:
        usage = shutil.disk_usage(BASE_DIR)
        disk_free = round(usage.free / (1024 ** 3), 1)
    except OSError:
        disk_free = 0.0

    existing: List[Dict[str, Any]] = []
    try:
        from providers import detect_local_servers

        existing = detect_local_servers(timeout=2)
    except Exception:  # noqa: BLE001
        existing = []

    ram = _ram_gb()
    profile = {
        "platform": f"{platform.system()} {platform.release()}",
        "cpuCores": os.cpu_count() or 1,
        "ramGb": ram,
        "diskFreeGb": disk_free,
        "gpu": gpu,
        "vramBudgetGb": vram_budget(gpu.get("vramGb", 0.0)),
        "gpuConfidence": gpu.get("confidence", "low"),
        "winget": bool(shutil.which("winget")),
        "existingServers": existing,
        "ollamaRunning": ollama_running(),
    }
    profile["overrideNotes"] = apply_overrides(profile)
    return profile


# --------------------------------------------------------------------------
# Eleicao do modelo
# --------------------------------------------------------------------------


def whisper_choice(ram_gb: float, disk_free_gb: float) -> Dict[str, Any]:
    for name, gb, min_ram in WHISPER_LADDER:
        if ram_gb >= min_ram and gb <= max(0.0, disk_free_gb - MIN_DISK_RESERVE_GB):
            return {"model": name, "gb": gb}
    return {"model": "tiny", "gb": 0.08}


def elect(profile: Dict[str, Any], on_gpu: bool) -> Optional[ModelSpec]:
    ram = profile.get("ramGb", 0.0)
    disk = max(0.0, profile.get("diskFreeGb", 0.0) - MIN_DISK_RESERVE_GB)
    if on_gpu:
        budget = profile.get("vramBudgetGb", 0.0)
        pool = [m for m in MODEL_LADDER if m.min_budget_gb <= budget]
    else:
        pool = [m for m in MODEL_LADDER if m.cpu_tokens >= MIN_TOKENS_PER_SECOND]
    pool = [m for m in pool if m.min_ram_gb <= ram and m.gb <= disk]
    return pool[0] if pool else None


def recommend(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Plano completo: o que instalar e por que."""
    reasons: List[str] = []
    warnings: List[str] = []
    notes = list(profile.get("overrideNotes") or [])
    gpu = profile.get("gpu", {})
    vram = gpu.get("vramGb", 0.0)
    budget = profile.get("vramBudgetGb", 0.0)
    ram = profile.get("ramGb", 0.0)

    existing = profile.get("existingServers") or []
    if existing:
        first = existing[0]
        return {
            "engine": "existing",
            "model": (first.get("models") or [None])[0],
            "modelLabel": (first.get("models") or ["modelo local"])[0],
            "downloadGb": 0.0,
            "expectedTokensPerSecond": None,
            "whisper": whisper_choice(ram, profile.get("diskFreeGb", 0.0)),
            "reasons": notes
            + [
                "Já existe uma IA local rodando nesta máquina ("
                + str(first.get("label") or "servidor local")
                + "). Não vou instalar nada em cima."
            ],
            "warnings": [],
            "installOllama": False,
            "existing": first,
        }

    if profile.get("disableLocal"):
        warnings.extend(notes)
        warnings.append(
            "Esta máquina está na lista de exceções: o modelo local é instável nela. "
            "O editor funciona completo, sem copiloto."
        )
        return {
            "engine": "none",
            "model": None,
            "modelLabel": "sem IA local",
            "downloadGb": 0.0,
            "expectedTokensPerSecond": None,
            "whisper": whisper_choice(ram, profile.get("diskFreeGb", 0.0)),
            "reasons": reasons,
            "warnings": warnings,
            "installOllama": False,
        }

    reasons.extend(notes)
    reasons.append(
        f"Placa detectada: {gpu.get('name') or 'não identificada'}"
        + (f" · {vram} GB de VRAM" if vram else " · VRAM não identificada")
    )
    if budget:
        reasons.append(
            f"Reservei {round(vram - budget, 1)} GB para o Windows, o preview do editor e o "
            f"NVENC na hora de exportar. Sobram {budget} GB para o modelo."
        )

    if profile.get("gpuConfidence") != "high":
        warnings.append(
            "Não consegui confirmar a GPU com certeza. Vou rodar um teste de 0,5 GB antes "
            "de baixar o modelo grande — se a GPU não assumir, não gasto sua internet."
        )

    on_gpu = profile.get("gpuConfidence") == "high" and budget > 0
    choice = elect(profile, on_gpu=on_gpu)

    if not choice:
        reasons.append(
            "Nenhum modelo local cabe com folga nesta máquina. O editor continua completo; "
            "só o copiloto fica desligado."
        )
        return {
            "engine": "none",
            "model": None,
            "modelLabel": "sem IA local",
            "downloadGb": 0.0,
            "expectedTokensPerSecond": None,
            "whisper": whisper_choice(ram, profile.get("diskFreeGb", 0.0)),
            "reasons": reasons,
            "warnings": warnings,
            "installOllama": False,
        }

    if on_gpu:
        reasons.append(f"Maior modelo que cabe no orçamento: {choice.label} ({choice.gb} GB).")
    else:
        reasons.append(
            f"Sem GPU confirmada, o limite vira velocidade em CPU: {choice.label} "
            f"({choice.gb} GB) ainda responde em tempo útil."
        )

    if ram < choice.min_ram_gb:
        warnings.append(f"RAM apertada: o ideal para este modelo seria {choice.min_ram_gb} GB.")
    if profile.get("diskFreeGb", 0.0) - choice.gb < 10:
        warnings.append("Pouco espaço livre em disco depois do download.")

    return {
        "engine": "ollama",
        "model": choice.tag,
        "modelLabel": choice.label,
        "downloadGb": choice.gb,
        "expectedTokensPerSecond": choice.gpu_tokens if on_gpu else choice.cpu_tokens,
        "whisper": whisper_choice(ram, profile.get("diskFreeGb", 0.0)),
        "reasons": reasons,
        "warnings": warnings,
        "installOllama": not profile.get("ollamaRunning", False),
        "needsCanary": profile.get("gpuConfidence") != "high",
        "profile": profile,
    }


# --------------------------------------------------------------------------
# Falando com o Ollama
# --------------------------------------------------------------------------


def _http_json(url: str, payload: Optional[Dict[str, Any]] = None, timeout: int = 60) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        raise ProvisionError("OFFLINE", "Não consegui falar com o Ollama.", str(exc)) from exc
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProvisionError("BAD_JSON", "O Ollama respondeu algo fora do formato.", raw[:300]) from exc


def ollama_running(base: str = OLLAMA_URL) -> bool:
    try:
        _http_json(f"{base.rstrip('/')}/api/tags", timeout=6)
        return True
    except ProvisionError:
        return False


def ollama_models(base: str = OLLAMA_URL) -> List[str]:
    try:
        payload = _http_json(f"{base.rstrip('/')}/api/tags", timeout=10)
    except ProvisionError:
        return []
    return sorted(str(item.get("name")) for item in (payload.get("models") or []) if item.get("name"))


def ollama_executable() -> str:
    found = shutil.which("ollama")
    if found:
        return found
    candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(candidate) if candidate.exists() else ""


SERVE_LOG = BASE_DIR / "dados" / "ollama-serve.log"
# O Ollama anuncia a memoria da GPU no proprio log: e a unica fonte que
# realmente decide se o modelo cabe. Ex.: total="15.9 GiB" available="15.0 GiB"
_GPU_MEMORY_RE = re.compile(r'total="([\d.]+)\s*(GiB|MiB)"', re.I)
_GPU_AVAILABLE_RE = re.compile(r'available="([\d.]+)\s*(GiB|MiB)"', re.I)


def _to_gb(value: float, unit: str) -> float:
    return value / 1024.0 if unit.lower() == "mib" else value


def read_ollama_gpu_memory() -> Dict[str, float]:
    """Extrai do log do servidor a VRAM que o Ollama enxerga."""
    try:
        text = SERVE_LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    total = _GPU_MEMORY_RE.search(text)
    if not total:
        return {}
    available = _GPU_AVAILABLE_RE.search(text)
    return {
        "totalGb": round(_to_gb(float(total.group(1)), total.group(2)), 1),
        "availableGb": round(_to_gb(float(available.group(1)), available.group(2)), 1) if available else 0.0,
    }


def ensure_ollama_serving(base: str = OLLAMA_URL, wait_seconds: int = 45) -> bool:
    """Liga o servidor se ele existir mas nao estiver respondendo.

    A saida vai para um arquivo em vez do vazio: e la que o Ollama conta quanta
    VRAM ele consegue usar, o que vale mais que qualquer palpite do WMI.
    """
    if ollama_running(base):
        return True
    exe = ollama_executable()
    if not exe:
        return False
    creation = 0x00000008 if os.name == "nt" else 0  # DETACHED_PROCESS
    try:
        SERVE_LOG.parent.mkdir(parents=True, exist_ok=True)
        handle = open(SERVE_LOG, "a", encoding="utf-8", errors="replace")
    except OSError:
        handle = None
    try:
        subprocess.Popen(
            [exe, "serve"],
            stdout=handle if handle else subprocess.DEVNULL,
            stderr=subprocess.STDOUT if handle else subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=creation,
            close_fds=True,
        )
    except OSError:
        return False
    finally:
        if handle is not None:
            handle.close()
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        time.sleep(2)
        if ollama_running(base):
            return True
    return False


def refresh_gpu_from_ollama(profile: Dict[str, Any]) -> bool:
    """Troca o palpite de VRAM pelo numero que o Ollama realmente enxerga."""
    memory = read_ollama_gpu_memory()
    total = memory.get("totalGb", 0.0)
    if total <= 0:
        return False
    gpu = profile.setdefault("gpu", {})
    gpu["vramGb"] = total
    gpu["source"] = "ollama"
    gpu["confidence"] = "high" if total >= 4 else "low"
    gpu["backend"] = "cuda" if "nvidia" in (gpu.get("name") or "").lower() else gpu.get("backend", "gpu")
    profile["vramBudgetGb"] = vram_budget(total)
    profile["gpuConfidence"] = gpu["confidence"]
    return True


def release_vram_for_render() -> None:
    """Libera o modelo local antes de renderizar.

    Modelo e render disputam a mesma VRAM. Sem isso, o cliente clica em
    exportar e o FFmpeg morre por falta de memoria -- a falha mais comum de
    quem roda IA local e editor na mesma placa.
    """
    try:
        from config import load_config

        config = load_config()
        if config.ai.mode != "local" or config.ai.provider != "ollama":
            return
        if not config.ai.model:
            return
        unload(config.ai.base_url or OLLAMA_URL, config.ai.model)
    except Exception:  # noqa: BLE001
        # Nunca deixar a liberacao de memoria derrubar um render.
        return


def unload(base: str, model: str) -> None:
    """Libera a VRAM para o render nao brigar com o modelo."""
    try:
        _http_json(
            f"{base.rstrip('/')}/api/generate",
            {"model": model, "keep_alive": 0, "prompt": ""},
            timeout=30,
        )
    except ProvisionError:
        pass


def probe(base: str, model: str, tokens: int = PROBE_TOKENS) -> Dict[str, Any]:
    """Gera tokens de verdade e mede. Estimativa nao vale nada; medida vale."""
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": "2m",
        "messages": [{"role": "user", "content": "Escreva exatamente tres palavras em portugues."}],
        "options": {"num_predict": tokens, "temperature": 0},
    }
    started = time.time()
    result = _http_json(f"{base.rstrip('/')}/api/chat", payload, timeout=600)
    elapsed = max(0.001, time.time() - started)
    eval_count = float(result.get("eval_count") or 0)
    eval_duration = float(result.get("eval_duration") or 0) / 1e9
    tokens_per_second = round(eval_count / eval_duration, 1) if eval_duration > 0 else 0.0

    vram_gb = 0.0
    try:
        running = _http_json(f"{base.rstrip('/')}/api/ps", timeout=15)
        wanted = model.split(":")[0]
        for item in running.get("models") or []:
            name = str(item.get("name") or "")
            if name.split(":")[0] == wanted or model.split(":")[0] in name:
                vram_gb = float(item.get("size_vram") or 0) / (1024 ** 3)
                break
    except ProvisionError:
        pass

    text = ((result.get("message") or {}).get("content") or "").strip()
    return {
        "ok": bool(eval_count) or bool(text),
        "tokensPerSecond": tokens_per_second,
        "evalCount": eval_count,
        "vramGb": round(vram_gb, 2),
        "onGpu": vram_gb > 0.2,
        "elapsedSeconds": round(elapsed, 1),
        "sample": text[:120],
    }


# --------------------------------------------------------------------------
# Executando
# --------------------------------------------------------------------------


def _stream(
    command: List[str],
    on_progress: Optional[Callable[[str, int], None]] = None,
    stage: str = "",
    timeout: int = 5400,
) -> Dict[str, Any]:
    """Roda um comando repassando a saida para a interface."""
    log: List[str] = []
    if on_progress:
        on_progress(stage or "Executando", 5)
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        return {"ok": False, "error": str(exc), "log": log}
    assert process.stdout is not None
    for line in process.stdout:
        line = line.rstrip()
        if not line:
            continue
        log.append(line)
        if on_progress and len(log) % 5 == 0:
            on_progress(stage or line[:60], min(90, 5 + len(log) // 2))
        if len(log) > 4000:
            log = log[-2000:]
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        return {"ok": False, "error": "O comando demorou demais e foi interrompido.", "log": log[-40:]}
    return {"ok": process.returncode == 0, "returncode": process.returncode, "log": log[-40:]}


def _install_ollama(on_progress: Optional[Callable[[str, int], None]] = None) -> bool:
    """Instala o Ollama. Primeiro tenta sem precisar de administrador."""
    if ollama_executable():
        return True
    winget = shutil.which("winget")
    attempts: List[List[str]] = []
    if winget:
        attempts.append(
            [winget, "install", "-e", "--id", "Ollama.Ollama", "--scope", "user",
             "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity"]
        )
        attempts.append(
            [winget, "install", "-e", "--id", "Ollama.Ollama",
             "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity"]
        )
    for command in attempts:
        result = _stream(command, on_progress, stage="Instalando o motor de IA local")
        if result.get("ok") and ollama_executable():
            return True
    return bool(ollama_executable())


def _pull(tag: str, on_progress: Optional[Callable[[str, int], None]] = None) -> bool:
    exe = ollama_executable()
    if not exe:
        if not _install_ollama(on_progress):
            return False
        exe = ollama_executable()
    if not exe:
        return False
    result = _stream([exe, "pull", tag], on_progress, stage=f"Baixando {tag}")
    if not result.get("ok"):
        return False
    return any(tag.split(":")[0] in name for name in ollama_models())


def _install_whisper(size: str, on_progress: Optional[Callable[[str, int], None]] = None) -> bool:
    from setup_tools import installed_whisper_models, venv_python

    if size in installed_whisper_models():
        return True
    try:
        result = _stream(
            [venv_python(), "-m", "pip", "install", "--upgrade", "faster-whisper"],
            on_progress,
            stage="Instalando o motor de legendas",
            timeout=1800,
        )
    except Exception:  # noqa: BLE001
        result = {"ok": False}
    if not result.get("ok"):
        return False
    script = f"from faster_whisper.utils import download_model; download_model('{size}')"
    result = _stream(
        [venv_python(), "-c", script],
        on_progress,
        stage=f"Baixando o modelo de legendas ({size})",
        timeout=3600,
    )
    return bool(result.get("ok")) or size in installed_whisper_models()


def _apply_config(result: Dict[str, Any]) -> None:
    from config import AiSettings, load_config, save_config

    config = load_config()
    config.initialized = True
    if result.get("engine") == "ollama" and result.get("model"):
        config.ai = AiSettings(
            mode="local",
            provider="ollama",
            base_url=OLLAMA_URL,
            model=result["model"],
            temperature=0.2,
            max_tokens=1024,
        )
    elif result.get("engine") == "existing":
        server = result.get("existing") or {}
        config.ai = AiSettings(
            mode="local",
            provider=server.get("provider") or "ollama",
            base_url=server.get("baseUrl") or OLLAMA_URL,
            model=result.get("model") or "",
            temperature=0.2,
            max_tokens=1024,
        )
    else:
        # Sem IA local viavel: modo desligado, mas com caminho claro para nuvem.
        config.ai = AiSettings(
            mode="none",
            provider="gemini",
            base_url="",
            model="gemini-2.5-flash",
            temperature=0.2,
            max_tokens=1024,
        )
    save_config(config)


def run_plan(
    on_progress: Optional[Callable[[str, int], None]] = None,
    base: str = OLLAMA_URL,
    max_downgrades: int = 2,
) -> Dict[str, Any]:
    """Mede, elege, instala, prova e grava. Tudo sozinho."""
    progress = on_progress or (lambda stage, percent: None)
    profile = hardware_profile()
    plan = recommend(profile)
    outcome: Dict[str, Any] = {
        "profile": profile,
        "plan": plan,
        "engine": plan["engine"],
        "model": plan.get("model"),
        "attempts": [],
        "revisedFrom": None,
    }

    if plan["engine"] == "existing":
        progress("Aproveitando a IA local que já existe", 100)
        _install_whisper(plan["whisper"]["model"], progress)
        outcome["whisper"] = plan["whisper"]
        _apply_config(outcome)
        outcome["configApplied"] = True
        return outcome

    # Legendas sempre: rodam em CPU, nao competem por VRAM e sao o que o
    # cliente mais usa.
    progress("Preparando as legendas automáticas", 5)
    whisper_ok = _install_whisper(plan["whisper"]["model"], progress)
    outcome["whisper"] = plan["whisper"]
    outcome["whisperOk"] = whisper_ok

    if plan["engine"] == "none":
        progress("Sem IA local viável nesta máquina", 100)
        _apply_config(outcome)
        outcome["configApplied"] = True
        return outcome

    progress("Instalando o motor de IA local", 20)
    if not _install_ollama(progress):
        outcome["error"] = ProvisionError(
            "OLLAMA_MISSING",
            "Não consegui instalar o motor de IA local. Instale o Ollama manualmente ou use a nuvem.",
        ).message
        outcome["engine"] = "none"
        _apply_config(outcome)
        outcome["configApplied"] = True
        return outcome

    if not ensure_ollama_serving(base):
        outcome["error"] = "O motor de IA local não respondeu."
        outcome["engine"] = "none"
        _apply_config(outcome)
        outcome["configApplied"] = True
        return outcome

    # O palpite de VRAM (WMI) costuma errar para menos. O log do Ollama diz
    # exatamente quanta memoria ele consegue usar -- refaz a eleicao com isso.
    if profile.get("gpuConfidence") != "high" and refresh_gpu_from_ollama(profile):
        revised = elect(profile, on_gpu=profile["gpuConfidence"] == "high")
        if revised and revised.tag != plan.get("model"):
            outcome["revisedFrom"] = plan.get("model")
            plan["model"] = revised.tag
            plan["modelLabel"] = revised.label
            plan["downloadGb"] = revised.gb
            plan["expectedTokensPerSecond"] = (
                revised.gpu_tokens if profile["gpuConfidence"] == "high" else revised.cpu_tokens
            )
            plan["reasons"].append(
                f"O motor de IA confirmou {profile['gpu']['vramGb']} GB de VRAM, "
                f"então o modelo passou a ser {revised.label}."
            )
        plan["needsCanary"] = profile.get("gpuConfidence") != "high"

    on_gpu = profile.get("gpuConfidence") == "high"

    # Canário: 0,5 GB para descobrir se a GPU assume antes de baixar vários GB.
    if plan.get("needsCanary") and not on_gpu:
        progress("Testando se a placa de vídeo assume o trabalho", 30)
        canary = None
        for tag in CANARY_TAGS:
            if _pull(tag, progress):
                canary = tag
                break
        if canary:
            measure = probe(base, canary, tokens=48)
            on_gpu = bool(measure.get("onGpu")) and measure.get("tokensPerSecond", 0) >= MIN_TOKENS_PER_SECOND
            outcome["canary"] = {"model": canary, **measure}
            profile["gpuConfidence"] = "high" if on_gpu else "low"
            choice = elect(profile, on_gpu=on_gpu)
            if choice and choice.tag != plan.get("model"):
                outcome["revisedFrom"] = plan.get("model")
                plan["model"] = choice.tag
                plan["modelLabel"] = choice.label
                plan["downloadGb"] = choice.gb
                plan["expectedTokensPerSecond"] = choice.gpu_tokens if on_gpu else choice.cpu_tokens
                plan["reasons"].append(
                    "O teste rápido mudou o plano: a GPU "
                    + ("assumiu" if on_gpu else "não assumiu")
                    + f", então o modelo passou a ser {choice.label}."
                )
            unload(base, canary)

    # Escada: tenta o eleito; se a prova falhar, desce um degrau.
    ladder = list(MODEL_LADDER)
    index = next(
        (i for i, spec in enumerate(ladder) if spec.tag == plan.get("model")),
        0,
    )
    attempts = 0
    position = index
    while position < len(ladder) and attempts <= max_downgrades:
        spec = ladder[position]
        attempts += 1
        progress(f"Baixando {spec.label} ({spec.gb} GB)", 40)
        if not _pull(spec.tag, progress):
            position += 1
            continue
        progress(f"Provando {spec.label} na prática", 80)
        try:
            measure = probe(base, spec.tag)
        except ProvisionError as exc:
            measure = {"ok": False, "tokensPerSecond": 0.0, "error": exc.message}
        outcome["attempts"].append({"model": spec.tag, **measure})
        if measure.get("ok") and measure.get("tokensPerSecond", 0) >= MIN_TOKENS_PER_SECOND:
            outcome["engine"] = "ollama"
            outcome["model"] = spec.tag
            outcome["modelLabel"] = spec.label
            outcome["measure"] = measure
            unload(base, spec.tag)
            progress("Tudo pronto", 100)
            _apply_config(outcome)
            outcome["configApplied"] = True
            return outcome
        unload(base, spec.tag)
        if outcome.get("revisedFrom") is None:
            outcome["revisedFrom"] = spec.tag
        position += 1

    outcome["engine"] = "none"
    outcome["model"] = None
    outcome["error"] = (
        "Nenhum modelo local atingiu a velocidade mínima nesta máquina. "
        "O editor segue completo; o copiloto pode usar a nuvem com sua chave."
    )
    _apply_config(outcome)
    outcome["configApplied"] = True
    return outcome


def plan_preview() -> Dict[str, Any]:
    """Só o diagnóstico e o plano, sem instalar nada."""
    profile = hardware_profile()
    plan = recommend(profile)
    steps: List[Dict[str, Any]] = []

    def add(step_id: str, label: str, status: str, detail: str = "") -> None:
        steps.append({"id": step_id, "label": label, "status": status, "detail": detail})

    add("ffmpeg", "FFmpeg", "ok" if shutil.which("ffmpeg") else "pending", "exportar e converter")
    add(
        "whisper",
        f"Legendas automáticas (Whisper {plan['whisper']['model']})",
        "pending",
        f"{plan['whisper']['gb']} GB, roda em CPU",
    )
    if plan["engine"] == "existing":
        add("reuse", "Usar a IA local que já existe", "ok", str(plan["existing"].get("label") or ""))
    elif plan["engine"] == "ollama":
        add("ollama", "Motor de IA local", "ok" if ollama_executable() else "pending", "Ollama")
        if plan.get("needsCanary"):
            add("canary", "Teste rápido da placa de vídeo", "pending", "0,5 GB, evita download inútil")
        add("llm", f"Modelo {plan['modelLabel']}", "pending", f"{plan['downloadGb']} GB")
        add("verify", "Prova de velocidade", "pending", "mede tokens por segundo")
    else:
        add("none", "Sem IA local viável", "warning", "o editor funciona igual; copiloto em nuvem")

    return {"ok": True, "profile": profile, "plan": plan, "steps": steps}
