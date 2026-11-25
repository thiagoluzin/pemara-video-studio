"""Servidor do Editor de Vídeo com IA da Pemara (CapCut Local).

Totalmente desvinculado do Maestro: sobe a API do editor, as ferramentas de
mídia (extrair/juntar áudio e vídeo, converter formatos) e o assistente de
instalação que pergunta se a IA roda local (GPU) ou na nuvem.

Uso:
    python backend/server.py                 # http://127.0.0.1:8033
    python backend/server.py --port 9000
    python backend/server.py --no-browser
"""

from __future__ import annotations

import argparse
import atexit
import os
import shutil
import sys
import threading
import traceback
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import (  # noqa: E402
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Request,
)
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

import diagnostics  # noqa: E402
from ai_bridge import PemaraEditorSuite  # noqa: E402
from config import (  # noqa: E402
    CONFIG_PATH,
    AiSettings,
    is_configured,
    load_config,
    save_config,
)
from editor_suite import _safe_id, create_editor_router  # noqa: E402
from media_tools import (  # noqa: E402
    AUDIO_CODECS,
    CONTAINERS,
    QUALITY,
    RESOLUTIONS,
    JobManager,
    ToolError,
    attach_audio,
    convert_media,
    extract_audio,
    export_timeline,
    join_videos,
    process_image,
    trim_media,
)
from providers import (  # noqa: E402
    CATALOG,
    ProviderError,
    build_provider,
    list_providers,
    recommended_cloud,
)
import provisioning  # noqa: E402
from setup_tools import COMPONENTS, install as install_component  # noqa: E402
from text_overlay import (  # noqa: E402
    ANIMATIONS,
    STYLE_PRESETS,
    burn_text,
    split_script,
)


def _resolve_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = BASE_DIR / "bin" / "ffmpeg.exe"
    if local.exists():
        return str(local)
    return "ffmpeg"


def _resolve_ffprobe() -> str:
    found = shutil.which("ffprobe")
    if found:
        return found
    local = BASE_DIR / "bin" / "ffprobe.exe"
    if local.exists():
        return str(local)
    ffmpeg_path = _resolve_ffmpeg()
    if ffmpeg_path not in ("ffmpeg", ""):
        sibling = Path(ffmpeg_path).with_name("ffprobe.exe")
        if sibling.exists():
            return str(sibling)
    return "ffprobe"


DATA_ROOT = Path(os.environ.get("PEMARA_EDITOR_DATA", BASE_DIR / "dados" / "editor_suite"))
FRONTEND_DIR = Path(
    os.environ.get("PEMARA_EDITOR_FRONTEND", BASE_DIR / "legacy" / "web_frontend")
)
OLLAMA_URL = os.environ.get("PEMARA_EDITOR_OLLAMA", "http://127.0.0.1:11434")
MAX_UPLOAD_MB = int(os.environ.get("PEMARA_EDITOR_UPLOAD_MB", "65536"))

DATA_ROOT.mkdir(parents=True, exist_ok=True)

suite = PemaraEditorSuite(
    str(DATA_ROOT),
    ffmpeg=_resolve_ffmpeg(),
    ffprobe=_resolve_ffprobe(),
    ollama_url=OLLAMA_URL,
    max_upload_bytes=MAX_UPLOAD_MB * 1024 * 1024,
)
jobs = JobManager(suite.job_service)


# 0.5: sem isto o FFmpeg fica orfao ao fechar, segurando a GPU e travando o
# arquivo de saida. Rodamos no shutdown do servidor e no encerramento normal.
def _kill_child_processes() -> None:
    for target in (suite, jobs):
        try:
            target.shutdown()
        except Exception:  # noqa: BLE001
            pass


atexit.register(_kill_child_processes)


