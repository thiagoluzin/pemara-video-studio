"""Ferramentas de midia (itens 252/253/255/256/257): copiar e transcodificar.

`copy_asset` duplica o ARQUIVO do asset como um novo asset (a copia usa o
mesmo caminho relativo, sem tocar no original); com `makeProxy` gera tambem o
proxy do novo asset. `transcode_asset` re-codifica para H.264, H.265 ou
ProRes -- os codecs de entrega comuns (item 256) e profissionais (257) que o
FFmpeg do projeto tem.

Tudo no nucleo: revisao atomica, novo asset registrado como os imports.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Tuple

from .common import *  # noqa: F401,F403

__all__ = ["MediaToolsMixin"]

# codec -> (encoder, container, extra)
_TRANSCODE: Dict[str, Tuple[str, str, list]] = {
    "h264": ("libx264", "mp4", ["-preset", "medium"]),
    "h265": ("libx265", "mp4", ["-tag:v", "hvc1", "-preset", "medium"]),
    "prores": ("prores_ks", "mov", ["-profile:v", "3"]),
}

_TVBOX_HDR_SIDE_DATA = (
    "MASTERING_DISPLAY_METADATA",
    "CONTENT_LIGHT_LEVEL",
    "DYNAMIC_HDR_PLUS",
    "DOVI_RPU_BUFFER",
    "DOVI_METADATA",
    "DYNAMIC_HDR_VIVID",
    "AMBIENT_VIEWING_ENVIRONMENT",
)


def _tvbox_safe_stem(name: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", Path(name).stem).strip(" .")
    return (stem or "video")[:150]


class MediaToolsMixin:
    def _asset_source_path(self, project_id: str, asset_id: str) -> Tuple[Path, Dict[str, Any]]:
        project = self._load_project(project_id)
        asset = self._asset(project, asset_id)
        rel = str(asset.get("relativePath") or "")
        if not rel:
            raise EditorSuiteError("ASSET_NOT_FOUND", "Midia sem arquivo.", 404)
        caminho = (self._project_dir(project_id) / rel).resolve(strict=True)
        return caminho, asset

    def import_image_sequence(
        self, project_id: str, spec: ImageSequenceImport
    ) -> Dict[str, Any]:
        """Item 258: encode uma sequencia de PNG/JPEG/TIFF/EXR em video."""
        from pathlib import Path as _Path

        pasta = _Path(spec.folder).expanduser()
        if not pasta.is_dir():
            raise EditorSuiteError("FOLDER_NOT_FOUND", "Pasta nao encontrada.", 404)
        entrada = pasta / spec.pattern
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            novo_id = uuid.uuid4().hex
            destino = self._project_dir(project_id) / "media" / f"{novo_id}.mp4"
            destino.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-framerate", f"{float(spec.fps):.3f}",
                "-i", str(entrada),
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(destino),
            ]
            try:
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=3600,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise EditorSuiteError(
                    "IMAGE_SEQUENCE_FAILED", f"FFmpeg falhou: {exc}", 500
                ) from exc
            if proc.returncode != 0 or not destino.is_file():
                raise EditorSuiteError(
                    "IMAGE_SEQUENCE_FAILED",
                    "Nao foi possivel importar a sequencia de imagens.",
                    422,
                    {"stderr": (proc.stderr or "")[-500:]},
                )
            probe = self._probe(destino)
            entry = {
                "assetId": novo_id,
                "name": str(spec.name)[:120],
                "kind": "video",
                "relativePath": destino.relative_to(self._project_dir(project_id)).as_posix(),
                "size": destino.stat().st_size,
                "duration": probe["duration"],
                "width": probe["width"],
                "height": probe["height"],
                "fps": probe["fps"],
                "frames": probe["frames"],
                "hasAudio": False,
                "videoCodec": probe["videoCodec"],
                "createdAt": _now_iso(),
                "source": "image-sequence",
            }
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
        return {
            "asset": next(a for a in saved.get("assets", []) if a.get("assetId") == novo_id),
            "revision": saved.get("revision"),
        }

    def batch_assets(
        self, project_id: str, spec: BatchAssets
    ) -> Dict[str, Any]:
        """Item 383: copia/proxy/transcodifica varios assets numa chamada.

        A revisao e lida A CADA item: cada operacao grava o projeto e
        incrementa a revisao, entao uma revisao unica daria conflito no
        segundo asset. Um item que falha nao cancela os outros.
        """
        resultados: list = []
        erros: list = []
        for asset_id in spec.assetIds:
            revisao = int(self.get_project(project_id).get("revision") or 0)
            try:
                if spec.operation == "transcode":
                    info = self.transcode_asset(
                        project_id,
                        str(asset_id),
                        TranscodeSpec(expectedRevision=revisao, codec=spec.codec),
                    )
                elif spec.operation == "proxy":
                    info = {
                        "assetId": str(asset_id),
                        **self.create_proxy(project_id, str(asset_id), spec.proxyPreset),
                    }
                else:
                    info = self.copy_asset(
                        project_id,
                        str(asset_id),
                        CopyAsset(
                            expectedRevision=revisao,
                            makeProxy=spec.makeProxy,
                            proxyPreset=spec.proxyPreset,
                        ),
                    )
                resultados.append({"assetId": str(asset_id), "result": info})
            except EditorSuiteError as exc:
                erros.append({"assetId": str(asset_id), "code": exc.code})
        return {
            "ok": True,
            "operation": spec.operation,
            "results": resultados,
            "errors": erros,
            "count": len(resultados),
        }

    def copy_asset(
        self, project_id: str, asset_id: str, spec: CopyAsset
    ) -> Dict[str, Any]:
        """Item 252/255: duplica o arquivo do asset (opcionalmente com proxy)."""
        origem, asset = self._asset_source_path(project_id, asset_id)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            novo_id = uuid.uuid4().hex
            destino = self._project_dir(project_id) / "media" / f"{novo_id}{origem.suffix}"
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origem, destino)
            entry = {
                chave: valor
                for chave, valor in asset.items()
                if chave
                not in (
                    "assetId",
                    "url",
                    "proxyPath",
                    "proxyPreset",
                    "proxyUpdatedAt",
                    "createdAt",
                    "source",
                    "sourceAssetId",
                )
            }
            entry.update(
                {
                    "assetId": novo_id,
                    "name": f"{str(asset.get('name') or 'midia')} (copia)",
                    "relativePath": destino.relative_to(self._project_dir(project_id)).as_posix(),
                    "size": destino.stat().st_size,
                    "createdAt": _now_iso(),
                    "source": "copy",
                    "sourceAssetId": asset_id,
                }
            )
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
        proxy_info: Dict[str, Any] = {}
        if spec.makeProxy and str(entry.get("kind") or "") == "video":
            proxy_info = self.create_proxy(project_id, novo_id, spec.proxyPreset)
        atualizado = next(a for a in saved.get("assets", []) if a.get("assetId") == novo_id)
        return {
            "asset": atualizado,
            "sourceAssetId": asset_id,
            "proxy": bool(proxy_info),
            "revision": saved.get("revision"),
        }

    def transcode_asset(
        self, project_id: str, asset_id: str, spec: TranscodeSpec
    ) -> Dict[str, Any]:
        """Itens 253/256/257: re-codifica o asset para outro codec."""
        codec_info = _TRANSCODE.get(str(spec.codec))
        if codec_info is None:
            raise EditorSuiteError(
                "UNSUPPORTED_CODEC", "Codec de destino desconhecido.", 422, spec.codec
            )
        encoder, container, extra = codec_info
        origem, asset = self._asset_source_path(project_id, asset_id)
        if not self._ffmpeg_has_encoder(encoder):
            raise EditorSuiteError(
                "UNSUPPORTED_CODEC",
                f"Este FFmpeg nao tem o encoder {encoder}.",
                422,
            )
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            novo_id = uuid.uuid4().hex
            destino = self._project_dir(project_id) / "media" / f"{novo_id}.{container}"
            crf = int(spec.crf) if spec.crf is not None else (20 if spec.codec != "h265" else 24)
            cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem)]
            cmd += ["-c:v", encoder, *extra]
            if spec.codec != "prores":
                cmd += ["-crf", str(crf)]
            if asset.get("hasAudio"):
                cmd += ["-c:a", "aac", "-b:a", "192k"]
            else:
                cmd += ["-an"]
            cmd.append(str(destino))
            try:
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=3600,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise EditorSuiteError(
                    "TRANSCODE_FAILED", f"FFmpeg falhou: {exc}", 500
                ) from exc
            if proc.returncode != 0 or not destino.is_file():
                raise EditorSuiteError(
                    "TRANSCODE_FAILED",
                    "Nao foi possivel transcodificar a midia.",
                    422,
                    {"stderr": (proc.stderr or "")[-500:]},
                )
            probe = self._probe(destino)
            entry = {
                "assetId": novo_id,
                "name": f"{str(asset.get('name') or 'midia')} [{spec.codec}]",
                "kind": "video" if probe["hasVideo"] else "audio",
                "relativePath": destino.relative_to(self._project_dir(project_id)).as_posix(),
                "size": destino.stat().st_size,
                "duration": probe["duration"],
                "width": probe["width"],
                "height": probe["height"],
                "fps": probe["fps"],
                "frames": probe["frames"],
                "hasAudio": probe["hasAudio"],
                "videoCodec": probe["videoCodec"],
                "audioCodec": probe["audioCodec"],
                "createdAt": _now_iso(),
                "source": "transcode",
                "sourceAssetId": asset_id,
            }
            project.setdefault("assets", []).append(entry)
            saved = self._save_project(project)
        return {
            "asset": next(a for a in saved.get("assets", []) if a.get("assetId") == novo_id),
            "sourceAssetId": asset_id,
            "codec": spec.codec,
            "revision": saved.get("revision"),
        }

    def start_tvbox_conversion_queue(
        self,
        project_id: str,
        asset_ids: list[str],
        output_dir: str,
    ) -> Dict[str, Any]:
        """Enfileira vídeos para exportação 480p, processando um por vez.

        Cada MP4 só aparece com seu nome final depois de FFprobe e da
        decodificação integral passarem. Os assets de origem não são movidos,
        alterados nem removidos.
        """
        ids = list(dict.fromkeys(str(asset_id).strip() for asset_id in asset_ids if str(asset_id).strip()))
        if not ids or len(ids) > 100:
            raise EditorSuiteError("INVALID_CONVERSION_QUEUE", "Selecione de 1 a 100 vídeos.", 422)
        folder = Path(str(output_dir or "")).expanduser()
        if not folder.is_dir():
            raise EditorSuiteError("OUTPUT_FOLDER_NOT_FOUND", "Escolha uma pasta de destino existente.", 404)
        folder = folder.resolve(strict=True)
        if shutil.disk_usage(folder).free < 512 * 1024 * 1024:
            raise EditorSuiteError(
                "LOW_DISK_SPACE", "Há menos de 512 MB livres na pasta de destino.", 507
            )

        entries: list[dict[str, Any]] = []
        reserved: set[str] = set()
        with self.lock:
            project = self._load_project(project_id)
            for asset_id in ids:
                asset = self._asset(project, asset_id)
                if asset.get("kind") != "video":
                    raise EditorSuiteError(
                        "NOT_A_VIDEO", f"{asset.get('name') or 'O item escolhido'} não é um vídeo.", 422
                    )
                source = self._asset_local_path(project, asset_id)
                stat = source.stat()
                stem = _tvbox_safe_stem(str(asset.get("name") or source.name))
                base = f"{stem}-854x480"
                candidate = folder / f"{base}.mp4"
                ordinal = 2
                while candidate.exists() or str(candidate).casefold() in reserved:
                    candidate = folder / f"{base} ({ordinal}).mp4"
                    ordinal += 1
                reserved.add(str(candidate).casefold())
                entries.append(
                    {
                        "assetId": asset_id,
                        "name": str(asset.get("name") or source.name),
                        "sourcePath": str(source),
                        "sourceBytes": int(stat.st_size),
                        "sourceMtimeNs": int(stat.st_mtime_ns),
                        "durationSeconds": float(asset.get("duration") or 0.0),
                        "outputPath": str(candidate),
                        "status": "queued",
                        "progress": 0,
                    }
                )

        self._cleanup_interrupted_tvbox_staging(project_id)
        with self.job_service.lock:
            active = [
                job for job in self.job_service.list(limit=10000)
                if job.get("kind") == "tvbox_conversion_queue"
                and job.get("status") in {"queued", "running", "canceling"}
            ]
            if active:
                raise EditorSuiteError(
                    "CONVERSION_QUEUE_ACTIVE", "Já existe uma fila TV Box em andamento.", 409
                )
            job = self.job_service.create(project_id, "tvbox_conversion_queue", "Fila TV Box aguardando.")
            queue = [dict(item) for item in entries]
            for index, item in enumerate(queue):
                item["stagingPath"] = str(folder / f".pvs-tvbox-{job['jobId']}-{index:03d}.partial.mp4")
            job = self.job_service.update(
                job["jobId"],
                outputDir=str(folder),
                conversionQueue=queue,
                conversionOutputs=[],
                conversionErrors=[],
                totalItems=len(queue),
                completedItems=0,
            )
        threading.Thread(
            target=self._tvbox_conversion_worker,
            args=(job["jobId"], queue, str(folder)),
            name=f"pvs-tvbox-queue-{job['jobId'][:8]}",
            daemon=True,
        ).start()
        return job

    def _cleanup_interrupted_tvbox_staging(self, project_id: str) -> None:
        """Remove only known partial files from terminal earlier conversion jobs."""
        for job in self.job_service.list(project_id, limit=10000):
            if job.get("kind") != "tvbox_conversion_queue" or job.get("status") not in {
                "interrupted", "failed", "canceled"
            }:
                continue
            folder = Path(str(job.get("outputDir") or ""))
            if not folder.is_dir():
                continue
            try:
                output_root = folder.resolve(strict=True)
            except OSError:
                continue
            expected_prefix = f".pvs-tvbox-{job.get('jobId')}-"
            for item in job.get("conversionQueue") or []:
                staging_text = str(item.get("stagingPath") or "")
                if not staging_text:
                    continue
                staging = Path(staging_text)
                try:
                    resolved = staging.resolve(strict=False)
                    if (
                        resolved.parent == output_root
                        and resolved.name.startswith(expected_prefix)
                        and resolved.name.endswith(".partial.mp4")
                    ):
                        resolved.unlink(missing_ok=True)
                except OSError:
                    continue

    @staticmethod
    def _tvbox_duration_tagged_fps(stream: Dict[str, Any]) -> float:
        value = str(stream.get("avg_frame_rate") or "30/1")
        try:
            numerator, denominator = value.split("/", 1)
            return float(numerator) / max(float(denominator), 1.0)
        except (TypeError, ValueError):
            return 30.0

    def _tvbox_probe(self, path: Path) -> Dict[str, Any]:
        proc = subprocess.run(
            [
                self.ffprobe, "-v", "error", "-show_streams", "-show_format",
                "-of", "json", str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0:
            raise EditorSuiteError("OUTPUT_PROBE_FAILED", "FFprobe não conseguiu validar o MP4.", 422)
        try:
            return json.loads(proc.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise EditorSuiteError("OUTPUT_PROBE_FAILED", "FFprobe retornou dados inválidos.", 422) from exc

    def _tvbox_filter_graph(self, video_stream: Dict[str, Any]) -> str:
        remove_hdr_metadata = ",".join(
            f"sidedata=mode=delete:type={kind}" for kind in _TVBOX_HDR_SIDE_DATA
        )
        transfer = str(video_stream.get("color_transfer") or "").lower()
        primaries = str(video_stream.get("color_primaries") or "").lower()
        matrix = str(video_stream.get("color_space") or "").lower()
        if transfer in {"smpte2084", "arib-std-b67"}:
            tone_map = "hdr_to_sdr"
        elif primaries == "bt2020" or matrix == "bt2020nc":
            tone_map = "wide_to_sdr"
        else:
            tone_map = ""
        if tone_map:
            from .grade_graph import build_grade_filters

            grade, _label = build_grade_filters(
                {"enabled": True, "toneMap": tone_map}, "0:v:0", "vtone"
            )
            chain = grade[0].replace(
                "[vtone]",
                ",scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
                "pad=854:480:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,setparams="
                "color_primaries=bt709:color_trc=bt709:colorspace=bt709,"
                f"{remove_hdr_metadata}[vout]",
            )
            return chain
        return (
            "[0:v:0]scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
            "pad=854:480:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p,setparams="
            "color_primaries=bt709:color_trc=bt709:colorspace=bt709,"
            f"{remove_hdr_metadata}[vout]"
        )

    @staticmethod
    def _tvbox_output_is_valid(
        source_info: Dict[str, Any], output_info: Dict[str, Any]
    ) -> tuple[bool, str]:
        streams = output_info.get("streams") or []
        video = next((item for item in streams if item.get("codec_type") == "video"), None)
        source_audio = [
            item for item in source_info.get("streams", []) if item.get("codec_type") == "audio"
        ]
        output_audio = [item for item in streams if item.get("codec_type") == "audio"]
        if not video:
            return False, "O arquivo final não tem faixa de vídeo."
        if (
            video.get("codec_name") != "h264"
            or video.get("profile") not in {"Baseline", "Constrained Baseline"}
            or int(video.get("width") or 0) != 854
            or int(video.get("height") or 0) != 480
            or video.get("pix_fmt") != "yuv420p"
            or video.get("color_transfer") != "bt709"
            or video.get("color_primaries") != "bt709"
            or video.get("color_space") != "bt709"
        ):
            return False, "O vídeo não corresponde ao perfil H.264 Baseline 854×480 SDR de 8 bits."
        leftover_hdr = {
            str(item.get("side_data_type") or "")
            for item in video.get("side_data_list") or []
        }.intersection(_TVBOX_HDR_SIDE_DATA)
        if leftover_hdr:
            return False, "A faixa SDR ainda contém metadados HDR ou Dolby Vision."
        fps = MediaToolsMixin._tvbox_duration_tagged_fps(video)
        if not 0 < fps <= 30.001:
            return False, "A taxa de quadros do vídeo excede 30 fps."
        if len(output_audio) != len(source_audio):
            return False, "O MP4 não preservou todas as faixas de áudio da origem."
        for index, (source_track, output_track) in enumerate(
            zip(source_audio, output_audio, strict=True)
        ):
            if (
                output_track.get("codec_name") != "aac"
                or output_track.get("profile") != "LC"
                or output_track.get("sample_rate") != "48000"
                or int(output_track.get("channels") or 0) != 2
            ):
                return False, f"A faixa de áudio {index + 1} não é AAC-LC estéreo de 48 kHz."
            source_language = str((source_track.get("tags") or {}).get("language") or "").strip()
            output_language = str((output_track.get("tags") or {}).get("language") or "").strip()
            if source_language and output_language.casefold() != source_language.casefold():
                return False, f"O idioma da faixa de áudio {index + 1} não foi preservado."
        source_duration = float((source_info.get("format") or {}).get("duration") or 0.0)
        output_duration = float((output_info.get("format") or {}).get("duration") or 0.0)
        if source_duration > 0 and abs(output_duration - source_duration) > 1.0:
            return False, "A duração do MP4 final difere mais de 1 s da mídia de origem."
        return True, ""

    def _tvbox_conversion_worker(self, job_id: str, queue: list[dict], output_dir: str) -> None:
        outputs: list[dict] = []
        errors: list[dict] = []
        entries = [dict(item) for item in queue]
        entered = self.job_service.enter_media(job_id)
        if not entered:
            return
        try:
            self.job_service.update(job_id, status="running", progress=0, message="Preparando a fila TV Box.")
            for index, item in enumerate(entries):
                if self.job_service.is_canceled(job_id):
                    item["status"] = "canceled"
                    continue
                source = Path(item["sourcePath"])
                staging = Path(item["stagingPath"])
                target = Path(item["outputPath"])
                try:
                    before = source.stat()
                    if (before.st_size, before.st_mtime_ns) != (
                        item["sourceBytes"], item["sourceMtimeNs"]
                    ):
                        raise EditorSuiteError("SOURCE_CHANGED", "A mídia de origem mudou antes da conversão.", 409)
                    source_info = self._tvbox_probe(source)
                    source_video = next(
                        (stream for stream in source_info.get("streams", []) if stream.get("codec_type") == "video"),
                        None,
                    )
                    source_audio = [
                        stream
                        for stream in source_info.get("streams", [])
                        if stream.get("codec_type") == "audio"
                    ]
                    if source_video is None:
                        raise EditorSuiteError("INVALID_MEDIA", "A mídia não contém vídeo.", 422)
                    graph = self._tvbox_filter_graph(source_video)
                    command = [
                        self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(source),
                        "-filter_complex", graph,
                        "-map", "[vout]",
                    ]
                    if source_audio:
                        command.extend(["-map", "0:a?"])
                    else:
                        command.append("-an")
                    command.extend(
                        [
                            "-c:v", "libx264", "-preset", "fast", "-crf", "25",
                            "-maxrate", "1200k", "-bufsize", "2400k",
                            "-profile:v", "baseline", "-level:v", "3.1", "-bf", "0", "-refs", "2",
                            "-pix_fmt", "yuv420p",
                        ]
                    )
                    if source_audio:
                        command.extend(
                            ["-c:a", "aac", "-profile:a", "aac_low", "-b:a", "128k", "-ac", "2", "-ar", "48000"]
                        )
                        for audio_index, source_track in enumerate(source_audio):
                            language = str((source_track.get("tags") or {}).get("language") or "").strip()
                            if language:
                                command.extend(
                                    [f"-metadata:s:a:{audio_index}", f"language={language}"]
                                )
                    command.extend(
                        [
                            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                            "-movflags", "+faststart", "-progress", "pipe:1", "-stats_period", "1",
                            "-nostats", str(staging),
                        ]
                    )
                    item["status"] = "running"
                    item["progress"] = 0
                    entries[index] = item
                    self.job_service.update(
                        job_id,
                        conversionQueue=entries,
                        message=f"Convertendo {index + 1}/{len(entries)}: {item['name']}",
                        progress=int(index * 90 / len(entries)),
                        currentItem=index + 1,
                        completedItems=len(outputs),
                    )
                    process = self.job_service.start_process(job_id, subprocess.Popen,
                        command,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        bufsize=1,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    duration = max(float(item.get("durationSeconds") or 0.0), 0.1)
                    last_update = 0.0
                    output_seconds = 0.0
                    tail: list[str] = []
                    try:
                        assert process.stdout is not None
                        for line in process.stdout:
                            line = line.strip()
                            if line:
                                tail.append(line)
                                del tail[:-30]
                            if line.startswith("out_time="):
                                try:
                                    hours, minutes, seconds = line.partition("=")[2].split(":")
                                    output_seconds = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
                                except (TypeError, ValueError):
                                    pass
                            if time.monotonic() - last_update >= 1.0:
                                item_progress = min(99, int(output_seconds * 100 / duration))
                                item["progress"] = item_progress
                                entries[index] = item
                                overall = int((index + item_progress / 100.0) * 90 / len(entries))
                                self.job_service.update(
                                    job_id,
                                    conversionQueue=entries,
                                    progress=overall,
                                    message=f"Convertendo {index + 1}/{len(entries)}: {item['name']} · {item_progress}%",
                                    currentItem=index + 1,
                                    completedItems=len(outputs),
                                )
                                last_update = time.monotonic()
                            if self.job_service.is_canceled(job_id):
                                process.terminate()
                                break
                        return_code = process.wait(timeout=30)
                    finally:
                        if process.poll() is None:
                            process.terminate()
                            try:
                                process.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                process.kill()
                                process.wait(timeout=5)
                        self.job_service.unregister_process(job_id)
                    if self.job_service.is_canceled(job_id):
                        staging.unlink(missing_ok=True)
                        item["status"] = "canceled"
                        entries[index] = item
                        continue
                    if return_code != 0 or not staging.is_file() or staging.stat().st_size <= 0:
                        raise EditorSuiteError(
                            "CONVERSION_FAILED",
                            "FFmpeg falhou ao converter este vídeo.",
                            422,
                            "\n".join(tail[-8:])[-1000:],
                        )
                    self.job_service.update(
                        job_id,
                        progress=min(96, int((index + 0.95) * 90 / len(entries)) + 6),
                        message=f"Verificando o arquivo {index + 1}/{len(entries)}: {item['name']}",
                    )
                    output_info = self._tvbox_probe(staging)
                    valid, validation_error = self._tvbox_output_is_valid(
                        source_info, output_info
                    )
                    if not valid:
                        raise EditorSuiteError("OUTPUT_VALIDATION_FAILED", validation_error, 422)
                    decode = self.job_service.start_process(job_id, subprocess.Popen,
                        [
                            self.ffmpeg, "-hide_banner", "-v", "error", "-xerror",
                            "-i", str(staging), "-f", "null", "-",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    decode_stderr = ""
                    deadline = time.monotonic() + max(600.0, duration * 0.5)
                    try:
                        while True:
                            try:
                                _stdout, decode_stderr = decode.communicate(timeout=1.0)
                                break
                            except subprocess.TimeoutExpired as exc:
                                if self.job_service.is_canceled(job_id):
                                    decode.terminate()
                                    _stdout, decode_stderr = decode.communicate(timeout=10.0)
                                    break
                                if time.monotonic() > deadline:
                                    decode.kill()
                                    _stdout, decode_stderr = decode.communicate(timeout=10.0)
                                    raise EditorSuiteError(
                                        "OUTPUT_DECODE_TIMEOUT",
                                        "A verificação do MP4 excedeu o limite de tempo.",
                                        408,
                                    ) from exc
                    finally:
                        if decode.poll() is None:
                            decode.terminate()
                            try:
                                decode.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                decode.kill()
                                decode.wait(timeout=5)
                        self.job_service.unregister_process(job_id)
                    if self.job_service.is_canceled(job_id):
                        staging.unlink(missing_ok=True)
                        item["status"] = "canceled"
                        entries[index] = item
                        continue
                    if decode.returncode != 0:
                        raise EditorSuiteError(
                            "OUTPUT_DECODE_FAILED", "A decodificação integral do MP4 falhou.", 422,
                            (decode_stderr or "")[-1000:],
                        )
                    after = source.stat()
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise EditorSuiteError("SOURCE_CHANGED", "A mídia de origem mudou durante a conversão.", 409)
                    if target.exists():
                        raise EditorSuiteError(
                            "OUTPUT_EXISTS", "O arquivo de destino foi criado por outra operação; nenhum arquivo foi sobrescrito.", 409
                        )
                    try:
                        os.link(staging, target)
                        staging.unlink()
                    except OSError as exc:
                        if target.exists():
                            raise EditorSuiteError(
                                "OUTPUT_EXISTS", "O arquivo de destino já existe.", 409
                            ) from exc
                        staging.rename(target)
                    item.update(
                        status="completed",
                        progress=100,
                        outputBytes=int(target.stat().st_size),
                        verified=True,
                    )
                    entries[index] = item
                    outputs.append(
                        {
                            "assetId": item["assetId"],
                            "name": item["name"],
                            "path": str(target),
                            "bytes": int(target.stat().st_size),
                            "verified": True,
                        }
                    )
                    self.job_service.update(
                        job_id,
                        conversionQueue=entries,
                        conversionOutputs=outputs,
                        conversionErrors=errors,
                        progress=int((index + 1) * 90 / len(entries)),
                        completedItems=len(outputs),
                        message=f"Concluído {len(outputs)}/{len(entries)}: {item['name']}",
                    )
                except Exception as exc:  # noqa: BLE001
                    staging.unlink(missing_ok=True)
                    item.update(status="failed", progress=100, error=str(exc)[:300])
                    entries[index] = item
                    errors.append({"assetId": item["assetId"], "name": item["name"], "error": str(exc)[:300]})
                    self.job_service.update(
                        job_id,
                        conversionQueue=entries,
                        conversionOutputs=outputs,
                        conversionErrors=errors,
                        completedItems=len(outputs),
                        message=f"Falha em {item['name']}; a fila continuará no próximo vídeo.",
                    )
            if self.job_service.is_canceled(job_id):
                for item in entries:
                    if item.get("status") == "queued":
                        item["status"] = "canceled"
                self.job_service.update(
                    job_id,
                    status="canceled",
                    progress=100,
                    conversionQueue=entries,
                    conversionOutputs=outputs,
                    conversionErrors=errors,
                    completedItems=len(outputs),
                    message=f"Fila cancelada; {len(outputs)} vídeo(s) já foram verificados.",
                )
            elif errors:
                self.job_service.update(
                    job_id,
                    status="failed",
                    progress=100,
                    conversionQueue=entries,
                    conversionOutputs=outputs,
                    conversionErrors=errors,
                    completedItems=len(outputs),
                    message=f"Fila finalizada: {len(outputs)} concluído(s), {len(errors)} com falha.",
                    error={"code": "CONVERSION_QUEUE_PARTIAL", "message": "Um ou mais vídeos falharam."},
                )
            else:
                self.job_service.update(
                    job_id,
                    status="completed",
                    progress=100,
                    conversionQueue=entries,
                    conversionOutputs=outputs,
                    conversionErrors=[],
                    completedItems=len(outputs),
                    message=f"Fila concluída: {len(outputs)} vídeo(s) verificados.",
                    result={"outputs": outputs, "errors": []},
                )
        except Exception as exc:  # noqa: BLE001
            staging_texts = [str(item.get("stagingPath") or "") for item in entries]
            for staging_text in staging_texts:
                if staging_text:
                    Path(staging_text).unlink(missing_ok=True)
            self.job_service.update(
                job_id,
                status="failed",
                progress=100,
                conversionQueue=entries,
                conversionOutputs=outputs,
                conversionErrors=errors,
                message=f"A fila TV Box falhou: {str(exc)[:250]}",
                error={"code": getattr(exc, "code", "CONVERSION_QUEUE_FAILED"), "message": str(exc)[:500]},
            )
        finally:
            self.job_service.media_slots.release()
            self._finalize_job(job_id)
