"""Ferramentas de midia do editor: extrair audio, juntar videos, juntar audio,
converter formatos e cortar trechos. Tudo com FFmpeg e progresso em porcentagem.

Os resultados entram na biblioteca do projeto como novos assets, prontos para
serem arrastados para a timeline.
"""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from editor_suite import (  # noqa: E402
    _now_iso,
    _safe_leaf,
    _safe_id,
    EditorSuite,
    EditorSuiteError,
    RenderCreate,
)

TERMINAL_STATES = {"completed", "failed", "canceled", "interrupted"}

AUDIO_CODECS = {
    "mp3": ("libmp3lame", "mp3"),
    "wav": ("pcm_s16le", "wav"),
    "aac": ("aac", "m4a"),
    "flac": ("flac", "flac"),
    "m4a": ("aac", "m4a"),
    "ogg": ("libvorbis", "ogg"),
}

CONTAINERS = {
    "mp4": {"video": "libx264", "video_nvenc": "h264_nvenc", "audio": "aac", "mime": "video/mp4"},
    "mov": {"video": "libx264", "video_nvenc": "h264_nvenc", "audio": "aac", "mime": "video/quicktime"},
    "mkv": {"video": "libx264", "video_nvenc": "h264_nvenc", "audio": "aac", "mime": "video/x-matroska"},
    "webm": {"video": "libvpx-vp9", "video_nvenc": "libvpx-vp9", "audio": "libopus", "mime": "video/webm"},
    "gif": {"video": "gif", "video_nvenc": "gif", "audio": None, "mime": "image/gif"},
    "mp3": {"video": None, "video_nvenc": None, "audio": "libmp3lame", "mime": "audio/mpeg"},
    "wav": {"video": None, "video_nvenc": None, "audio": "pcm_s16le", "mime": "audio/wav"},
}

RESOLUTIONS = {
    "original": None,
    "3840x2160": (3840, 2160),
    "2560x1440": (2560, 1440),
    "1920x1080": (1920, 1080),
    "1280x720": (1280, 720),
    "854x480": (854, 480),
    "1080x1920": (1080, 1920),
    "720x1280": (720, 1280),
    "1080x1080": (1080, 1080),
}

QUALITY = {
    "alta": {"crf": "18", "cq": "18"},
    "media": {"crf": "23", "cq": "23"},
    "rapida": {"crf": "28", "cq": "28"},
}