app = FastAPI(
    title="Pemara · Editor de Vídeo com IA",
    description="Editor local com IA opcional (GPU local ou nuvem), ferramentas de mídia e exportação.",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    # Antes era ["*"]: qualquer site aberto no navegador do cliente conseguia
    # LER as respostas desta API local. Agora so origens locais.
    allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

LOG_PATH = BASE_DIR / "dados" / "editor.log"


def _log_exception(method: str, path: str, exc: BaseException) -> None:
    """Grava o traceback em dados/editor.log para diagnostico posterior."""
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    stamp = __import__("datetime").datetime.now().isoformat(timespec="seconds")
    block = f"[{stamp}] {method} {path}\n{tb}\n"
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(block)
    except Exception:
        pass
    print(block, file=sys.stderr)


@app.exception_handler(Exception)
async def _unhandled_exception(request, exc: Exception) -> JSONResponse:  # noqa: ANN001
    """Nenhum erro deve virar um 500 seco: sempre loga e devolve JSON."""
    _log_exception(request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": {"code": "INTERNAL", "message": f"Erro interno: {exc}", "details": None},
        },
    )


def _rmtree_resiliente(path: Path, tentativas: int = 4) -> None:
    """Remove uma pasta no Windows tolerando arquivos ainda abertos/read-only.

    No Windows o rmtree falha se algum arquivo estiver em uso (ex.: FFmpeg
    acabou de ler um asset). Tentamos algumas vezes com uma pequena espera e
    limpamos o atributo read-only antes de desistir.
    """
    import stat
    import time as _time

    def _on_error(func, target, _exc_info):  # noqa: ANN001
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except Exception:
            pass

    ultimo: Optional[BaseException] = None
    for tentativa in range(tentativas):
        try:
            shutil.rmtree(path, onerror=_on_error)
            return
        except BaseException as exc:  # noqa: BLE001
            # BaseException (nao apenas Exception): alguns ambientes substituem o
            # shutil.rmtree por um wrapper que aborta com SystemExit. Nao queremos
            # que a requisicao morra com um 500 seco por causa disso.
            ultimo = exc
            _time.sleep(0.4 * (tentativa + 1))
    if path.exists():
        raise ultimo or RuntimeError("Nao foi possivel remover a pasta do projeto.")


def _error_response(error: ToolError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        content={"ok": False, "error": {"code": error.code, "message": error.message, "details": error.details}},
    )


# --------------------------------------------------------------------------
# Guarda de origem
# --------------------------------------------------------------------------
# O servidor roda na maquina do cliente, sem login. Sem esta checagem, qualquer
# pagina aberta no navegador dele podia ler os projetos, baixar os renders e ate
# trocar o endereco da IA em /api/setup/save para desviar os prompts.

_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")


def _origin_host(value: str) -> str:
    """Extrai o host de um cabecalho Origin ou Referer."""
    if not value:
        return ""
    without_scheme = value.split("://", 1)[-1]
    return without_scheme.split("/", 1)[0].strip().lower()


def _is_internal_request(request: Request) -> bool:
    """So aceita pedidos vindos do proprio editor.

    Pedido sem Origin/Referer (curl, script local, navegacao direta) passa: nao
    ha como um site forjar a ausencia do cabecalho numa requisicao de pagina.
    """
    if os.environ.get("PEMARA_EDITOR_TRUST_ANY_ORIGIN") == "1":
        return True
    origin = request.headers.get("origin") or request.headers.get("referer") or ""
    if not origin:
        return True
    origin_host = _origin_host(origin)
    request_host = (request.headers.get("host") or "").strip().lower()
    if origin_host == request_host:
        return True
    return origin_host.split(":")[0] in _LOCAL_HOSTS


def _guard_origin(request: Request) -> None:
    """Dependencia reutilizavel para as rotas que mudam o estado da maquina."""
    if not _is_internal_request(request):
        raise HTTPException(
            status_code=403,
            detail="Este pedido não veio do próprio editor.",
        )


# --------------------------------------------------------------------------
# Setup / assistente de instalação
# --------------------------------------------------------------------------

setup_router = APIRouter(
    prefix="/api/setup", tags=["setup"], dependencies=[Depends(_guard_origin)]
)


class SetupPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field(default="local", pattern="^(local|cloud|none)$")
    provider: str = Field(default="ollama", min_length=2, max_length=40)
    baseUrl: str = Field(default="", max_length=400)
    apiKey: str = Field(default="", max_length=400)
    model: str = Field(default="", max_length=120)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    maxTokens: int = Field(default=1024, ge=64, le=8192)


@setup_router.get("/status")
def setup_status() -> Dict[str, Any]:
    config = load_config()
    return {
        "ok": True,
        "initialized": config.initialized,
        "configured": is_configured(config),
        "ai": config.public_dict()["ai"],
        "media": config.to_dict()["media"],
        "environment": {
            "ffmpeg": bool(shutil.which(suite.ffmpeg) or Path(suite.ffmpeg).is_file()),
            "ffprobe": bool(shutil.which(suite.ffprobe) or Path(suite.ffprobe).is_file()),
            "nvenc": (nvenc_status := suite.nvenc_status())['available'],
            "nvencStatus": nvenc_status,
            "ffmpegPath": suite.ffmpeg,
            "dataRoot": str(DATA_ROOT),
            "configPath": str(CONFIG_PATH),
        },
    }


@setup_router.get("/providers")
def setup_providers() -> Dict[str, Any]:
    return {"ok": True, "items": list_providers(), "freeRanking": recommended_cloud()}


@setup_router.get("/detect")
def setup_detect() -> Dict[str, Any]:
    """Procura IAs locais já rodando na máquina (Ollama, llama.cpp, LM Studio...)."""
    from providers import detect_local_servers

    try:
        found = detect_local_servers()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "items": [], "error": str(exc)}
    return {"ok": True, "items": found}


@setup_router.post("/test")
def setup_test(payload: SetupPayload) -> Dict[str, Any]:
    settings = AiSettings(
        mode=payload.mode,
        provider=payload.provider,
        base_url=payload.baseUrl or (CATALOG.get(payload.provider).base_url if CATALOG.get(payload.provider) else ""),
        api_key=payload.apiKey,
        model=payload.model,
        temperature=payload.temperature,
        max_tokens=payload.maxTokens,
    )
    try:
        provider = build_provider(settings)
        models = provider.list_models(timeout=25)
        return {"ok": True, "models": models, "message": "Conexão OK."}
    except ProviderError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message, "details": exc.details}}


@setup_router.post("/save")
def setup_save(payload: SetupPayload) -> Dict[str, Any]:
    config = load_config()
    if payload.mode == "none":
        # Modo "so edicao": nao guarda chave nenhuma e nao tenta falar com IA.
        config.ai = AiSettings(
            mode="none", provider="groq", base_url="", model="",
            temperature=0.2, max_tokens=1024,
        )
        config.initialized = True
        save_config(config)
        return {"ok": True, "configured": True, "ai": config.public_dict()["ai"]}
    info = CATALOG.get(payload.provider)
    base_url = payload.baseUrl or (info.base_url if info else "")
    config.ai = AiSettings(
        mode=payload.mode,
        provider=payload.provider,
        base_url=base_url,
        api_key=payload.apiKey,
        model=payload.model,
        temperature=payload.temperature,
        max_tokens=payload.maxTokens,
    )
    config.initialized = True
    save_config(config)
    return {"ok": True, "configured": is_configured(config), "ai": config.public_dict()["ai"]}


@setup_router.post("/reset")
def setup_reset() -> Dict[str, Any]:
    config = load_config()
    config.initialized = False
    save_config(config)
    return {"ok": True, "initialized": False}


app.include_router(setup_router)


# --------------------------------------------------------------------------
# Ferramentas de mídia
# --------------------------------------------------------------------------

tools_router = APIRouter(prefix="/api/tools", tags=["tools"])


class ExtractAudioPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    assetIds: List[str] = Field(default_factory=list)
    format: str = "mp3"
    bitrate: str = "192k"
    merge: bool = False


class JoinVideosPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    assetIds: List[str] = Field(default_factory=list)
    mode: str = "fast"
    resolution: str = "original"
    fps: float = 30.0
    encoder: str = "cpu"
    quality: str = "media"


class AttachAudioPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    videoAssetId: str
    audioAssetIds: List[str] = Field(default_factory=list)
    mode: str = "mix"
    volume: float = 1.0


class ConvertPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    assetId: str
    container: str = "mp4"
    resolution: str = "original"
    fps: float = 0.0
    encoder: str = "cpu"
    quality: str = "media"


class ImagePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    assetId: str
    action: str = "ajustar"
    brightness: float = 1.0
    contrast: float = 1.0
    scale: int = 4


class TrimPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    assetId: str
    start: float = 0.0
    duration: float = 0.0
    reencode: bool = False


class ExportTimelinePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    expectedRevision: int = Field(ge=1)
    profile: str = "quality"
    encoder: str = "cpu"
    container: str = "mp4"
    resolution: str = "original"
    fps: float = 0.0
    quality: str = "media"


class BurnTextPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projectId: str
    assetId: str
    cards: List[Dict[str, Any]] = Field(default_factory=list)
    style: str = "impacto"
    animation: str = "fade"
    fontFile: str = ""
    encoder: str = "cpu"
    quality: str = "media"
    addToTimeline: bool = False


class ScriptCardsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script: str = Field(default="", max_length=8000)
    secondsPerCard: float = Field(default=3.0, ge=0.5, le=30.0)
    useAi: bool = True


class InstallPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component: str
    model: str = "gemma3:4b"


def _spawn(job: Dict[str, Any], handler) -> Dict[str, Any]:
    def worker() -> None:
        try:
            if jobs.is_canceled(job["jobId"]):
                return
            jobs.update(job["jobId"], status="running")
            result = handler()
            jobs.update(job["jobId"], status="completed", result=result, stage="Concluído", percent=100)
        except ToolError as exc:
            jobs.update(
                job["jobId"],
                status="failed",
                error={"code": exc.code, "message": exc.message, "details": exc.details},
                stage="Falhou",
            )
        except Exception as exc:  # noqa: BLE001
            jobs.update(
                job["jobId"],
                status="failed",
                error={"code": "UNEXPECTED", "message": str(exc), "details": traceback.format_exc(limit=4)},
                stage="Falhou",
            )

        finally:
            suite._finalize_job(job["jobId"])

    threading.Thread(target=worker, daemon=True).start()
    return job


system_router = APIRouter(
    prefix="/api/system", tags=["system"], dependencies=[Depends(_guard_origin)]
)


@system_router.get("/status")
def system_status() -> Dict[str, Any]:
    """Mapa completo do que o editor precisa para rodar nativamente."""
    result = diagnostics.scan(OLLAMA_URL)
    return {"ok": True, "scan": result, "requirements": diagnostics.requirements(result)}


@system_router.post("/install", status_code=202)
def system_install(payload: InstallPayload) -> Dict[str, Any]:
    """Instala um componente faltante sob demanda."""
    meta = COMPONENTS.get(payload.component)
    if not meta:
        return {"ok": False, "error": {"code": "UNKNOWN", "message": "Componente desconhecido."}}
    job = jobs.create("install", "", f"Instalando {meta['label']}")

    def handler() -> Dict[str, Any]:
        def on_progress(stage: str, percent: int) -> None:
            jobs.update(job["jobId"], stage=stage, percent=percent)

        result = install_component(payload.component, payload.model, on_progress=on_progress)
        if not result.get("ok"):
            raise ToolError(
                "INSTALL_FAILED",
                result.get("error") or "A instalação falhou.",
                500,
                result.get("log"),
            )
        return {"component": payload.component, "label": meta["label"]}

    return {"ok": True, "job": _spawn(job, handler)}


app.include_router(system_router)


# --------------------------------------------------------------------------
# Provisionamento autônomo: mede a máquina, elege o modelo e instala tudo
# --------------------------------------------------------------------------

