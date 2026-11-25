"""Biblioteca: upload, sondagem com ffprobe, caminho do asset."""

from __future__ import annotations

import errno
import os
import time
from collections.abc import Callable
from threading import Event

from .common import *  # noqa: F401,F403
from .render_graph import normalize_effects  # itens 15/78: pilha do mestre
from .time_model import MAX_FPS

__all__ = ["AssetsMixin", "PROXY_PRESETS", "normalize_proxy_preset"]


# Item 248 (Proxy Presets): altura de saída + CRF por preset. H.264 em todos
# (o proxy é arquivo de trabalho, não de entrega; o export usa o original).
PROXY_PRESETS: Dict[str, Dict[str, int]] = {
    "540p": {"height": 540, "crf": 26},
    "720p": {"height": 720, "crf": 23},
    "1080p": {"height": 1080, "crf": 21},
}

# Item 251 (Automatic Proxy): gera sozinho no import quando o asset passa do
# limiar. "off" desliga; os demais comparam a altura do video.
AUTO_PROXY_MODES = ("off", "720p+", "1080p+")
AUTO_PROXY_THRESHOLD = {"720p+": 720, "1080p+": 1080}


def normalize_proxy_preset(value: Any) -> str:
    """Preset desconhecido cai no 720p (nunca quebra o import)."""
    text = str(value or "720p").strip().lower()
    return text if text in PROXY_PRESETS else "720p"


def normalize_auto_proxy(value: Any) -> str:
    text = str(value or "off").strip()
    return text if text in AUTO_PROXY_MODES else "off"


def _probe_rate(value: Any) -> float:
    """`r_frame_rate`/`avg_frame_rate` vem como fracao ("60/1", "30000/1001")."""
    text = str(value or "").strip()
    if not text:
        return 0.0
    if "/" in text:
        numerador, _, denominador = text.partition("/")
        try:
            base = float(denominador)
        except (TypeError, ValueError):
            return 0.0
        if base == 0.0:
            return 0.0
        try:
            return float(numerador) / base
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def _probe_fps(video: Dict[str, Any]) -> float:
    """Fps real do stream.

    `r_frame_rate` e o rotulo do container; `avg_frame_rate` e a media real.
    A media vale mais: e ela que descreve um arquivo de taxa variavel, e um
    `r_frame_rate` de "1000/1" num arquivo de 60 fps existe e engana.
    """
    media = _probe_rate(video.get("avg_frame_rate"))
    rotulo = _probe_rate(video.get("r_frame_rate"))
    rate = media if media > 0.0 else rotulo
    if rate <= 0.0:
        return 0.0
    return round(min(rate, MAX_FPS), 6)


def _probe_frames(video: Dict[str, Any], fps: float, duration: float) -> int:
    """Quantos frames o arquivo tem.

    `nb_frames` nem sempre vem no container. Sem ele a contagem sai da
    duracao pelo fps -- o mesmo calculo que o usuario faz de cabeca, e o que
    permite conferir "cortei no frame 120 e sobraram 370".
    """
    try:
        declared = int(video.get("nb_frames") or 0)
    except (TypeError, ValueError):
        declared = 0
    if declared > 0:
        return declared
    if fps <= 0.0 or duration <= 0.0:
        return 0
    return max(0, int(round(duration * fps)))