class ToolError(Exception):
    def __init__(self, code: str, message: str, status: int = 422, details: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details


class JobManager:
    """Compatibilidade das ferramentas com o mesmo servico usado pelo editor."""

    def __init__(self, service=None):
        from editor_core.job_service import JobService
        self.service = service or JobService()

    def create(self, kind, project_id, message):
        return self.service.create(project_id, kind, message)

    def update(self, job_id, **changes):
        return self.service.update(job_id, **changes)

    def get(self, job_id):
        try:
            return self.service.get(job_id)
        except EditorSuiteError as exc:
            if exc.code == "NOT_FOUND":
                return {}
            raise

    def list(self, project_id="", limit=50):
        return self.service.list(project_id, limit)

    def request_cancel(self, job_id):
        return self.service.cancel(job_id) if self.get(job_id) else {}

    def attach_process(self, job_id, process):
        self.service.register_process(job_id, process)

    def detach_process(self, job_id):
        self.service.unregister_process(job_id)

    def is_canceled(self, job_id):
        return self.service.is_canceled(job_id)

    def shutdown(self, timeout=3.0):
        return self.service.shutdown(timeout)


def run_ffmpeg(jobs, job_id, args, duration=0.0, stage="Processando"):
    if not jobs.service.enter_media(job_id):
        raise ToolError("CANCELED", "Tarefa cancelada.", 409)
    try:
        return _run_ffmpeg(jobs, job_id, args, duration, stage)
    finally:
        jobs.service.media_slots.release()


def _run_ffmpeg(
    jobs: JobManager,
    job_id: str,
    args: List[str],
    duration: float = 0.0,
    stage: str = "Processando",
) -> None:
    """Roda o FFmpeg acompanhando o progresso real de saida."""
    command = [args[0], "-hide_banner", "-loglevel", "error", "-nostats", "-y", *args[1:]]
    command += ["-progress", "pipe:1", "-nostdin"]

    process = jobs.service.start_process(job_id, subprocess.Popen,
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    percent = 0
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if jobs.is_canceled(job_id):
                process.terminate()
                break
            line = line.strip()
            if not line or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key == "out_time_ms" and duration > 0:
                try:
                    elapsed = float(value) / 1_000_000.0
                    percent = max(percent, min(99, int(elapsed / duration * 100)))
                    jobs.update(job_id, percent=percent, stage=stage)
                except ValueError:
                    pass
            elif key == "progress" and value == "end":
                percent = 100

        process.wait(timeout=600)
    finally:
        jobs.detach_process(job_id)

    if jobs.is_canceled(job_id):
        jobs.update(job_id, status="canceled", stage="Cancelado", percent=percent)
        raise ToolError("CANCELED", "Tarefa cancelada.", 409)

    if process.returncode != 0:
        stderr = ""
        try:
            assert process.stderr is not None
            stderr = (process.stderr.read() or "")[:800]
        except Exception:  # noqa: BLE001
            stderr = ""
        raise ToolError("FFMPEG_FAILED", "O FFmpeg falhou ao processar a mídia.", 500, stderr)

    jobs.update(job_id, percent=100, stage="Concluído")


def register_asset(
    suite: EditorSuite,
    project_id: str,
    source_path: Path,
    name: str,
    kind: Optional[str] = None,
    source: str = "tool",
) -> Dict[str, Any]:
    """Copia um arquivo gerado para dentro do projeto e vira um asset."""
    safe_name = _safe_leaf(name, "midia.bin")
    resolved_kind = kind or suite._kind_for_suffix(Path(safe_name).suffix.lower())
    if not resolved_kind:
        raise ToolError("UNSUPPORTED_MEDIA", "Formato de saída não suportado.", 415)

    with suite.lock:
        project = suite._load_project(project_id)
        project_dir = suite._project_dir(project_id)
        safe_name = _unique_name(project, safe_name)
        asset_id = uuid.uuid4().hex
        target = (project_dir / "media" / f"{asset_id}_{safe_name}").resolve()
        if project_dir not in target.parents:
            raise ToolError("INVALID_MEDIA_PATH", "Destino de mídia inválido.", 400)
        try:
            shutil.copyfile(source_path, target)
            probe = suite._probe(target)
            asset = {
                "assetId": asset_id,
                "name": safe_name,
                "kind": resolved_kind,
                "relativePath": target.relative_to(project_dir).as_posix(),
                "mediaType": CONTAINERS.get(Path(safe_name).suffix.lower().lstrip("."), {})
                .get("mime")
                or "application/octet-stream",
                "size": target.stat().st_size,
                "duration": probe["duration"],
                "width": probe["width"],
                "height": probe["height"],
                "hasAudio": probe["hasAudio"],
                "createdAt": _now_iso(),
                "source": source,
            }
            project.setdefault("assets", []).append(asset)
            saved = suite._save_project(project)
            return next(
                item
                for item in suite._decorate_project(saved)["assets"]
                if item["assetId"] == asset_id
            )
        finally:
            try:
                source_path.unlink(missing_ok=True)
            except OSError:
                pass


def _unique_name(project: Dict[str, Any], name: str) -> str:
    """Evita dois assets com o mesmo nome na biblioteca."""
    existing = {str(item.get("name") or "").lower() for item in project.get("assets", [])}
    if name.lower() not in existing:
        return name
    stem = Path(name).stem
    suffix = Path(name).suffix
    counter = 2
    while f"{stem}_{counter}{suffix}".lower() in existing:
        counter += 1
    return f"{stem}_{counter}{suffix}"


def _asset_paths(suite: EditorSuite, project_id: str, asset_ids: List[str]) -> List[tuple[Path, Dict[str, Any]]]:
    if not asset_ids:
        raise ToolError("NO_INPUT", "Selecione pelo menos uma mídia.", 400)
    return [suite.asset_path(project_id, _safe_id(asset_id, "Arquivo")) for asset_id in asset_ids]


def _work_dir(suite: EditorSuite, project_id: str) -> Path:
    project_dir = suite._project_dir(project_id)
    work = project_dir / "work" / "tools"
    work.mkdir(parents=True, exist_ok=True)
    return work


def _pick_video_encoder(suite: EditorSuite, container: str, encoder: str) -> str:
    spec = CONTAINERS.get(container)
    if not spec:
        raise ToolError("UNSUPPORTED_CONTAINER", f"Formato '{container}' não suportado.", 415)
    if encoder == "nvenc":
        candidate = spec.get("video_nvenc")
        if candidate and candidate != "libvpx-vp9" and suite._ffmpeg_has_encoder(candidate):
            return candidate
        if candidate == "libvpx-vp9":
            return candidate
    return spec["video"]


def extract_audio(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    asset_ids: List[str],
    audio_format: str = "mp3",
    bitrate: str = "192k",
    merge: bool = False,
) -> Dict[str, Any]:
    fmt = (audio_format or "mp3").lower().strip()
    if fmt not in AUDIO_CODECS:
        raise ToolError("UNSUPPORTED_AUDIO", f"Formato de áudio '{fmt}' não suportado.", 415)
    codec, extension = AUDIO_CODECS[fmt]
    items = _asset_paths(suite, project_id, asset_ids)
    work = _work_dir(suite, project_id)

    produced: List[Path] = []
    total = len(items)
    for index, (path, asset) in enumerate(items, start=1):
        if not asset.get("hasAudio") and asset.get("kind") != "audio":
            continue
        out = work / f"{uuid.uuid4().hex}.{extension}"
        base = int((index - 1) / max(total, 1) * 90)
        jobs.update(job_id, stage=f"Extraindo áudio {index}/{total}", percent=base)
        run_ffmpeg(
            jobs,
            job_id,
            [suite.ffmpeg, "-i", str(path), "-vn", "-acodec", codec, "-b:a", bitrate, str(out)],
            duration=float(asset.get("duration") or 0),
            stage=f"Extraindo áudio {index}/{total}",
        )
        produced.append(out)

    if not produced:
        raise ToolError("NO_AUDIO", "Nenhuma das mídias selecionadas tem áudio.", 422)

    if merge and len(produced) > 1:
        list_file = work / f"{uuid.uuid4().hex}.txt"
        list_file.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in produced), encoding="utf-8"
        )
        joined = work / f"{uuid.uuid4().hex}.{extension}"
        jobs.update(job_id, stage="Juntando os áudios", percent=92)
        run_ffmpeg(
            jobs,
            job_id,
            [suite.ffmpeg, "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(joined)],
            stage="Juntando os áudios",
        )
        list_file.unlink(missing_ok=True)
        for item in produced:
            item.unlink(missing_ok=True)
        produced = [joined]

    created = []
    for index, path in enumerate(produced, start=1):
        original_name = Path(items[index - 1][1].get("name") or "midia").stem
        suffix = "_audio" if len(produced) == 1 else f"_audio_{index}"
        created.append(
            register_asset(
                suite, project_id, path, f"{original_name}{suffix}.{extension}", kind="audio"
            )
        )
    return {"assets": created}


def join_videos(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    asset_ids: List[str],
    mode: str = "fast",
    resolution: str = "original",
    fps: float = 30.0,
    encoder: str = "cpu",
    quality: str = "media",
) -> Dict[str, Any]:
    items = _asset_paths(suite, project_id, asset_ids)
    work = _work_dir(suite, project_id)
    out = work / f"{uuid.uuid4().hex}.mp4"
    total_duration = sum(float(asset.get("duration") or 0) for _, asset in items)

    if len(items) == 1:
        raise ToolError("NEED_MORE", "Selecione dois ou mais vídeos para juntar.", 400)

    if mode == "fast":
        list_file = work / f"{uuid.uuid4().hex}.txt"
        list_file.write_text("\n".join(f"file '{p.as_posix()}'" for p, _ in items), encoding="utf-8")
        jobs.update(job_id, stage="Juntando sem recodificar", percent=5)
        try:
            run_ffmpeg(
                jobs,
                job_id,
                [suite.ffmpeg, "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out)],
                duration=total_duration,
                stage="Juntando sem recodificar",
            )
        finally:
            list_file.unlink(missing_ok=True)
    else:
        target = RESOLUTIONS.get(resolution) or None
        with_audio = all(asset.get("hasAudio") for _, asset in items)
        filters: List[str] = []
        for index, (_, _asset) in enumerate(items):
            chain = f"[{index}:v]"
            if target:
                chain += (
                    f"scale={target[0]}:{target[1]}:force_original_aspect_ratio=decrease,"
                    f"pad={target[0]}:{target[1]}:(ow-iw)/2:(oh-ih)/2,"
                )
            chain += f"setsar=1,fps={fps or 30}[v{index}]"
            filters.append(chain)
        concat_inputs = "".join(f"[v{i}]" + (f"[{i}:a]" if with_audio else "") for i in range(len(items)))
        filters.append(
            f"{concat_inputs}concat=n={len(items)}:v=1:a={1 if with_audio else 0}"
            f"[outv]" + ("[outa]" if with_audio else "")
        )
        command = [suite.ffmpeg]
        for path, _ in items:
            command += ["-i", str(path)]
        command += ["-filter_complex", ";".join(filters), "-map", "[outv]"]
        if with_audio:
            command += ["-map", "[outa]", "-c:a", "aac", "-b:a", "192k"]
        else:
            command += ["-an"]
        video_codec = _pick_video_encoder(suite, "mp4", encoder)
        command += ["-c:v", video_codec]
        if video_codec.endswith("_nvenc"):
            command += ["-rc", "vbr", "-cq", QUALITY.get(quality, QUALITY["media"])["cq"]]
        else:
            command += ["-preset", "veryfast", "-crf", QUALITY.get(quality, QUALITY["media"])["crf"]]
        command += [str(out)]
        jobs.update(job_id, stage="Juntando e padronizando", percent=5)
        run_ffmpeg(jobs, job_id, command, duration=total_duration, stage="Juntando e padronizando")

    asset = register_asset(suite, project_id, out, f"juncao_{len(items)}_videos.mp4", kind="video")
    return {"assets": [asset]}


def attach_audio(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    video_asset_id: str,
    audio_asset_ids: List[str],
    mode: str = "mix",
    volume: float = 1.0,
) -> Dict[str, Any]:
    video_path, video_asset = suite.asset_path(project_id, _safe_id(video_asset_id, "Vídeo"))
    audio_items = _asset_paths(suite, project_id, audio_asset_ids)
    work = _work_dir(suite, project_id)
    out = work / f"{uuid.uuid4().hex}.mp4"

    command = [suite.ffmpeg, "-i", str(video_path)]
    for path, _ in audio_items:
        command += ["-i", str(path)]

    filters: List[str] = []
    audio_labels: List[str] = []
    if mode == "mix" and video_asset.get("hasAudio"):
        filters.append(f"[0:a]volume={volume}[a0]")
        audio_labels.append("[a0]")
    for index, _ in enumerate(audio_items, start=1):
        filters.append(f"[{index}:a]volume={volume}[a{index}]")
        audio_labels.append(f"[a{index}]")

    if not audio_labels:
        raise ToolError("NO_AUDIO", "Nenhum áudio disponível para juntar.", 422)

    if len(audio_labels) == 1:
        filters.append(f"{audio_labels[0]}anull=0[outa]")
        filters[-1] = f"{audio_labels[0]}apad[outa]"
    else:
        filters.append(
            f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:duration=longest:"
            f"dropout_transition=0:normalize=0[outa]"
        )

    command += [
        "-filter_complex",
        ";".join(filters),
        "-map",
        "0:v",
        "-map",
        "[outa]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(out),
    ]
    jobs.update(job_id, stage="Juntando áudio ao vídeo", percent=5)
    run_ffmpeg(
        jobs,
        job_id,
        command,
        duration=float(video_asset.get("duration") or 0),
        stage="Juntando áudio ao vídeo",
    )

    suffix = "mix" if mode == "mix" else "dub"
    asset = register_asset(
        suite, project_id, out, f"{Path(video_asset.get('name') or 'video').stem}_{suffix}.mp4", kind="video"
    )
    return {"assets": [asset]}


def _transcode(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    source: Path,
    target: Path,
    container: str,
    resolution: str = "original",
    fps: float = 0.0,
    encoder: str = "cpu",
    quality: str = "media",
    duration: float = 0.0,
    stage: str = "Convertendo",
) -> None:
    """Conversão genérica de um arquivo para outro formato."""
    spec = CONTAINERS.get(container)
    if not spec:
        raise ToolError("UNSUPPORTED_CONTAINER", f"Formato '{container}' não suportado.", 415)

    command = [suite.ffmpeg, "-i", str(source)]
    filters: List[str] = []
    size = RESOLUTIONS.get(resolution) or None
    if size and spec.get("video"):
        filters.append(
            f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease,"
            f"pad={size[0]}:{size[1]}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        )
    if fps and spec.get("video"):
        filters.append(f"fps={fps}")
    if filters:
        command += ["-vf", ",".join(filters)]

    if spec.get("video"):
        video_codec = _pick_video_encoder(suite, container, encoder)
        command += ["-c:v", video_codec]
        if video_codec.endswith("_nvenc"):
            command += ["-rc", "vbr", "-cq", QUALITY.get(quality, QUALITY["media"])["cq"]]
        elif video_codec == "libvpx-vp9":
            command += ["-b:v", "0", "-crf", "32", "-row-mt", "1"]
        else:
            command += ["-preset", "veryfast", "-crf", QUALITY.get(quality, QUALITY["media"])["crf"]]
    else:
        command += ["-vn"]

    if spec.get("audio"):
        command += ["-c:a", spec["audio"], "-b:a", "192k"]
    else:
        command += ["-an"]

    command += [str(target)]
    run_ffmpeg(jobs, job_id, command, duration=duration, stage=stage)


def convert_media(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    asset_id: str,
    container: str,
    resolution: str = "original",
    fps: float = 0.0,
    encoder: str = "cpu",
    quality: str = "media",
) -> Dict[str, Any]:
    fmt = (container or "mp4").lower().strip()
    spec = CONTAINERS.get(fmt)
    if not spec:
        raise ToolError("UNSUPPORTED_CONTAINER", f"Formato '{fmt}' não suportado.", 415)
    path, asset = suite.asset_path(project_id, _safe_id(asset_id, "Arquivo"))
    work = _work_dir(suite, project_id)
    out = work / f"{uuid.uuid4().hex}.{fmt}"
    duration = float(asset.get("duration") or 0)
    stem = Path(asset.get("name") or "midia").stem

    if fmt == "gif":
        palette = work / f"{uuid.uuid4().hex}.png"
        target = RESOLUTIONS.get(resolution) or (640, -1)
        scale = f"scale={target[0]}:{target[1]}:flags=lanczos" if target[0] else "scale=640:-1:flags=lanczos"
        jobs.update(job_id, stage="Gerando paleta", percent=5)
        run_ffmpeg(
            jobs,
            job_id,
            [suite.ffmpeg, "-i", str(path), "-vf", f"fps=12,{scale},palettegen", str(palette)],
            duration=duration,
            stage="Gerando paleta",
        )
        jobs.update(job_id, stage="Gerando GIF", percent=40)
        run_ffmpeg(
            jobs,
            job_id,
            [suite.ffmpeg, "-i", str(path), "-i", str(palette), "-lavfi", f"fps=12,{scale} [x]; [x][1:v] paletteuse", str(out)],
            duration=duration,
            stage="Gerando GIF",
        )
        palette.unlink(missing_ok=True)
        created = register_asset(suite, project_id, out, f"{stem}.gif", kind="video")
        return {"assets": [created]}

    jobs.update(job_id, stage=f"Convertendo para {fmt}", percent=5)
    _transcode(
        suite, jobs, job_id, path, out, fmt,
        resolution=resolution, fps=fps, encoder=encoder, quality=quality,
        duration=duration, stage=f"Convertendo para {fmt}",
    )

    kind = "audio" if spec.get("video") is None else "video"
    created = register_asset(suite, project_id, out, f"{stem}.{fmt}", kind=kind)
    return {"assets": [created]}


def process_image(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    asset_id: str,
    action: str = "ajustar",
    brightness: float = 1.0,
    contrast: float = 1.0,
    scale: int = 4,
) -> Dict[str, Any]:
    """Upscale 4x, ajuste de brilho/contraste ou recorte de fundo.

    O painel "Ajustar imagem" existia no HTML sem nenhum handler: escolher
    a acao nao fazia nada. Daqui em diante upscale e ajuste rodam com o
    FFmpeg (sem dependencia nova) e o recorte avisa claramente que o
    `rembg` nao esta instalado, em vez de falhar em silencio.
    """
    normalized = (action or "ajustar").strip().lower()
    if normalized not in {"rembg", "upscale", "ajustar"}:
        raise ToolError("UNSUPPORTED_IMAGE_ACTION", "Ação de imagem desconhecida.", 422)

    path, asset = suite.asset_path(project_id, _safe_id(asset_id, "Arquivo"))
    if asset.get("kind") != "image":
        raise ToolError("NOT_AN_IMAGE", "Escolha uma imagem na lista.", 422)

    if normalized == "rembg":
        # Falha alta e explicada: o botao existia e nao fazia nada.
        try:
            import rembg  # noqa: F401

            installed = True
        except ImportError:
            installed = False
        raise ToolError(
            "REMBG_NOT_AVAILABLE",
            "Recortar o fundo depende do modelo do rembg, que "
            + ("está instalado mas ainda não foi ligado a esta ferramenta."
               if installed
               else "não está instalado neste computador."),
            422,
        )

    factor = max(2, min(8, int(scale or 4)))
    filters: List[str] = []
    if normalized == "upscale":
        # Lanczos: ampliar 4x no bicubic deixa a imagem visivelmente borrada.
        filters.append(f"scale=iw*{factor}:ih*{factor}:flags=lanczos")
    else:
        # eq espera brightness em -1..1 (0 = neutro) e contraste em 0..2.
        filters.append(
            f"eq=brightness={max(-1.0, min(1.0, brightness - 1.0)):.3f}"
            f":contrast={max(0.0, min(2.0, contrast)):.3f}"
        )

    work = _work_dir(suite, project_id)
    out = work / f"{uuid.uuid4().hex}.png"
    stem = Path(asset.get("name") or "imagem").stem
    command = [suite.ffmpeg, "-y", "-i", str(path)]
    if filters:
        command += ["-vf", ",".join(filters)]
    command += [str(out)]
    run_ffmpeg(jobs, job_id, command, stage="Processando imagem")
    created = register_asset(suite, project_id, out, f"{stem}-{normalized}.png", kind="image")
    return {"assets": [created]}


def export_timeline(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    expected_revision: int,
    profile: str = "quality",
    encoder: str = "cpu",
    container: str = "mp4",
    resolution: str = "original",
    fps: float = 0.0,
    quality: str = "media",
    timeout: float = 3600.0,
) -> Dict[str, Any]:
    """Renderiza a timeline e entrega no formato escolhido.

    O núcleo sempre gera MP4; quando o destino é outro formato (MOV, MKV,
    WebM, GIF, só áudio) o resultado é convertido e entra na biblioteca.
    """
    fmt = (container or "mp4").lower().strip()
    if fmt not in CONTAINERS:
        raise ToolError("UNSUPPORTED_CONTAINER", f"Formato '{fmt}' não suportado.", 415)

    render_job = suite.start_render(
        project_id,
        RenderCreate(expectedRevision=expected_revision, profile=profile, encoder=encoder),
    )
    render_id = render_job["jobId"]

    started = time.time()
    status = ""
    job: Dict[str, Any] = {}
    while time.time() - started < timeout:
        if jobs.is_canceled(job_id):
            try:
                suite.cancel_job(render_id)
            except Exception:  # noqa: BLE001
                pass
            jobs.update(job_id, status="canceled", stage="Cancelado")
            raise ToolError("CANCELED", "Exportação cancelada.", 409)
        job = suite.get_job(render_id)
        status = job.get("status") or ""
        # 0.6: o nucleo escreve `progress` (e `message`). O espelhamento em
        # `percent`/`stage` existe agora, mas lemos os dois por seguranca --
        # era dai que vinha a barra presa em 0%.
        percent = int(job.get("percent") or job.get("progress") or 0)
        stage = job.get("stage") or job.get("message") or "Renderizando a timeline"
        jobs.update(
            job_id,
            percent=min(85, int(percent * 0.85)),
            stage=stage,
            message=stage,
        )
        if status in TERMINAL_STATES or status == "interrupted":
            break
        time.sleep(0.6)

    if status != "completed":
        raise ToolError(
            "RENDER_FAILED",
            job.get("message") or "Não foi possível renderizar a timeline.",
            500,
            job.get("error"),
        )

    # O job de render devolve exatamente o export que ele gerou. Usar isso evita
    # pegar o arquivo errado quando o projeto ja tem exports anteriores.
    export_meta = (job.get("result") or {}).get("export") if isinstance(job.get("result"), dict) else None
    if not export_meta:
        with suite.lock:
            project = suite._load_project(project_id)
            exports = project.get("exports") or []
        if not exports:
            raise ToolError("NO_EXPORT", "O render terminou sem gerar arquivo.", 500)
        # Os exports sao inseridos no inicio da lista (mais novo primeiro).
        export_meta = exports[0]

    path, meta = suite.export_path(project_id, export_meta["exportId"])

    if fmt == "mp4":
        jobs.update(job_id, percent=100, stage="Concluído")
        return {"export": meta, "assets": []}

    work = _work_dir(suite, project_id)
    out = work / f"{uuid.uuid4().hex}.{fmt}"
    jobs.update(job_id, stage=f"Convertendo para {fmt}", percent=88)
    _transcode(
        suite, jobs, job_id, path, out, fmt,
        resolution=resolution, fps=fps, encoder=encoder, quality=quality,
        duration=float(meta.get("duration") or 0),
        stage=f"Convertendo para {fmt}",
    )
    kind = "audio" if CONTAINERS[fmt].get("video") is None else "video"
    name = f"timeline_{export_meta.get('exportId', '')[:6]}.{fmt}"
    asset = register_asset(suite, project_id, out, name, kind=kind)
    return {"export": meta, "assets": [asset]}


def trim_media(
    suite: EditorSuite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    asset_id: str,
    start: float = 0.0,
    duration: float = 0.0,
    reencode: bool = False,
) -> Dict[str, Any]:
    path, asset = suite.asset_path(project_id, _safe_id(asset_id, "Arquivo"))
    if duration <= 0:
        raise ToolError("INVALID_DURATION", "Informe a duração do corte em segundos.", 400)
    work = _work_dir(suite, project_id)
    extension = Path(asset.get("name") or "midia.mp4").suffix.lower().lstrip(".") or "mp4"
    out = work / f"{uuid.uuid4().hex}.{extension}"
    stem = Path(asset.get("name") or "midia").stem

    command = [suite.ffmpeg, "-ss", str(max(0.0, start)), "-i", str(path), "-t", str(duration)]
    command += ["-c", "copy"] if not reencode else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac"]
    command += [str(out)]

    jobs.update(job_id, stage="Cortando trecho", percent=5)
    run_ffmpeg(jobs, job_id, command, duration=duration, stage="Cortando trecho")
    created = register_asset(suite, project_id, out, f"{stem}_corte.{extension}")
    return {"assets": [created]}