provision_router = APIRouter(
    prefix="/api/provision", tags=["provision"], dependencies=[Depends(_guard_origin)]
)


@provision_router.get("/plan")
def provision_plan() -> Dict[str, Any]:
    """Diagnóstico e plano, sem instalar nada. Alimenta a tela do assistente."""
    return provisioning.plan_preview()


class ProvisionApplyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseUrl: str = Field(default=provisioning.OLLAMA_URL, max_length=400)


@provision_router.post("/apply", status_code=202)
def provision_apply(payload: ProvisionApplyPayload) -> Dict[str, Any]:
    """Executa o plano inteiro em segundo plano: instala, prova e grava."""
    job = jobs.create("provision", "", "Preparando a máquina")

    def handler() -> Dict[str, Any]:
        def on_progress(stage: str, percent: int) -> None:
            jobs.update(job["jobId"], stage=stage, percent=percent)

        return provisioning.run_plan(on_progress=on_progress, base=payload.baseUrl)

    return {"ok": True, "job": _spawn(job, handler)}


app.include_router(provision_router)


@tools_router.get("/formats")
def tools_formats() -> Dict[str, Any]:
    return {
        "ok": True,
        "containers": sorted(CONTAINERS.keys()),
        "audioFormats": sorted(AUDIO_CODECS.keys()),
        "resolutions": sorted(RESOLUTIONS.keys()),
        "qualities": sorted(QUALITY.keys()),
        "encoders": ["cpu", "nvenc"],
        "bitrates": ["96k", "128k", "192k", "256k", "320k"],
    }


@tools_router.post("/extract-audio", status_code=202)
def tools_extract_audio(payload: ExtractAudioPayload) -> Dict[str, Any]:
    job = jobs.create("extract_audio", payload.projectId, "Extraindo áudio")
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: extract_audio(
                suite, jobs, job["jobId"], payload.projectId, payload.assetIds,
                payload.format, payload.bitrate, payload.merge,
            ),
        ),
    }


@tools_router.post("/join-videos", status_code=202)
def tools_join_videos(payload: JoinVideosPayload) -> Dict[str, Any]:
    job = jobs.create("join_videos", payload.projectId, "Juntando vídeos")
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: join_videos(
                suite, jobs, job["jobId"], payload.projectId, payload.assetIds,
                payload.mode, payload.resolution, payload.fps, payload.encoder, payload.quality,
            ),
        ),
    }


@tools_router.post("/attach-audio", status_code=202)
def tools_attach_audio(payload: AttachAudioPayload) -> Dict[str, Any]:
    job = jobs.create("attach_audio", payload.projectId, "Juntando áudio ao vídeo")
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: attach_audio(
                suite, jobs, job["jobId"], payload.projectId, payload.videoAssetId,
                payload.audioAssetIds, payload.mode, payload.volume,
            ),
        ),
    }


@tools_router.post("/convert", status_code=202)
def tools_convert(payload: ConvertPayload) -> Dict[str, Any]:
    job = jobs.create("convert", payload.projectId, f"Convertendo para {payload.container}")
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: convert_media(
                suite, jobs, job["jobId"], payload.projectId, payload.assetId,
                payload.container, payload.resolution, payload.fps, payload.encoder, payload.quality,
            ),
        ),
    }


@tools_router.post("/image", status_code=202)
def tools_image(payload: ImagePayload) -> Dict[str, Any]:
    labels = {"rembg": "Recortando fundo", "upscale": "Ampliando imagem", "ajustar": "Ajustando imagem"}
    job = jobs.create("image", payload.projectId, labels.get(payload.action, "Processando imagem"))
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: process_image(
                suite, jobs, job["jobId"], payload.projectId, payload.assetId,
                payload.action, payload.brightness, payload.contrast, payload.scale,
            ),
        ),
    }


@tools_router.post("/trim", status_code=202)
def tools_trim(payload: TrimPayload) -> Dict[str, Any]:
    job = jobs.create("trim", payload.projectId, "Cortando trecho")
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: trim_media(
                suite, jobs, job["jobId"], payload.projectId, payload.assetId,
                payload.start, payload.duration, payload.reencode,
            ),
        ),
    }