class AssetsMixin:
    def refresh_audio_streams(self, project_id: str, asset_id: str) -> Dict[str, Any]:
        """Atualiza metadados de mídia antiga sem copiar ou recodificar o arquivo."""
        with self.lock:
            project = self._load_project(project_id)
            path = self._asset_local_path(project, asset_id)
        before = path.stat()
        probe = self._probe(path)  # I/O fora do lock, chamado em worker pela UI.
        with self.lock:
            project = self._load_project(project_id)
            current = self._asset_local_path(project, asset_id)
            after = current.stat()
            if current != path or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise EditorSuiteError("MEDIA_CHANGED", "A mídia mudou durante a leitura. Tente novamente.", 409)
            asset = self._asset(project, asset_id)
            asset["audioStreams"] = probe["audioStreams"]
            asset['colorInfo']=probe.get('colorInfo') or {}
            asset["hasAudio"] = probe["hasAudio"]
            self._save_project(project)
            return _clone(asset)

    def _probe(self, path: Path, *, cancel_event=None) -> Dict[str, Any]:
        cmd = [
            self.ffprobe,
            "-v",
            "error",
            "-show_entries",
            (
                "format=duration:"
                "stream=index,codec_type,codec_name,width,height,duration,"
                "r_frame_rate,avg_frame_rate,nb_frames,channels,color_primaries,color_transfer,color_space,color_range,pix_fmt:stream_tags=language,title,handler_name"
            ),
            "-of",
            "json",
            str(path),
        ]
        try:
            from engines.media.process import run_media_process
            proc=run_media_process(cmd,timeout=30,cancel_event=cancel_event,text=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError(
                "FFPROBE_UNAVAILABLE", "FFprobe nao esta disponivel.", 503
            ) from exc
        if proc.returncode != 0:
            raise EditorSuiteError(
                "INVALID_MEDIA",
                "O arquivo nao e uma midia valida ou esta corrompido.",
                422,
                proc.stderr[-1000:],
            )
        try:
            data = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise EditorSuiteError(
                "INVALID_MEDIA", "FFprobe retornou dados invalidos.", 422
            ) from exc
        streams = data.get("streams") if isinstance(data.get("streams"), list) else []
        duration = _float((data.get("format") or {}).get("duration"), 0.0)
        video = next((s for s in streams if s.get("codec_type") == "video"), {})
        audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
        from .audio_streams import audio_stream_catalog
        if duration <= 0:
            duration = max((_float(s.get("duration"), 0.0) for s in streams), default=0.0)
        fps = _probe_fps(video)
        frames = _probe_frames(video, fps, duration)
        from .color_pipeline import color_info
        return {
            "colorInfo": color_info(video),
            "duration": max(0.0, round(duration, 6)),
            "width": int(video.get("width") or 0),
            "height": int(video.get("height") or 0),
            # O fps do ARQUIVO. Sem ele a timeline so conhecia a duracao e nao
            # tinha como saber que um clipe de 60 fps tem 490 frames -- e a
            # edicao frame-accurate (secao 12) ficava impossivel de conferir.
            "fps": fps,
            "frames": frames,
            "hasVideo": bool(video),
            "hasAudio": bool(audio),
            "videoCodec": str(video.get("codec_name") or ""),
            "audioCodec": str(audio.get("codec_name") or ""),
            "audioStreams": audio_stream_catalog(streams),
        }

    def _kind_for_suffix(self, suffix: str) -> str:
        suffix = suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            return "image"
        if suffix in VIDEO_SUFFIXES:
            return "video"
        if suffix in AUDIO_SUFFIXES:
            return "audio"
        return ""

    def add_upload(self, project_id: str, upload: UploadFile) -> Dict[str, Any]:
        safe_name = _safe_leaf(upload.filename or "midia.bin", "midia.bin")
        suffix = Path(safe_name).suffix.lower()
        kind = self._kind_for_suffix(suffix)
        if not kind:
            try:
                upload.file.close()
            except Exception:
                pass
            raise EditorSuiteError(
                "UNSUPPORTED_MEDIA",
                "Use um arquivo de video, audio ou imagem compativel.",
                415,
            )
        asset_id = uuid.uuid4().hex
        # 0.2: a copia e a sondagem ficam FORA do lock global. Um upload grande
        # pode levar minutos e nao deve congelar o resto da interface.
        # Validamos o projeto antes (barato) e so pegamos o lock para gravar.
        if not self._project_path(project_id).is_file():
            raise EditorSuiteError("PROJECT_NOT_FOUND", "Projeto nao encontrado.", 404)
        project_dir = self._project_dir(project_id)
        target = (project_dir / "media" / f"{asset_id}_{safe_name}").resolve()
        if project_dir not in target.parents:
            raise EditorSuiteError("INVALID_MEDIA_PATH", "Destino de midia invalido.", 400)
        try:
            size = _bounded_copy(upload, target, self.max_upload_bytes)
            probe = self._probe(target)
            if kind == "video" and not probe["hasVideo"]:
                raise EditorSuiteError("INVALID_MEDIA", "O arquivo nao contem video.", 422)
            if kind == "audio" and not probe["hasAudio"]:
                raise EditorSuiteError("INVALID_MEDIA", "O arquivo nao contem audio.", 422)
        except Exception:
            # Limpeza best-effort: uma falha aqui nao pode substituir o erro
            # original (arquivo invalido, limite excedido, etc.).
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        asset = {
            "assetId": asset_id,
            "name": safe_name,
            "kind": kind,
            "relativePath": target.relative_to(project_dir).as_posix(),
            "mediaType": upload.content_type
            or mimetypes.guess_type(safe_name)[0]
            or "application/octet-stream",
            "size": size,
            "duration": probe["duration"],
            "width": probe["width"],
            "height": probe["height"],
            "fps": probe["fps"],
            "frames": probe["frames"],
            "hasAudio": probe["hasAudio"],
            "audioStreams": probe.get("audioStreams", []),
            "createdAt": _now_iso(),
            "source": "upload",
            "colorInfo": probe.get('colorInfo',{}),
        }
        with self.lock:
            project = self._load_project(project_id)
            project.setdefault("assets", []).append(asset)
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == asset_id
            )

    def add_local_file(
        self,
        project_id: str,
        source: str | Path,
        *,
        progress_callback: Callable[[int, int], None] | None = None,
        cancel_event: Event | None = None,
        processing_progress=None,
    ) -> Dict[str, Any]:
        """Importa um arquivo do disco para a midia do projeto (desktop, Fase 2).

        O original nunca e movido nem alterado: copiamos para `media/`
        em blocos, sem teto artificial de tamanho e sem carregar o arquivo
        inteiro na RAM. O espaco livre e conferido antes da copia; sondagem
        ffprobe e validacoes de midia continuam obrigatorias.
        """
        origin = Path(str(source)).expanduser()
        if not origin.is_file():
            raise EditorSuiteError("MEDIA_NOT_FOUND", "Arquivo nao encontrado no disco.", 404)
        safe_name = _safe_leaf(origin.name, "midia.bin")
        suffix = Path(safe_name).suffix.lower()
        kind = self._kind_for_suffix(suffix)
        if not kind:
            raise EditorSuiteError(
                "UNSUPPORTED_MEDIA",
                "Use um arquivo de video, audio ou imagem compativel.",
                415,
            )
        # Validacao barata do projeto antes da copia (fora do lock, como no upload).
        if not self._project_path(project_id).is_file():
            raise EditorSuiteError("PROJECT_NOT_FOUND", "Projeto nao encontrado.", 404)
        project_dir = self._project_dir(project_id)
        asset_id = uuid.uuid4().hex
        target = (project_dir / "media" / f"{asset_id}_{safe_name}").resolve()
        if project_dir not in target.parents:
            raise EditorSuiteError("INVALID_MEDIA_PATH", "Destino de midia invalido.", 400)
        try:
            size = _copy_local_file(
                origin,
                target,
                progress_callback=progress_callback,
                cancel_event=cancel_event,
            )
            _raise_if_import_cancelled(cancel_event)
            probe = self._probe(target,cancel_event=cancel_event) if cancel_event is not None else self._probe(target)
            _raise_if_import_cancelled(cancel_event)
            if kind == "video" and not probe["hasVideo"]:
                raise EditorSuiteError("INVALID_MEDIA", "O arquivo nao contem video.", 422)
            if kind == "audio" and not probe["hasAudio"]:
                raise EditorSuiteError("INVALID_MEDIA", "O arquivo nao contem audio.", 422)
        except Exception:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        asset = {
            "assetId": asset_id,
            "name": safe_name,
            "kind": kind,
            "relativePath": target.relative_to(project_dir).as_posix(),
            "mediaType": mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
            "size": size,
            "duration": probe["duration"],
            "width": probe["width"],
            "height": probe["height"],
            "fps": probe["fps"],
            "frames": probe["frames"],
            "hasAudio": probe["hasAudio"],
            "audioStreams": probe.get("audioStreams", []),
            "createdAt": _now_iso(),
            "source": "local-import",
            "colorInfo": probe.get('colorInfo',{}),
            "sourcePath": str(origin.resolve()),
        }
        with self.lock:
            project = self._load_project(project_id)
            project.setdefault("assets", []).append(asset)
            saved = self._save_project(project)
            created = next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == asset_id
            )
        # Item 251: proxy automatico no import (fora do lock; falha de proxy
        # nunca quebra o import — o asset entra sem proxy e o usuario gera
        # depois pelo botao).
        try:
            if str(created.get("kind") or "") == "video":
                auto = normalize_auto_proxy((saved.get("settings") or {}).get("autoProxy"))
                limiar = AUTO_PROXY_THRESHOLD.get(auto, 0)
                if limiar and int(created.get("height") or 0) > limiar:
                    preset_cfg = normalize_proxy_preset(
                        (saved.get("settings") or {}).get("proxyPreset")
                    )
                    created = self.create_proxy(project_id, asset_id, preset_cfg,cancel_event=cancel_event,
                        progress_callback=(lambda pct:processing_progress(pct,'proxy')) if processing_progress else None)
        except Exception:  # noqa: BLE001 - import vale mais que proxy
            pass
        return created

    def asset_usage(self, project_id: str, asset_id: str) -> Dict[str, Any]:
        """Describe all current sequence references before library removal."""
        from .asset_usage import asset_references
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            references = asset_references(project, asset_id)
            return {"projectId": project_id, "assetId": asset_id, "name": asset.get("name", ""),
                    "revision": project["revision"], "inUse": bool(references),
                    "clipCount": len(references),
                    "sequenceCount": len({ref["sequenceId"] for ref in references}),
                    "references": references}

    def remove_asset(self, project_id: str, asset_id: str, *, expected_revision=None) -> Dict[str, Any]:
        """Remove um asset da midia do projeto (desktop, Fase 2).

        Recusa referências em qualquer sequência (409 ASSET_IN_USE).
        A cópia da mídia permanece para versões salvas, undo e jobs já
        iniciados. Proxies são derivados regeneráveis; o original externo
        nunca é tocado. Remover da biblioteca não é apagar definitivamente.
        """
        with self.lock:
            project = self._load_project(project_id)
            self._asset(project, asset_id)
            if expected_revision is not None:
                self._check_revision(project, expected_revision)
            self._check_project_lock(project_id)
            from .asset_usage import asset_references
            references = asset_references(project, asset_id)
            if references:
                names = list(dict.fromkeys(ref["sequenceName"] for ref in references))
                raise EditorSuiteError(
                    "ASSET_IN_USE",
                    f"Este arquivo está na timeline, usado por {len(references)} clipe(s) em: "
                    + ", ".join(names) + ". Remova esses clipes antes de retirar a mídia da biblioteca.",
                    409,
                    {"references": references},
                )
            from .asset_usage import retire_asset
            retire_asset(project, asset_id)
            saved = self._save_project(project)
        try:
            # Proxy orfao nao fica no disco: sai junto com o asset.
            proxies_dir = self._project_dir(project_id) / "proxies"
            if proxies_dir.is_dir():
                for proxy_file in sorted(proxies_dir.glob(f"{asset_id}_*.mp4")):
                    try:
                        proxy_file.unlink(missing_ok=True)
                    except OSError:
                        pass
        except OSError:
            pass
        return {"ok": True, "assetId": asset_id, "revision": saved.get("revision"),
                "mediaRetained": True}

    def create_hyperframe(
        self,
        project_id: str,
        template: str,
        parameters: dict,
        *,
        width: int = 1280,
        height: int = 720,
        duration: float = 3.0,
    ) -> Dict[str, Any]:
        """Renderiza template HyperFrames como asset de video (FASE 19).

        O asset guarda template+parameters (secao 55): reeditar e
        re-renderizar, nunca so o mp4. template="custom" usa o DSL do
        creative mode (FASE 21), com parameters={"spec": {...}}.
        """
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.hyperframes.bridge import render_template
        from engines.hyperframes.creative import render_creative, validate_composition

        if not self._project_path(project_id).is_file():
            raise EditorSuiteError("PROJECT_NOT_FOUND", "Projeto nao encontrado.", 404)
        project_dir = self._project_dir(project_id)
        asset_id = uuid.uuid4().hex
        target = (project_dir / "media" / f"{asset_id}_hyperframes.mp4").resolve()
        if project_dir not in target.parents:
            raise EditorSuiteError("INVALID_MEDIA_PATH", "Destino de midia invalido.", 400)
        try:
            if template == "custom":
                spec = validate_composition((dict(parameters or {})).get("spec"))
                render_creative(self.ffmpeg, spec, target)
            else:
                render_template(
                    self.ffmpeg,
                    template,
                    dict(parameters or {}),
                    target,
                    width=width,
                    height=height,
                    duration=duration,
                )
            probe = self._probe(target)
        except (ValueError, RuntimeError) as exc:
            raise EditorSuiteError("HYPERFRAME_FAILED", str(exc)[:300], 422) from exc
        asset = {
            "assetId": asset_id,
            "name": f"{template}.mp4",
            "kind": "video",
            "relativePath": target.relative_to(project_dir).as_posix(),
            "mediaType": "video/mp4",
            "size": target.stat().st_size,
            "duration": probe["duration"],
            "width": probe["width"],
            "height": probe["height"],
            "hasAudio": False,
            "createdAt": _now_iso(),
            "source": "hyperframes",
            "hyperframes": {"template": template, "parameters": dict(parameters or {})},
        }
        with self.lock:
            project = self._load_project(project_id)
            project.setdefault("assets", []).append(asset)
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == asset_id
            )

    def update_hyperframe(
        self,
        project_id: str,
        asset_id: str,
        parameters: dict,
    ) -> Dict[str, Any]:
        """Re-renderiza com novos parametros (FASE 20: editavel de verdade)."""
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.hyperframes.bridge import render_template
        from engines.hyperframes.creative import render_creative, validate_composition

        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            if asset.get("source") != "hyperframes":
                raise EditorSuiteError("NOT_HYPERFRAME", "Asset nao e HyperFrame.", 415)
            stored = dict(asset.get("hyperframes") or {})
            template = str(stored.get("template") or "")
            merged = dict(stored.get("parameters") or {})
            merged.update(dict(parameters or {}))
            project_dir = self._project_dir(project_id)
            target = (project_dir / str(asset.get("relativePath") or "")).resolve()
            if project_dir not in target.parents:
                raise EditorSuiteError("INVALID_MEDIA_PATH", "Destino invalido.", 400)
        try:
            if template == "custom":
                spec = validate_composition(merged.get("spec"))
                render_creative(self.ffmpeg, spec, target)
            else:
                render_template(self.ffmpeg, template, merged, target)
            probe = self._probe(target)
        except (ValueError, RuntimeError) as exc:
            raise EditorSuiteError("HYPERFRAME_FAILED", str(exc)[:300], 422) from exc
        with self.lock:
            project = self._load_project(project_id)
            for item in project.get("assets", []):
                if item.get("assetId") == asset_id:
                    item["hyperframes"] = {"template": template, "parameters": merged}
                    item["duration"] = probe["duration"]
                    item["size"] = target.stat().st_size
                    break
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == asset_id
            )

    def _asset(self, project: Dict[str, Any], asset_id: str) -> Dict[str, Any]:
        asset_id = _safe_id(asset_id, "Arquivo")
        asset = next((a for a in project.get("assets", []) if a.get("assetId") == asset_id), None)
        if not asset:
            raise EditorSuiteError("ASSET_NOT_FOUND", "Arquivo nao encontrado.", 404)
        return asset

    def asset_path(self, project_id: str, asset_id: str) -> tuple[Path, Dict[str, Any]]:
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            project_dir = self._project_dir(project_id)
            path = (project_dir / str(asset.get("relativePath") or "")).resolve(strict=True)
            if project_dir not in path.parents or not path.is_file():
                raise EditorSuiteError("ASSET_NOT_FOUND", "Arquivo nao encontrado.", 404)
            return path, _clone(asset)

    @staticmethod
    def _existing_proxy_file(project_dir: Path, asset: dict) -> Path | None:
        rel=str(asset.get('proxyPath') or '')
        if not rel:return None
        path=(project_dir/rel).resolve()
        return path if project_dir in path.parents and path.is_file() else None

    def proxy_inventory(self,project_id: str) -> Dict[str, Any]:
        """Read-only file availability; a missing proxy never appears as ready."""
        with self.lock:
            project=self._load_project(project_id);directory=self._project_dir(project_id)
            enabled=bool((project.get('settings') or {}).get('proxyEnabled',True))
            items={}
            for asset in project.get('assets',[]):
                available=self._existing_proxy_file(directory,asset) is not None
                state=('active' if enabled else 'disabled') if available else ('missing' if asset.get('proxyPath') else 'none')
                items[asset['assetId']]={'available':available,'state':state,
                    'preset':str(asset.get('proxyPreset') or '720p') if available else ''}
            return items

    def proxy_path(self, project_id: str, asset_id: str) -> tuple[Path | None, Dict[str, Any]]:
        """Caminho do proxy, se existir E estiver ligado (player usa o retorno;
        export usa o original). Com o toggle desligado (item 250) devolve
        None mesmo havendo arquivo — [ ORIGINAL ] em vez de [ PROXY ]."""
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            if not bool((project.get("settings") or {}).get("proxyEnabled", True)):
                return None, _clone(asset)
            project_dir = self._project_dir(project_id)
            return self._existing_proxy_file(project_dir,asset), _clone(asset)

    def create_proxy(
        self, project_id: str, asset_id: str, preset: str = "720p", *, cancel_event=None,progress_callback=None,process_started=None
    ) -> Dict[str, Any]:
        """Gera proxy do video (itens 247/248): player edita leve, export usa
        o original. Idempotente por preset: reusa o arquivo quando mais novo
        que a fonte; video na altura do preset ou abaixo nao precisa
        (proxyPath vazio, sem erro)."""
        from engines.media.process import run_media_process,check_cancelled
        check_cancelled(cancel_event)
        def probe_file(path):return self._probe(path,cancel_event=cancel_event) if cancel_event is not None else self._probe(path)
        wanted = normalize_proxy_preset(preset)
        spec = PROXY_PRESETS[wanted]
        with self.lock:
            project = self._load_project(project_id)
            self._check_project_lock(project_id)
            asset = self._asset(project, asset_id)
            if asset.get("kind") != "video":
                raise EditorSuiteError("PROXY_VIDEO_ONLY", "Proxy e so para video.", 415)
            project_dir = self._project_dir(project_id)
            source = (project_dir / str(asset.get("relativePath") or "")).resolve(strict=True)
            height = int(asset.get("height") or 0)
            proxies_dir = project_dir / "proxies"
            initial = tuple(str(asset.get(key) or "") for key in ("relativePath", "mediaGeneration", "proxyPath"))
            source_stamp = (source.stat().st_size, source.stat().st_mtime_ns)
            cached = project_dir / str(asset.get("proxyPath") or "")
            if str(asset.get("proxyPreset") or "") != wanted or project_dir not in cached.resolve().parents:
                cached = None
            if height <= spec["height"]:
                check_cancelled(cancel_event)
                return self._store_proxy(project, asset, "", wanted)
        source_probe = probe_file(source)
        streams = source_probe.get("audioStreams") or []
        layout = [(s["language"], s["title"], s["channels"]) for s in streams]
        if cached and cached.is_file() and cached.stat().st_mtime >= source.stat().st_mtime:
            try:
                probe = probe_file(cached)
                compatible = probe.get("hasVideo") and probe.get("height") == spec["height"] and layout == [
                    (s["language"], s["title"], s["channels"]) for s in probe.get("audioStreams") or []]
            except (EditorSuiteError, OSError):
                compatible = False
            if compatible:
                after = source.stat()
                if source_stamp != (after.st_size, after.st_mtime_ns):
                    raise EditorSuiteError("MEDIA_CHANGED", "A fonte mudou durante a geração do proxy. Tente novamente.", 409)
                with self.lock:
                    project = self._load_project(project_id)
                    asset = self._asset(project, asset_id)
                    current = tuple(str(asset.get(key) or "") for key in ("relativePath", "mediaGeneration", "proxyPath"))
                    if current != initial:
                        raise EditorSuiteError("MEDIA_CHANGED", "A mídia mudou durante a geração do proxy. Tente novamente.", 409)
                    check_cancelled(cancel_event)
                    return self._store_proxy(project, asset, cached.relative_to(project_dir).as_posix(), wanted,
                                             probe.get("audioStreams") or [])
        proxies_dir.mkdir(parents=True, exist_ok=True)
        target = proxies_dir / f"{asset_id}_{uuid.uuid4().hex}_{wanted}.mp4"
        relative = target.relative_to(project_dir).as_posix()
        # Temp COM extensao .mp4: sem ela o FFmpeg nao deduz o muxer.
        temp = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.mp4")
        audio_args = ["-c:a", "aac", "-b:a", "128k"] if streams else ["-an"]
        for ordinal, stream in enumerate(streams):
            audio_args += [f"-metadata:s:a:{ordinal}", "language=" + stream["language"]]
            if stream["title"]:
                audio_args += [f"-metadata:s:a:{ordinal}", "handler_name=" + stream["title"]]
        cmd = [
            self.ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map", "0:v:0", "-map", "0:a?",
            "-vf",
            f"scale=-2:{spec['height']}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            str(spec["crf"]),
            *audio_args,
            "-movflags",
            "+faststart",
            str(temp),
        ]
        committed = False
        try:
            proc=run_media_process(cmd,timeout=600,cancel_event=cancel_event,progress=progress_callback,
                duration=float(source_probe.get('duration') or 0),progress_dir=proxies_dir,process_started=process_started,text=True)
            if proc.returncode != 0:
                raise EditorSuiteError("PROXY_FAILED", "Nao foi possivel gerar o proxy.", 500, proc.stderr[-1000:])
            check_cancelled(cancel_event)
            os.replace(temp, target)
            probe = probe_file(target)
            if probe.get("height") != spec["height"] or layout != [
                    (s["language"], s["title"], s["channels"]) for s in probe.get("audioStreams") or []]:
                raise EditorSuiteError("PROXY_FAILED", "O proxy não preservou o catálogo de áudio da fonte.", 422)
            after = source.stat()
            if source_stamp != (after.st_size, after.st_mtime_ns):
                raise EditorSuiteError("MEDIA_CHANGED", "A fonte mudou durante a geração do proxy. Tente novamente.", 409)
            with self.lock:
                project = self._load_project(project_id)
                self._check_project_lock(project_id)
                asset = self._asset(project, asset_id)
                current = tuple(str(asset.get(key) or "") for key in ("relativePath", "mediaGeneration", "proxyPath"))
                if current != initial:
                    raise EditorSuiteError("MEDIA_CHANGED", "A mídia mudou durante a geração do proxy. Tente novamente.", 409)
                check_cancelled(cancel_event)
                result = self._store_proxy(project, asset, relative, wanted, probe.get("audioStreams") or [])
                committed = True
                return result
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError("PROXY_FAILED", f"Não foi possível gerar/gravar o proxy: {exc}", 503) from exc
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            if not committed:
                with self.lock:
                    try:
                        current = json.loads(self._project_path(project_id).read_bytes())
                        committed = any(a.get("proxyPath") == relative for a in current.get("assets", []))
                    except FileNotFoundError:
                        committed = False
                    except (OSError, ValueError, TypeError, AttributeError):
                        committed = True
                if not committed:
                    try:
                        target.unlink(missing_ok=True)
                    except OSError:
                        pass

    def detach_proxy(self, project_id: str, asset_id: str) -> Dict[str, Any]:
        """Desanexa o proxy (item 249): apaga os arquivos gerados e limpa o
        asset. O original e a edicao nao mudam — so volta a pesar."""
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            project_dir = self._project_dir(project_id)
            proxies_dir = project_dir / "proxies"
            if proxies_dir.is_dir():
                for proxy_file in sorted(proxies_dir.glob(f"{asset_id}_*.mp4")):
                    try:
                        if project_dir in proxy_file.resolve().parents:
                            proxy_file.unlink(missing_ok=True)
                    except OSError:
                        pass
            return self._store_proxy(project, asset, "", "720p")

    def attach_proxy(self, project_id: str, asset_id: str, source: str | Path) -> Dict[str, Any]:
        """Anexa um proxy pronto de fora (item 249): copia para dentro do
        projeto e valida que tem video. O arquivo do usuario nao e movido."""
        origin = Path(str(source)).expanduser()
        if not origin.is_file() or origin.stat().st_size == 0:
            raise EditorSuiteError("MEDIA_NOT_FOUND", "Arquivo de proxy invalido.", 404)
        origin = origin.resolve(strict=True)
        before = origin.stat()
        with self.lock:
            project = self._load_project(project_id)
            self._check_project_lock(project_id)
            asset = self._asset(project, asset_id)
            if asset.get("kind") != "video":
                raise EditorSuiteError("PROXY_VIDEO_ONLY", "Proxy e so para video.", 415)
            project_dir = self._project_dir(project_id)
            proxies_dir = project_dir / "proxies"
            initial = tuple(str(asset.get(key) or "") for key in ("relativePath", "mediaGeneration", "proxyPath"))
            # Open decoders and saved revisions can still reference the old copy.
            target = proxies_dir / f"{asset_id}_{uuid.uuid4().hex}_custom.mp4"
            relative = target.relative_to(project_dir).as_posix()
        proxies_dir.mkdir(parents=True, exist_ok=True)
        committed = False
        try:
            size = _copy_local_file(origin, target)
            probe = self._probe(target)
            if not probe.get("hasVideo"):
                raise EditorSuiteError("INVALID_MEDIA", "O arquivo nao contem video.", 422)
            after = origin.stat()
            if size != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise EditorSuiteError("MEDIA_CHANGED", "O proxy mudou durante a cópia. Tente novamente.", 409)
            with self.lock:
                project = self._load_project(project_id)
                self._check_project_lock(project_id)
                asset = self._asset(project, asset_id)
                current = tuple(str(asset.get(key) or "") for key in ("relativePath", "mediaGeneration", "proxyPath"))
                if current != initial:
                    raise EditorSuiteError("MEDIA_CHANGED", "A mídia mudou durante a cópia do proxy. Tente novamente.", 409)
                result = self._store_proxy(project, asset, relative, "custom", probe.get("audioStreams") or [])
                committed = True
                return result
        except EditorSuiteError:
            raise
        except Exception as exc:  # noqa: BLE001 - sonda falhou, sem proxy
            raise EditorSuiteError("PROXY_FAILED", f"Nao deu para ler o proxy: {exc}", 422) from exc
        finally:
            if not committed:
                # An exception after atomic JSON replacement must not orphan its media.
                with self.lock:
                    try:
                        current = json.loads(self._project_path(project_id).read_bytes())
                        committed = any(a.get("proxyPath") == relative for a in current.get("assets", []))
                    except FileNotFoundError:
                        committed = False
                    except (OSError, ValueError, TypeError, AttributeError):
                        committed = True  # Preserve the copy when disk state is uncertain.
                if not committed:
                    try:
                        target.unlink(missing_ok=True)
                    except OSError:
                        pass

    def set_master_effects(
        self,
        project_id: str,
        asset_id: str,
        expected_revision: int,
        effects: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Pilha de efeitos do MESTRE (item 78): vale para TODAS as instancias
        do asset na timeline. Normalizada como a do clipe (tipo desconhecido
        cai fora, nunca levanta); limite igual ao do clipe."""
        from .common import MAX_EFFECTS

        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision or 0))
            asset = self._asset(project, asset_id)
            if asset.get("kind") not in {"video", "image"}:
                raise EditorSuiteError(
                    "MASTER_FX_VIDEO_ONLY",
                    "Efeito do mestre e so para video/imagem.",
                    415,
                )
            limpos = normalize_effects(effects)
            if len(limpos) > MAX_EFFECTS:
                raise EditorSuiteError(
                    "TOO_MANY_EFFECTS", f"Limite de {MAX_EFFECTS} efeitos.", 422
                )
            for item in project.get("assets", []):
                if item.get("assetId") == asset.get("assetId"):
                    item["masterEffects"] = limpos
                    break
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item.get("assetId") == asset.get("assetId")
            )

    def get_proxy_settings(self, project_id: str) -> Dict[str, Any]:
        """Leitura das chaves de proxy em settings (defaults p/ projeto antigo)."""
        with self.lock:
            project = self._load_project(project_id)
            settings = project.get("settings") or {}
            return {
                "proxyEnabled": bool(settings.get("proxyEnabled", True)),
                "autoProxy": normalize_auto_proxy(settings.get("autoProxy", "off")),
                "proxyPreset": normalize_proxy_preset(settings.get("proxyPreset", "720p")),
            }

    def set_proxy_settings(self, project_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        """Grava chaves de proxy (itens 250/251) com revisao otimista."""
        patch = dict(patch or {})
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(patch.get("expectedRevision") or 0))
            settings = dict(project.get("settings") or {})
            if "proxyEnabled" in patch:
                settings["proxyEnabled"] = bool(patch["proxyEnabled"])
            if "autoProxy" in patch:
                settings["autoProxy"] = normalize_auto_proxy(patch["autoProxy"])
            if "proxyPreset" in patch:
                settings["proxyPreset"] = normalize_proxy_preset(patch["proxyPreset"])
            project["settings"] = settings
            saved = self._save_project(project)
            return {"revision": saved.get("revision"), **self._proxy_settings_of(saved)}

    @staticmethod
    def _proxy_settings_of(project: Dict[str, Any]) -> Dict[str, Any]:
        settings = project.get("settings") or {}
        return {
            "proxyEnabled": bool(settings.get("proxyEnabled", True)),
            "autoProxy": normalize_auto_proxy(settings.get("autoProxy", "off")),
            "proxyPreset": normalize_proxy_preset(settings.get("proxyPreset", "720p")),
        }

    def _store_proxy(
        self, project: Dict[str, Any], asset: Dict[str, Any], rel: str, preset: str = "720p",
        audio_streams: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        for item in project.get("assets", []):
            if item.get("assetId") == asset.get("assetId"):
                item["proxyPath"] = rel
                item["proxyPreset"] = str(preset or "720p")
                if rel and audio_streams is not None:
                    item["proxyAudioStreams"] = audio_streams
                else:
                    item.pop("proxyAudioStreams", None)
                break
        saved = self._save_project(project)
        return next(
            item
            for item in self._decorate_project(saved)["assets"]
            if item["assetId"] == asset.get("assetId")
        )

    def ensure_asset_previews(self, project_id: str, asset_id: str, *, cancel_event=None,progress_callback=None,process_started=None) -> Dict[str, Any]:
        """Gera thumb + waveform no cache (FASE 13). Chamado no import (worker)
        e sob demanda; nunca na thread da UI. Caminhos relativos a data_root."""
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.media.thumbnails import ensure_thumbnail, thumb_path_for
        from engines.media.waveform import ensure_waveform, wave_path_for
        from .cache_policy import asset_cache_lock
        from engines.media.process import check_cancelled,cancellable_lock
        check_cancelled(cancel_event)
        def report(pct,phase):
            if progress_callback is not None:progress_callback(pct,phase)

        with self.lock:
            project = self._load_project(project_id)
            initial = self._asset(project, asset_id)
            source_rel = str(initial.get("relativePath") or "")
            generation = str(initial.get("mediaGeneration") or "")
            cache_id = "relink-" + generation if re.fullmatch(r"[0-9a-f]{32}", generation) else asset_id
        with cancellable_lock(asset_cache_lock(self, cache_id),cancel_event):
            with self.lock:
                project = self._load_project(project_id)
                asset = self._asset(project, asset_id)
                if (str(asset.get("relativePath") or "") != source_rel
                        or str(asset.get("mediaGeneration") or "") != generation):
                    if cancel_event is not None:raise EditorSuiteError('MEDIA_CHANGED','A mídia mudou durante a geração das prévias. Tente novamente.',409)
                    return _clone(asset)
                project_dir = self._project_dir(project_id)
                source = (project_dir / str(asset.get("relativePath") or "")).resolve(strict=True)
                kind = str(asset.get("kind") or "")
                has_audio = bool(asset.get("hasAudio"))
                cache_root = self.root.parent / "cache"
            thumb_rel, wave_rel = "", ""
            if kind in ("video", "image"):
                target = thumb_path_for(cache_root, cache_id)
                made = ensure_thumbnail(self.ffmpeg, source, target, still_image=(kind == "image"),
                    cancel_event=cancel_event,progress=lambda pct:report(pct,'thumbnail'),process_started=process_started)
                if made is None:raise EditorSuiteError('PREVIEW_FAILED','Não foi possível gerar a miniatura. Tente novamente.',503)
                if made is not None:
                    os.utime(made, None)
                    thumb_rel = made.relative_to(self.root.parent).as_posix()
            if has_audio:
                target = wave_path_for(cache_root, cache_id)
                made = ensure_waveform(
                    self.ffmpeg, source, target, duration=float(asset.get("duration") or 0.0),
                    cancel_event=cancel_event,progress=lambda pct:report(pct,'waveform'),process_started=process_started
                )
                if made is None:raise EditorSuiteError('PREVIEW_FAILED','Não foi possível gerar a forma de onda. Tente novamente.',503)
                if made is not None:
                    os.utime(made, None)
                    wave_rel = made.relative_to(self.root.parent).as_posix()
            check_cancelled(cancel_event)
            with self.lock:
                check_cancelled(cancel_event)
                project = self._load_project(project_id)
                item = self._asset(project, asset_id)
                if (str(item.get("relativePath") or "") != source_rel
                        or str(item.get("mediaGeneration") or "") != generation):
                    if cancel_event is not None:raise EditorSuiteError('MEDIA_CHANGED','A mídia mudou durante a geração das prévias. Tente novamente.',409)
                    return _clone(item)
                # Reutilizar cache ou falhar sem alterar os caminhos nao e
                # uma nova revisao do projeto. Compare com o estado atual,
                # relido depois do FFmpeg, mantendo commits reais visiveis.
                changed = (str(item.get("thumbPath") or "") != thumb_rel
                           or str(item.get("wavePath") or "") != wave_rel)
                if changed:
                    item["thumbPath"] = thumb_rel
                    item["wavePath"] = wave_rel
                saved = self._save_project(project) if changed else project
                return next(
                    item
                    for item in self._decorate_project(saved)["assets"]
                    if item["assetId"] == asset_id
                )

    def asset_preview_file(self, project_id: str, asset_id: str, kind: str) -> Path | None:
        """Arquivo de cache (thumb/wave) ou None. So leitura de disco."""
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            rel = str(asset.get("thumbPath" if kind == "thumb" else "wavePath") or "")
            if not rel:
                return None
            path = (self.root.parent / rel).resolve()
            if self.root.parent not in path.parents or not path.is_file():
                return None
            try:
                os.utime(path, None)
            except OSError:
                pass
            return path

    def clip_peaks(self, project_id: str, clip_id: str, limit: int = 160) -> list:
        """Picos p/ Timeline (le JSON do cache; sem FFmpeg — seguro na UI)."""
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.media.waveform import read_peaks

        with self.lock:
            project = self._load_project(project_id)
            clip = next((c for c in project.get("clips", []) if c.get("clipId") == clip_id), None)
            if clip is None or not clip.get("assetId"):
                return []
            asset = next(
                (a for a in project.get("assets", []) if a.get("assetId") == clip["assetId"]),
                None,
            )
            if asset is None:
                return []
            rel = str(asset.get("wavePath") or "")
            if not rel:
                return []
            path = (self.root.parent / rel).resolve()
        try:
            os.utime(path, None)
        except OSError:
            pass
        return read_peaks(path, limit)

    def process_audio(
        self,
        project_id: str,
        asset_id: str,
        ops: list,
        duck_asset_id: str = "",
        role: str = "",
        audio_stream: int = 0,
    ) -> Dict[str, Any]:
        """Aplica ops de audio gerando NOVO asset (FASE 18, secao 30).

        Original intacto; variante com `source="audio-process"`. Para
        substituir a fonte use replace_clip_audio_variant, preservando o clipe.
        """
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.audio.filters import normalize_audio_role, validate_ops
        from engines.audio.processor import process_asset
        from .audio_streams import media_source_key

        clean = validate_ops(ops)
        if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
            raise EditorSuiteError('INVALID_AUDIO_STREAM', 'Faixa de áudio inválida.', 422)
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            if not asset.get("hasAudio"):
                raise EditorSuiteError("AUDIO_REQUIRED", "Sem faixa de audio.", 415)
            project_dir = self._project_dir(project_id)
            source = (project_dir / str(asset.get("relativePath") or "")).resolve(strict=True)
            source_key = media_source_key(asset)
            streams = asset.get('audioStreams')
            if not isinstance(streams, list):
                streams = self._probe(source).get('audioStreams', [])
            if audio_stream >= len(streams):
                raise EditorSuiteError('INVALID_AUDIO_STREAM', 'A faixa de áudio escolhida não existe nesta mídia.', 422)
            duck_key = None
            duck_source_key = ''
            if any(op["op"] == "duck" for op in clean):
                if not duck_asset_id:
                    raise EditorSuiteError("DUCK_VOICE_REQUIRED", "Duck precisa da voz.", 422)
                _key_path, key_asset = self.asset_path(project_id, duck_asset_id)
                if not key_asset.get("hasAudio"):
                    raise EditorSuiteError("AUDIO_REQUIRED", "Voz sem audio.", 415)
                duck_key = _key_path
                duck_source_key = media_source_key(key_asset)
            variant_id = uuid.uuid4().hex
            safe_name = _safe_leaf(asset.get("name") or "audio.wav", "audio.wav")
            stem = Path(safe_name).stem
            # WAV always; the processor uses float PCM for EQ headroom.
            target = (project_dir / "media" / f"{variant_id}_fx_{stem}.wav").resolve()
            if project_dir not in target.parents:
                raise EditorSuiteError("INVALID_MEDIA_PATH", "Destino invalido.", 400)
            if target.exists():
                raise EditorSuiteError('MEDIA_TARGET_EXISTS', 'O destino da variante já existe.', 409)
        made = process_asset(self.ffmpeg, source, target, clean, duck_key=duck_key, audio_stream=audio_stream)
        probe = self._probe(made)
        entry = {
            "assetId": variant_id,
            "name": f"{stem} [{','.join(op['op'] for op in clean)}].wav",
            "kind": "audio",
            "relativePath": made.relative_to(project_dir).as_posix(),
            "mediaType": "audio/wav",
            "size": made.stat().st_size,
            "duration": probe["duration"],
            "width": 0,
            "height": 0,
            "hasAudio": True,
            "createdAt": _now_iso(),
            "source": "audio-process",
            "sourceAssetId": asset_id,
            "sourceAudioStream": audio_stream,
            "sourceMediaKey": source_key,
            "audioOps": clean,
        }
        if role:
            entry["audioRole"] = normalize_audio_role(role)
        if duck_key is not None:
            entry.update(sourceDuckAssetId=duck_asset_id, sourceDuckMediaKey=duck_source_key)
        with self.lock:
            project = self._load_project(project_id)
            try:
                changed = media_source_key(self._asset(project, asset_id)) != source_key
                if duck_key is not None:
                    changed = changed or media_source_key(self._asset(project, duck_asset_id)) != duck_source_key
            except EditorSuiteError as exc:
                if exc.code != 'ASSET_NOT_FOUND':
                    raise
                changed = True
            if changed:
                cleanup_details = None
                # This newly generated path was absent before processing and has
                # not been appended to the current project's assets.
                if made.resolve() == target and not any(a.get('relativePath') == entry['relativePath']
                        for a in project.get('assets', [])):
                    try:
                        made.unlink(missing_ok=True)
                    except OSError as exc:
                        cleanup_details = {'retainedGeneratedPath': str(made), 'cleanupError': str(exc)}
                raise EditorSuiteError('MEDIA_CHANGED',
                    'A fonte mudou durante o processamento. Processe novamente o áudio atual.', 409, cleanup_details)
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == variant_id
            )

    def remix_audio(
        self,
        project_id: str,
        asset_id: str,
        duration: float,
    ) -> Dict[str, Any]:
        """Item 66: encaixa o audio numa duracao (loop se curto, corte se longo).

        Gera NOVO asset (original intacto), como o process_audio.
        """
        alvo_segundos = max(0.5, min(3600.0, float(duration or 0.0)))
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            if not asset.get("hasAudio"):
                raise EditorSuiteError("AUDIO_REQUIRED", "Sem faixa de audio.", 415)
            project_dir = self._project_dir(project_id)
            source = (
                project_dir / str(asset.get("relativePath") or "")
            ).resolve(strict=True)
        variant_id = uuid.uuid4().hex
        stem = Path(_safe_leaf(asset.get("name") or "audio.wav", "audio.wav")).stem
        target = (
            project_dir / "media" / f"{variant_id}_remix_{stem}.wav"
        ).resolve()
        # `-stream_loop -1` repete a fonte; `-t` corta no alvo (cobre curto e
        # longo sem ramo separado).
        cmd = [
            self.ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(source),
            "-t",
            f"{alvo_segundos:.3f}",
            "-vn",
            "-c:a",
            "pcm_s16le",
            str(target),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError(
                "REMIX_FAILED", f"FFmpeg falhou: {exc}", 500
            ) from exc
        if proc.returncode != 0:
            raise EditorSuiteError(
                "REMIX_FAILED",
                "Nao foi possivel encaixar o audio na duracao.",
                422,
                {"stderr": (proc.stderr or "")[-500:]},
            )
        probe = self._probe(target)
        entry = {
            "assetId": variant_id,
            "name": f"{stem} [remix {alvo_segundos:.1f}s].wav",
            "kind": "audio",
            "relativePath": target.relative_to(project_dir).as_posix(),
            "mediaType": "audio/wav",
            "size": target.stat().st_size,
            "duration": probe["duration"],
            "width": 0,
            "height": 0,
            "hasAudio": True,
            "createdAt": _now_iso(),
            "source": "audio-remix",
            "sourceAssetId": asset_id,
        }
        with self.lock:
            project = self._load_project(project_id)
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == variant_id
            )

    def create_subclip(
        self,
        project_id: str,
        asset_id: str,
        start: float,
        duration: float,
    ) -> Dict[str, Any]:
        """Item 246/306: recorta um TRECHO do asset como NOVO asset.

        Video re-codifica (corte preciso); audio sai em WAV pcm. O asset de
        origem nao muda; o novo guarda `clipRange` com o trecho.
        """
        inicio = max(0.0, _float(start, 0.0))
        duracao = max(0.05, _float(duration, 0.0))
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            kind = str(asset.get("kind") or "")
            if kind not in ("video", "audio"):
                raise EditorSuiteError(
                    "INVALID_ASSET_KIND", "Subclip precisa de video ou audio.", 422
                )
            project_dir = self._project_dir(project_id)
            source = (
                project_dir / str(asset.get("relativePath") or "")
            ).resolve(strict=True)
        variant_id = uuid.uuid4().hex
        stem = Path(_safe_leaf(asset.get("name") or "media", "media")).stem
        if kind == "audio":
            suffix, media_type = ".wav", "audio/wav"
            codec = ["-vn", "-c:a", "pcm_s16le"]
        else:
            suffix, media_type = ".mp4", "video/mp4"
            codec = [
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                "-c:a", "aac",
            ]
        target = (project_dir / "media" / f"{variant_id}_sub_{stem}{suffix}").resolve()
        cmd = [
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{inicio:.6f}", "-t", f"{duracao:.6f}",
            "-i", str(source), *codec, "-avoid_negative_ts", "make_zero", str(target),
        ]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=1200,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError(
                "SUBCLIP_FAILED", f"FFmpeg falhou: {exc}", 500
            ) from exc
        if proc.returncode != 0:
            raise EditorSuiteError(
                "SUBCLIP_FAILED",
                "Nao foi possivel recortar o trecho.",
                422,
                {"stderr": (proc.stderr or "")[-500:]},
            )
        probe = self._probe(target)
        entry = {
            "assetId": variant_id,
            "name": f"{stem} [{inicio:.1f}s+{duracao:.1f}s]{suffix}",
            "kind": kind,
            "relativePath": target.relative_to(project_dir).as_posix(),
            "mediaType": media_type,
            "size": target.stat().st_size,
            "duration": probe["duration"],
            "width": int(probe.get("width") or 0),
            "height": int(probe.get("height") or 0),
            "hasAudio": bool(probe.get("hasAudio", kind == "audio")),
            "createdAt": _now_iso(),
            "source": "subclip",
            "sourceAssetId": asset_id,
            "clipRange": {"start": round(inicio, 6), "duration": round(duracao, 6)},
        }
        with self.lock:
            project = self._load_project(project_id)
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == variant_id
            )

    def apply_audio_role(
        self, project_id: str, asset_id: str, role: str, audio_stream: int = 0
    ) -> Dict[str, Any]:
        """Item 62/190 (Essential Sound): aplica a cadeia do papel de audio.

        dialogue -> enhance; music -> normalize; sfx -> normalize+limit;
        ambience -> denoise+normalize. Gera um NOVO asset com `audioRole`.
        """
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.audio.filters import ROLE_OPS, normalize_audio_role

        papel = normalize_audio_role(role)
        ops = [{"op": op} for op in ROLE_OPS[papel]]
        return self.process_audio(project_id, asset_id, ops, role=papel, audio_stream=audio_stream)

    def _audio_analysis_source(self, project_id: str, asset_id: str, audio_stream: int) -> tuple[Path, str]:
        """Validate the audio ordinal before starting read-only analysis."""
        from .audio_streams import media_source_key
        if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
            raise EditorSuiteError('INVALID_AUDIO_STREAM', 'Faixa de áudio inválida.', 422)
        path, asset = self.asset_path(project_id, asset_id)
        if not asset.get('hasAudio'):
            raise EditorSuiteError('AUDIO_REQUIRED', 'Sem faixa de audio.', 415)
        streams = asset.get('audioStreams')
        if not isinstance(streams, list):
            streams = self._probe(path).get('audioStreams', [])
        if audio_stream >= len(streams):
            raise EditorSuiteError('INVALID_AUDIO_STREAM', 'A faixa de áudio escolhida não existe nesta mídia.', 422)
        return path, media_source_key(asset)

    def _check_audio_analysis_source(self, project_id: str, asset_id: str, source_key: str) -> None:
        from .audio_streams import media_source_key
        with self.lock:
            original = self._asset(self._load_project(project_id), asset_id)
            if media_source_key(original) != source_key:
                raise EditorSuiteError('MEDIA_CHANGED',
                    'A fonte mudou durante a análise. Analise novamente o áudio atual.', 409)

    def audio_analysis(self, project_id: str, asset_id: str, audio_stream: int = 0) -> Dict[str, Any]:
        """Silencios + loudness (leitura + FFmpeg; chamar fora da UI thread)."""
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.audio.processor import detect_silence, measure_loudness

        path, source_key = self._audio_analysis_source(project_id, asset_id, audio_stream)
        result = {
            "projectId": project_id,
            "assetId": asset_id,
            "audioStream": audio_stream,
            "mediaKey": source_key,
            "silences": detect_silence(self.ffmpeg, path, audio_stream=audio_stream),
            "loudness": measure_loudness(self.ffmpeg, path, audio_stream=audio_stream),
        }
        self._check_audio_analysis_source(project_id, asset_id, source_key)
        return result

    def detect_asset_silences(
        self,
        project_id: str,
        asset_id: str,
        min_seconds: float = 0.8,
        noise_db: float = -35.0,
        audio_stream: int = 0,
    ) -> Dict[str, Any]:
        """Silencios do asset com tempo (item 27). Leitura + FFmpeg: chamar
        fora da thread da UI. `min_seconds` = silencio minimo que conta."""
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.audio.processor import detect_silence

        minimo = max(0.2, min(10.0, float(min_seconds or 0.8)))
        piso = max(-60.0, min(-10.0, float(noise_db or -35.0)))
        path, source_key = self._audio_analysis_source(project_id, asset_id, audio_stream)
        silences = detect_silence(self.ffmpeg, path, noise_db=piso, min_seconds=minimo, audio_stream=audio_stream)
        limpos = []
        for trecho in silences or []:
            if not isinstance(trecho, dict):
                continue
            ini = max(0.0, float(trecho.get("start") or 0.0))
            fim = max(ini, float(trecho.get("end") or 0.0))
            if fim - ini >= 0.05:
                limpos.append({"start": round(ini, 3), "end": round(fim, 3)})
        limpos.sort(key=lambda t: (t["start"], t["end"]))
        self._check_audio_analysis_source(project_id, asset_id, source_key)
        return {
            "assetId": asset_id,
            "minSeconds": minimo,
            "audioStream": audio_stream,
            "mediaKey": source_key,
            "noiseDb": piso,
            "silences": limpos,
            "count": len(limpos),
        }

    def detect_asset_scenes(
        self,
        project_id: str,
        asset_id: str,
        threshold: float = 0.35,
    ) -> Dict[str, Any]:
        """Cortes de cena do asset (item 21). Roda o FFmpeg; fora da UI."""
        from .scene_detect import parse_showinfo_scenes, scene_filter

        limiar = max(0.05, min(1.0, float(threshold or 0.35)))
        path, asset = self.asset_path(project_id, asset_id)
        if str(asset.get("kind") or "") != "video":
            raise EditorSuiteError(
                "VIDEO_REQUIRED", "A deteccao de cena precisa de um video.", 415
            )
        cmd = [
            self.ffmpeg,
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-vf",
            scene_filter(limiar),
            "-an",
            "-f",
            "null",
            "-",
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=1200,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError(
                "SCENE_DETECT_FAILED", f"FFmpeg falhou: {exc}", 500
            ) from exc
        if proc.returncode != 0:
            raise EditorSuiteError(
                "SCENE_DETECT_FAILED",
                "Nao foi possivel analisar o video.",
                422,
                {"stderr": (proc.stderr or "")[-500:]},
            )
        cenas = [t for t in parse_showinfo_scenes(proc.stderr) if t > 0.04]
        return {
            "assetId": asset_id,
            "threshold": limiar,
            "scenes": [{"time": t} for t in cenas],
            "count": len(cenas),
        }

    def _detect_video_events(
        self, project_id: str, asset_id: str, vf: str, parser: Any, chave: str
    ) -> Dict[str, Any]:
        """Roda um filtro de analise (blackdetect/freezedetect) sobre o video."""
        path, asset = self.asset_path(project_id, asset_id)
        if str(asset.get("kind") or "") != "video":
            raise EditorSuiteError("VIDEO_REQUIRED", "Precisa de um video.", 415)
        cmd = [
            self.ffmpeg, "-hide_banner", "-nostats", "-i", str(path),
            "-vf", vf, "-an", "-f", "null", "-",
        ]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=1200,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError(
                "MEDIA_QC_FAILED", f"FFmpeg falhou: {exc}", 500
            ) from exc
        if proc.returncode != 0:
            raise EditorSuiteError(
                "MEDIA_QC_FAILED",
                "Nao foi possivel analisar o video.",
                422,
                {"stderr": (proc.stderr or "")[-500:]},
            )
        achados = parser(proc.stderr)
        return {"assetId": asset_id, chave: achados, "count": len(achados)}

    def detect_asset_black_frames(
        self, project_id: str, asset_id: str, min_duration: float = 0.3,
        pixel_threshold: float = 0.10,
    ) -> Dict[str, Any]:
        """Item 348: trechos pretos do video (blackdetect)."""
        from .scene_detect import black_filter, parse_blackdetect

        return self._detect_video_events(
            project_id, asset_id,
            black_filter(min_duration, pixel_threshold), parse_blackdetect, "blackFrames",
        )

    def detect_asset_freeze_frames(
        self, project_id: str, asset_id: str, noise_db: float = -60.0,
        min_duration: float = 0.5,
    ) -> Dict[str, Any]:
        """Item 346: trechos congelados/repetidos (freezedetect)."""
        from .scene_detect import freeze_filter, parse_freezedetect

        return self._detect_video_events(
            project_id, asset_id,
            freeze_filter(noise_db, min_duration), parse_freezedetect, "freezes",
        )

    def audio_meters(self, project_id: str, asset_id: str) -> Dict[str, Any]:
        """Item 188: pico/RMS por canal do audio do asset."""
        from .audio_meters import audio_meters as _medir

        path, asset = self.asset_path(project_id, asset_id)
        if str(asset.get("kind") or "") not in ("audio", "video"):
            raise EditorSuiteError(
                "AUDIO_REQUIRED", "Medidor precisa de um audio ou video.", 415
            )
        return {"assetId": asset_id, **_medir(self.ffmpeg, path)}

    def add_shape_overlay(
        self, project_id: str, spec: ShapeCreate
    ) -> Dict[str, Any]:
        """Item 104: gera uma forma (PNG RGBA) e a coloca como sobreposicao."""
        from .shapes import shape_filter

        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            settings = project.get("settings") or {}
            largura = int(settings.get("width") or 1920)
            altura = int(settings.get("height") or 1080)
            asset_id = uuid.uuid4().hex
            project_dir = self._project_dir(project_id)
            target = project_dir / "media" / f"{asset_id}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            filtro = shape_filter(
                spec.model_dump(exclude={"expectedRevision"}), largura, altura
            )
            cmd = [
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i",
                f"color=c=black@0.0:s={largura}x{altura}:d=1",
                "-vf", filtro, "-frames:v", "1", str(target),
            ]
            try:
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise EditorSuiteError(
                    "SHAPE_RENDER_FAILED", f"FFmpeg falhou: {exc}", 500
                ) from exc
            if proc.returncode != 0 or not target.is_file():
                raise EditorSuiteError(
                    "SHAPE_RENDER_FAILED",
                    "Nao foi possivel gerar a forma.",
                    422,
                    {"stderr": (proc.stderr or "")[-400:]},
                )
            entry = {
                "assetId": asset_id,
                "name": f"Forma {spec.shape}",
                "kind": "image",
                "relativePath": target.relative_to(project_dir).as_posix(),
                "mediaType": "image/png",
                "size": target.stat().st_size,
                "width": largura,
                "height": altura,
                "duration": float(spec.duration),
                "hasAudio": False,
                "createdAt": _now_iso(),
                "source": "shape",
            }
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
            revisao = int(saved.get("revision") or 0)
        info = self.add_clip(
            project_id,
            ClipCreate(
                expectedRevision=revisao,
                track="overlay",
                assetId=asset_id,
                sourceStart=0.0,
                sourceEnd=float(spec.duration),
                duration=float(spec.duration),
                timelineStart=float(spec.timelineStart),
            ),
        )
        return {"project": info, "assetId": asset_id, "shape": spec.shape}

    def color_match_clip(self,project_id,target_clip_id,spec):
        """Measure source means without holding the edit lock, then revalidate."""
        from .color_reference import analyze_reference,apply_reference
        analysis=analyze_reference(self,project_id,target_clip_id,spec)
        return apply_reference(self,project_id,target_clip_id,spec,analysis)

    def detect_asset_beats(
        self,
        project_id: str,
        asset_id: str,
        *,
        sensitivity: float = 1.5,
        min_gap: float = 0.25,
    ) -> Dict[str, Any]:
        """Item 67: batidas (segundos da fonte) detectadas no audio do asset."""
        from .beat_detect import detect_beats

        path, _asset = self.asset_path(project_id, asset_id)
        return {
            "assetId": asset_id,
            **detect_beats(
                self.ffmpeg,
                path,
                sensitivity=sensitivity,
                min_gap_seconds=min_gap,
            ),
        }

    def add_beat_markers(
        self, project_id: str, spec: BeatMarkers
    ) -> Dict[str, Any]:
        """Item 67: marca na timeline as batidas do audio de um clipe."""
        from .beat_detect import detect_beats
        from .render_graph import clip_output_duration, normalize_speed

        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = next(
                (
                    c
                    for c in project.get("clips", [])
                    if str(c.get("clipId") or "") == str(spec.clipId)
                ),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            path = self._asset_local_path(project, str(clip.get("assetId") or ""))
            analise = detect_beats(
                self.ffmpeg,
                path,
                sensitivity=spec.sensitivity,
                min_gap_seconds=spec.minGap,
            )
            speed = normalize_speed(clip.get("speed"))
            inicio = _float(clip.get("timelineStart"), 0.0)
            fonte_inicio = _float(clip.get("sourceStart"), 0.0)
            fonte_fim = fonte_inicio + clip_output_duration(clip) * speed
            markers = project.setdefault("markers", [])
            if not isinstance(markers, list):
                markers = project["markers"] = []
            criados: List[Dict[str, Any]] = []
            for batida in analise["beats"]:
                if batida < fonte_inicio - 1e-6 or batida > fonte_fim + 1e-6:
                    continue
                tempo = inicio + (batida - fonte_inicio) / speed
                marker = {
                    "markerId": uuid.uuid4().hex,
                    "time": round(max(0.0, tempo), 6),
                    "label": "Beat",
                    "color": "accent",
                    "kind": "sequence",
                    "description": "",
                }
                markers.append(marker)
                criados.append(marker)
            markers.sort(key=lambda item: _float(item.get("time"), 0.0))
            saved = self._save_project(project)
        return {
            "project": self._decorate_project(saved),
            "markers": criados,
            "count": len(criados),
        }

    def merge_external_audio(
        self, project_id: str, spec: MergeExternalAudio
    ) -> Dict[str, Any]:
        """Item 341: alinha um audio externo ao clipe de camera (waveform)."""
        from .multicam_sync import MAX_SECONDS, audio_sync_points

        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            video = next(
                (
                    c
                    for c in project.get("clips", [])
                    if c.get("clipId") == spec.clipId
                ),
                None,
            )
            if video is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            vasset = self._asset(project, str(video.get("assetId") or ""))
            if not vasset.get("hasAudio"):
                raise EditorSuiteError(
                    "VIDEO_HAS_NO_AUDIO",
                    "O clipe de camera nao tem audio para sincronizar.",
                    422,
                )
            aasset = self._asset(project, str(spec.assetId))
            if str(aasset.get("kind") or "") != "audio" and not aasset.get("hasAudio"):
                raise EditorSuiteError(
                    "AUDIO_REQUIRED", "Informe um arquivo de audio.", 415
                )
            inicio_video = _float(video.get("timelineStart"), 0.0)
            duracao_audio = max(0.05, _float(aasset.get("duration"), 0.0))
            video_asset_id = str(video.get("assetId") or "")

        vpath, _ = self.asset_path(project_id, video_asset_id)
        apath, _ = self.asset_path(project_id, str(spec.assetId))
        pontos = audio_sync_points(
            str(getattr(self, "ffmpeg", "ffmpeg")),
            [vpath, apath],
            seconds=MAX_SECONDS,
        )
        deslocamento = round(float(pontos[1]) - float(pontos[0]), 6)
        inicio = max(0.0, float(inicio_video) - deslocamento)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = self._normalize_clip(
                project,
                {
                    "clipId": uuid.uuid4().hex,
                    "track": "voice",
                    "assetId": str(spec.assetId),
                    "sourceStart": 0.0,
                    "sourceEnd": round(duracao_audio, 6),
                    "timelineStart": round(inicio, 6),
                    "duration": round(duracao_audio, 6),
                    "order": 0,
                    "label": "Áudio externo",
                    "createdAt": _now_iso(),
                    "audioLinked": False,
                },
            )
            project.setdefault("clips", []).append(clip)
            saved = self._save_project(project)
        return {
            "project": self._decorate_project(saved),
            "clipId": str(clip.get("clipId") or ""),
            "offset": deslocamento,
        }

    def detect_asset_flash_frames(
        self, project_id: str, asset_id: str, min_duration: float = 0.02,
        max_duration: float = 0.20, pixel_threshold: float = 0.90,
    ) -> Dict[str, Any]:
        """Item 350: quadros claros (flash) muito curtos no video."""
        from .scene_detect import flash_filter, parse_flashdetect

        info = self._detect_video_events(
            project_id, asset_id,
            flash_filter(min_duration, pixel_threshold), parse_flashdetect,
            "flashFrames",
        )
        flashes = [
            item
            for item in info["flashFrames"]
            if item["end"] - item["start"] <= float(max_duration) + 1e-6
        ]
        return {
            "assetId": asset_id,
            "flashFrames": flashes,
            "count": len(flashes),
        }

    def detect_asset_dropped_frames(
        self, project_id: str, asset_id: str, tolerance: float = 1.5
    ) -> Dict[str, Any]:
        """Item 347: buracos entre os timestamps dos quadros (FFprobe)."""
        from .scene_detect import parse_frame_times

        path, asset = self.asset_path(project_id, asset_id)
        if str(asset.get("kind") or "") != "video":
            raise EditorSuiteError("VIDEO_REQUIRED", "Precisa de um video.", 415)
        fps = _float(asset.get("fps"), 0.0)
        cmd = [
            self.ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "csv=p=0",
            str(path),
        ]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=1200,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise EditorSuiteError(
                "MEDIA_QC_FAILED", f"FFprobe falhou: {exc}", 500
            ) from exc
        if proc.returncode != 0:
            raise EditorSuiteError(
                "MEDIA_QC_FAILED",
                "Nao foi possivel ler os quadros do video.",
                422,
                {"stderr": (proc.stderr or "")[-500:]},
            )
        buracos = parse_frame_times(proc.stdout, fps, tolerance)
        return {
            "assetId": asset_id,
            "fps": fps,
            "droppedFrames": buracos,
            "count": len(buracos),
        }

    def add_scene_cuts(
        self,
        project_id: str,
        asset_id: str,
        clip_id: str,
        threshold: float = 0.35,
    ) -> Dict[str, Any]:
        """Item 21: divide o clipe nos cortes de cena detectados no asset."""
        from .render_graph import normalize_speed as _norm_speed

        info = self.detect_asset_scenes(project_id, asset_id, threshold)
        cenas = [float(item["time"]) for item in info.get("scenes") or []]
        if not cenas:
            return {"cuts": 0, "clips": 0, "revision": 0}
        with self.lock:
            project = self._load_project(project_id)
            clip = next(
                (c for c in project.get("clips", []) if c.get("clipId") == clip_id),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            speed = _norm_speed(clip.get("speed"))
            ss = _float(clip.get("sourceStart"), 0.0)
            se = _float(clip.get("sourceEnd"), ss + _float(clip.get("duration"), 0.0))
            t0 = _float(clip.get("timelineStart"), 0.0)
            pontos = sorted(
                {
                    round(t0 + (cena - ss) / speed, 6)
                    for cena in cenas
                    if ss + 0.04 < cena < se - 0.04
                }
            )
        cortes = 0
        restante = clip_id
        for ponto in pontos:
            atual = self.get_project(project_id)["clips"]
            alvo = next((c for c in atual if c.get("clipId") == restante), None)
            if alvo is None:
                break
            inicio = _float(alvo.get("timelineStart"), 0.0)
            duracao = _float(alvo.get("duration"), 0.0) / max(
                0.1, _norm_speed(alvo.get("speed"))
            )
            if not (inicio + 0.04 < ponto < inicio + duracao - 0.04):
                continue
            revisao = int(self.get_project(project_id)["revision"])
            resultado = self.split_clip(
                project_id,
                restante,
                ClipSplit(expectedRevision=revisao, atSeconds=ponto),
            )
            cortes += 1
            cauda = next(
                (
                    c
                    for c in resultado["clips"]
                    if abs(_float(c.get("timelineStart"), 0.0) - ponto) < 0.02
                    and c.get("clipId") != restante
                ),
                None,
            )
            if cauda is None:
                break
            restante = str(cauda["clipId"])
        final = self.get_project(project_id)
        return {
            "cuts": cortes,
            "clips": len(
                [c for c in final["clips"] if c.get("track") == "video"]
            ),
            "revision": final["revision"],
        }

    def create_tracked_callout(
        self,
        project_id: str,
        asset_id: str,
        roi: list,
        text: str,
        mode: str = "callout",
        replacement_asset_id: str = "",
    ) -> Dict[str, Any]:
        """Scene Text (FASE 22 + item 35): tracking real + texto queimado.

        `roi` = [x, y, w, h] em pixels do video. `mode` escolhe um dos seis
        modos de `engines/scene_text/modes.py`; `callout` e `tracked_card`
        seguem pelo renderizador da FASE 22, os outros quatro pelo motor do
        item 35 (`surface_text`/`screen_replacement` deformam a placa no
        quadrilatero rastreado, `screen_replacement` usa
        `replacement_asset_id` no lugar da placa de texto).

        Gera NOVO asset de video (source scene_text) com a trajetoria
        embutida nos metadados. Pesado: chamar fora da UI thread.
        """
        import sys as _sys

        engines = Path(__file__).resolve().parent.parent.parent / "engines"
        if str(engines.parent) not in _sys.path:
            _sys.path.insert(0, str(engines.parent))
        from engines.scene_text.modes import (
            MODES_COM_PLACA,
            normalize_mode,
            render_scene_text,
        )
        from engines.scene_text.overlay import render_tracked_callout
        from engines.scene_text.planar import track_planar

        if not isinstance(roi, (list, tuple)) or len(roi) != 4:
            raise EditorSuiteError("INVALID_ROI", "ROI = [x, y, w, h] em pixels.", 422)
        label = str(text or "").strip()[:80]
        # `screen_replacement` troca a placa de texto por uma imagem: o
        # texto vira opcional nesse modo.
        modo = normalize_mode(mode) or "callout"
        if not label and modo not in MODES_COM_PLACA:
            raise EditorSuiteError("INVALID_TEXT", "Informe o texto do callout.", 422)
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            if asset.get("kind") != "video":
                raise EditorSuiteError("VIDEO_REQUIRED", "Tracking exige video.", 415)
            project_dir = self._project_dir(project_id)
            source = (project_dir / str(asset.get("relativePath") or "")).resolve(strict=True)
            troca = None
            if modo == "screen_replacement":
                alvo = str(replacement_asset_id or "").strip()
                if not alvo:
                    raise EditorSuiteError(
                        "INVALID_REPLACEMENT",
                        "Troca de tela precisa de replacementAssetId.",
                        422,
                    )
                troca = (
                    project_dir
                    / str(self._asset(project, alvo).get("relativePath") or "")
                ).resolve(strict=True)
        try:
            track = track_planar(
                self.ffmpeg,
                source,
                (float(roi[0]), float(roi[1]), float(roi[2]), float(roi[3])),
            )
        except (ValueError, RuntimeError) as exc:
            raise EditorSuiteError("TRACKING_FAILED", str(exc)[:300], 422) from exc
        valid = [p for p in track if p.get("x") is not None]
        if len(valid) < 2:
            raise EditorSuiteError(
                "TRACKING_LOST", "Tracking perdido: escolha regiao com textura.", 422
            )
        callout_id = uuid.uuid4().hex
        target = (project_dir / "media" / f"{callout_id}_scenetext.mp4").resolve()
        if project_dir not in target.parents:
            raise EditorSuiteError("INVALID_MEDIA_PATH", "Destino invalido.", 400)
        try:
            if modo in MODES_COM_PLACA or modo == "object_text" or modo == "spatial_text":
                render_scene_text(
                    self.ffmpeg,
                    source,
                    track,
                    label,
                    target,
                    mode=modo,
                    replacement=troca,
                    ffprobe=self.ffprobe,
                )
            else:
                render_tracked_callout(self.ffmpeg, source, track, label, target)
            probe = self._probe(target)
        except (ValueError, RuntimeError) as exc:
            raise EditorSuiteError("SCENETEXT_FAILED", str(exc)[:300], 422) from exc
        entry = {
            "assetId": callout_id,
            "name": f"callout {label[:24]}.mp4",
            "kind": "video",
            "relativePath": target.relative_to(project_dir).as_posix(),
            "mediaType": "video/mp4",
            "size": target.stat().st_size,
            "duration": probe["duration"],
            "width": probe["width"],
            "height": probe["height"],
            "fps": probe["fps"],
            "frames": probe["frames"],
            "hasAudio": probe["hasAudio"],
            "audioStreams": probe.get("audioStreams", []),
            "createdAt": _now_iso(),
            "source": "scene_text",
            "scene_text": {
                "roi": [float(v) for v in roi],
                "text": label,
                "track": track,
                "mode": modo,
                "replacementAssetId": str(replacement_asset_id or ""),
            },
        }
        with self.lock:
            project = self._load_project(project_id)
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item["assetId"] == callout_id
            )


def _raise_if_import_cancelled(cancel_event: Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise EditorSuiteError(
            "IMPORT_CANCELLED", "Importacao cancelada pelo usuario.", 409
        )


def _copy_local_file(
    origin: Path,
    target: Path,
    *,
    progress_callback: Callable[[int, int], None] | None = None,
    cancel_event: Event | None = None,
) -> int:
    """Copia local sem limite de tamanho, usando apenas blocos de 1 MiB.

    Via arquivo temporario + `os.replace`: import interrompido nunca deixa
    meia copia com o nome final dentro de `media/`.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    required = origin.stat().st_size
    available = shutil.disk_usage(target.parent).free
    if required > available:
        raise EditorSuiteError(
            "INSUFFICIENT_DISK_SPACE",
            f"Espaco insuficiente para importar: o arquivo precisa de "
            f"{required / 1024**3:.2f} GiB e o disco do projeto tem "
            f"{available / 1024**3:.2f} GiB livres.",
            507,
        )
    temp = target.with_name(f".{uuid.uuid4().hex[:16]}.import")
    total = 0
    last_progress_at = time.monotonic()
    last_reported_total = 0
    try:
        _raise_if_import_cancelled(cancel_event)
        if progress_callback is not None:
            progress_callback(0, required)
        with origin.open("rb") as src, temp.open("xb") as dst:
            while True:
                _raise_if_import_cancelled(cancel_event)
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                dst.write(chunk)
                now = time.monotonic()
                if progress_callback is not None and (
                    last_reported_total == 0
                    or total >= required
                    or now - last_progress_at >= 0.25
                ):
                    progress_callback(total, required)
                    last_progress_at = now
                    last_reported_total = total
            if progress_callback is not None and total != last_reported_total:
                progress_callback(total, required)
            dst.flush()
            os.fsync(dst.fileno())
        _raise_if_import_cancelled(cancel_event)
        os.replace(temp, target)
    except OSError as exc:
        # Outro processo pode consumir o espaco depois da verificacao inicial.
        if exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) == 112:
            raise EditorSuiteError(
                "INSUFFICIENT_DISK_SPACE",
                "O disco ficou sem espaco durante a importacao. "
                "Libere espaco no disco do projeto e tente novamente.",
                507,
            ) from exc
        raise
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
    return total