@tools_router.post("/export-timeline", status_code=202)
def tools_export_timeline(payload: ExportTimelinePayload) -> Dict[str, Any]:
    job = jobs.create("export_timeline", payload.projectId, f"Exportando timeline ({payload.container})")

    def handler() -> Dict[str, Any]:
        # A VRAM do modelo e a do render sao a mesma: liberar antes.
        provisioning.release_vram_for_render()
        return export_timeline(
            suite, jobs, job["jobId"], payload.projectId, payload.expectedRevision,
            payload.profile, payload.encoder, payload.container,
            payload.resolution, payload.fps, payload.quality,
        )

    return {"ok": True, "job": _spawn(job, handler)}


@tools_router.get("/text-styles")
def tools_text_styles() -> Dict[str, Any]:
    return {
        "ok": True,
        "styles": [{"id": key, "label": value["label"]} for key, value in STYLE_PRESETS.items()],
        "animations": [{"id": key, "label": label} for key, label in ANIMATIONS.items()],
    }


@tools_router.post("/script-cards")
def tools_script_cards(payload: ScriptCardsPayload) -> Dict[str, Any]:
    """Transforma um roteiro em cartões de texto (IA se houver, senão heurística)."""
    script = (payload.script or "").strip()
    if not script:
        return {"ok": False, "error": {"code": "EMPTY_SCRIPT", "message": "Escreva o roteiro."}}

    if payload.useAi and is_configured():
        try:
            provider = build_provider(load_config().ai)
            system = (
                "Voce e um editor de video. Divida o roteiro em cartoes de texto curtos "
                "que aparecem na tela, nao em legendas. Cada cartao: frase de impacto, "
                "no maximo 60 caracteres, sem aspas e sem emoji. "
                "Responda JSON: {\"cards\":[{\"text\":\"...\",\"duration\":3}]}."
            )
            # Timeout curto: se a IA demorar, cai na heurística sem travar a tela.
            result = provider.chat_json(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": f"Roteiro:\n{script}"},
                ],
                timeout=25,
            )
            raw_cards = result.get("cards") if isinstance(result, dict) else None
            if isinstance(raw_cards, list) and raw_cards:
                cards = []
                cursor = 0.0
                for item in raw_cards[:40]:
                    text = " ".join(str((item or {}).get("text") or "").split())
                    if not text:
                        continue
                    duration = float((item or {}).get("duration") or payload.secondsPerCard)
                    cards.append({"text": text[:120], "start": round(cursor, 2), "duration": round(duration, 2)})
                    cursor += duration
                if cards:
                    return {"ok": True, "cards": cards, "source": "ai"}
        except Exception:  # noqa: BLE001 - cai na heurística sem incomodar o usuário
            pass

    return {
        "ok": True,
        "cards": split_script(script, payload.secondsPerCard),
        "source": "heuristica",
    }


@tools_router.post("/burn-text", status_code=202)
def tools_burn_text(payload: BurnTextPayload) -> Dict[str, Any]:
    job = jobs.create("burn_text", payload.projectId, "Inserindo texto no vídeo")
    return {
        "ok": True,
        "job": _spawn(
            job,
            lambda: burn_text(
                suite, jobs, job["jobId"], payload.projectId, payload.assetId,
                payload.cards, payload.style, payload.animation,
                payload.fontFile, payload.encoder, payload.quality, payload.addToTimeline,
            ),
        ),
    }


@tools_router.get("/jobs")
def tools_jobs(projectId: str = "", limit: int = 50) -> Dict[str, Any]:
    return {"ok": True, "items": jobs.list(projectId, limit)}


@tools_router.get("/jobs/{job_id}")
def tools_job(job_id: str) -> Dict[str, Any]:
    job = jobs.get(_safe_id(job_id, "Tarefa"))
    if not job:
        return {"ok": False, "error": {"code": "NOT_FOUND", "message": "Tarefa não encontrada."}}
    return {"ok": True, "job": job}


@tools_router.post("/jobs/{job_id}/cancel")
def tools_cancel(job_id: str) -> Dict[str, Any]:
    return {"ok": True, "job": jobs.request_cancel(_safe_id(job_id, "Tarefa"))}


app.include_router(tools_router)


# --------------------------------------------------------------------------
# API do editor + rota de exclusão de projeto (lacuna do núcleo original)
# --------------------------------------------------------------------------

app.include_router(
    create_editor_router(
        suite,
        is_internal_request=_is_internal_request,
        forbidden_response=lambda: JSONResponse(
            status_code=403,
            content={"error": {"code": "FORBIDDEN",
                               "message": "Este pedido não veio do próprio editor."}},
        ),
    )
)

extra_router = APIRouter(prefix="/api/editor", tags=["editor"])


@extra_router.delete("/projects/{project_id}")
def delete_project(project_id: str) -> Any:
    """Remove o projeto e toda a midia dele. O nucleo original nao tinha essa rota.

    Importante: NAO seguramos o lock global durante o rmtree. Se um asset estiver
    aberto, a remocao pode demorar e travaria todas as outras operacoes do editor.
    Pegamos o lock so o suficiente para checar a existencia e depois removemos.
    """
    safe_id = _safe_id(project_id, "Projeto")
    project_dir = suite._project_dir(safe_id)

    if not suite.lock.acquire(timeout=10):
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "error": {
                    "code": "BUSY",
                    "message": "O editor esta ocupado (render ou legenda em andamento). Tente novamente em instantes.",
                    "details": None,
                },
            },
        )
    try:
        existe = project_dir.exists()
    finally:
        suite.lock.release()

    if not existe:
        return {"ok": False, "error": {"code": "NOT_FOUND", "message": "Projeto nao encontrado."}}

    try:
        _rmtree_resiliente(project_dir)
    except BaseException as exc:  # noqa: BLE001
        _log_exception("DELETE", f"/api/editor/projects/{safe_id}", exc)
        return JSONResponse(
            status_code=500,
            content={
                "ok": False,
                "error": {
                    "code": "DELETE_FAILED",
                    "message": f"Nao foi possivel remover o projeto: {exc}",
                    "details": None,
                },
            },
        )

    return {"ok": True, "projectId": safe_id}


app.include_router(extra_router)


@app.on_event("shutdown")
def on_shutdown() -> None:
    _kill_child_processes()


@app.get("/health", tags=["sistema"])
def health() -> Dict[str, Any]:
    config = load_config()
    return {
        "status": "ok",
        "dataRoot": str(DATA_ROOT),
        "ffmpeg": suite.ffmpeg,
        "configured": is_configured(config),
    }


# --------------------------------------------------------------------------
# Frontend
# --------------------------------------------------------------------------

if FRONTEND_DIR.exists():
    assets_dir = FRONTEND_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        target = "setup.html" if not is_configured() else "editor.html"
        return FileResponse(str(FRONTEND_DIR / target))

    @app.get("/setup", include_in_schema=False)
    def setup_page() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "setup.html"))

    @app.get("/editor", include_in_schema=False)
    def editor_page() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "editor.html"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Editor de vídeo com IA da Pemara.")
    parser.add_argument("--host", default=os.environ.get("PEMARA_EDITOR_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PEMARA_EDITOR_PORT", "8033")))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}/"
    print("=" * 62)
    print("  Pemara · Editor de Vídeo com IA")
    print("=" * 62)
    print(f"  Endereco : {url}")
    print(f"  API      : {url}docs")
    print(f"  Dados    : {DATA_ROOT}")
    print(f"  FFmpeg   : {suite.ffmpeg}")
    if not is_configured():
        print("  Estado   : primeiro acesso -> assistente de instalacao")
    else:
        config = load_config()
        print(f"  IA       : {config.ai.mode} / {config.ai.provider} / {config.ai.model or '(auto)'}")
    print("=" * 62)

    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
