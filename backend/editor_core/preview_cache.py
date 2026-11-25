"""Cache de composição em trechos, reunidos em um único arquivo de reprodução.

Texto/legenda são locais; efeitos espaciais de vídeo usam intervalos somente
quando o grafo permite provar sua independência. O recorte acontece DEPOIS
do grafo completo, como no export.
Áudio intermediário PCM evita acumular o atraso de encoder AAC nas emendas.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import time
from fractions import Fraction
from pathlib import Path

from .common import EditorSuiteError, _atomic_json, _sha256_file
from .render_graph import to_output_time
from .cache_policy import budget_mib, cache_lock, segment_directory

CACHE_VERSION = 43  # Captured Program sources inherit render canvas and retain final mix history.
SEGMENT_SECONDS = 4
CACHE_BUDGET_BYTES = 2 * 1024**3


def probe_preview_clock(suite, path):
    """Cabecalho do MP4 pronto; executar no worker, nunca no thread da UI."""
    completed = subprocess.run([suite.ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=r_frame_rate,time_base,start_pts,nb_frames", "-of", "json", str(path)],
        check=True, capture_output=True, timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    stream = json.loads(completed.stdout)["streams"][0]
    rate, clock = Fraction(stream["r_frame_rate"]), Fraction(stream["time_base"])
    frames, origin = int(stream["nb_frames"]), int(stream["start_pts"])
    if rate <= 0 or clock <= 0 or frames <= 0 or origin != 0:
        raise ValueError("Relogio CFR da previa invalido ou origem diferente de zero.")
    return {"rate": str(rate), "timeBase": str(clock), "frames": frames, "originPts": origin}


class PreviewCanceled(Exception):
    pass


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def eligible(metadata, spec):
    fps = float(metadata.get("fps") or 0)
    color_pipeline = metadata.get("colorPipeline") or {}
    if color_pipeline.get("bitDepth", 8) > 8 or color_pipeline.get("version", 1) >= 3:
        return False
    # Regional files use a local clock. The full-sequence segment planner must
    # never populate/reuse intervals outside the explicit request.
    return (not spec.get("regionOnly") and bool(spec.get("segmentCache")) and spec.get("encoder", "cpu") == "cpu"
            and fps in (24, 25, 30, 50, 60, 120)
            and float(metadata.get("duration") or 0) >= SEGMENT_SECONDS * 2)


def _track_dependencies(tracks):
    """Defaults acrescentados pelo histórico não mudam a composição.

    Canonicaliza somente equivalências comprovadas no render, numa cópia.
    Campos desconhecidos e efeitos não vazios continuam invalidando o cache.
    A forma sem defaults preserva também as chaves de projetos antigos.
    """
    result = []
    for track in tracks or []:
        item = dict(track)
        # Sync Lock altera futuras edicoes, nunca pixels/audio da revisao atual.
        item.pop("syncLock", None)
        if item.get("blendMode") in (None, "", "normal"):
            item.pop("blendMode", None)
        if not item.get("effects"):
            item.pop("effects", None)
        result.append(item)
    return result


_SPATIAL_EFFECTS = frozenset({"brightness", "contrast", "saturation", "blur", "temperature", "vignette"})
_LOCAL_VIDEO_FIELDS = frozenset({"effects", "fillFrame"})


def _spatial_effects(effects):
    # Lista positiva: um efeito novo/temporal não ganha independência por
    # acidente. Mesmo efeitos desligados/desconhecidos usam o caminho global.
    return isinstance(effects, (list, tuple)) and all(
        isinstance(e, dict) and e.get("type") in _SPATIAL_EFFECTS for e in effects)


def _packet_grid_duration(probe, fps):
    """PTS de todos os pacotes provam a grade CFR; FPS médio não basta.

    H.264/HEVC com um pacote por quadro. Reordenação por B frames é normal;
    lacunas, timestamps repetidos, origem deslocada e codecs não auditados
    conservam a invalidação global.
    """
    try:
        stream, = probe["streams"]
        if stream["codec_name"] not in ("h264", "hevc"):
            return None
        tick = Fraction(stream["time_base"]) * Fraction(str(fps))
        packets = probe["packets"]
        points = sorted(int(p["pts"]) for p in packets)
        if not points or any(abs(float(pts * tick) - i) > .001 for i, pts in enumerate(points)):
            return None
        if any(abs(float(int(p["duration"]) * tick) - 1) > .001 for p in packets):
            return None
        return len(points) / fps
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None


def _source_grid_durations(suite, project, videos, fps):
    cache = getattr(suite, "_preview_frame_grid_cache", None)
    if cache is None:
        cache = suite._preview_frame_grid_cache = {}
    durations = {}
    deadline = time.monotonic() + 5  # Prova opcional nunca retém o job indefinidamente.
    for clip in videos:
        aid = clip["assetId"]
        if aid in durations:
            continue
        asset = next(a for a in project["assets"] if a["assetId"] == aid)
        if asset.get("kind") == "image":
            durations[aid] = math.inf
            continue
        path = suite._asset_local_path(project, aid)
        stat = path.stat()
        key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns, fps)
        if key not in cache:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {}
            try:
                result = subprocess.run(
                    [suite.ffprobe, "-v", "error", "-select_streams", "v:0", "-show_packets",
                     "-show_streams", "-show_entries", "stream=time_base,codec_name:packet=pts,duration",
                     "-of", "json", str(path)], capture_output=True, timeout=min(3, remaining),
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                value = (_packet_grid_duration(json.loads(result.stdout), fps)
                         if result.returncode == 0 and not result.stderr.strip() else None)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                value = None
            if len(cache) >= 128:
                cache.pop(next(iter(cache)))
            cache[key] = value
        if cache[key] is None:
            return {}
        durations[aid] = cache[key]
    return durations


def _local_video_spans(suite, project, metadata):
    """Prova estreita para efeitos espaciais/encaixe em uma faixa de vídeo.

    Transições, retiming, sobreposição na mesma faixa, FPS mistos, cortes
    fora do frame ou filtros não auditados conservam a invalidação global.
    Posição/trim/fonte/áudio continuam globais mesmo no caminho elegível.
    """
    if any(c.get("compositionGroupIds") for c in project.get("clips") or []):
        return {}  # Efeitos herdados podem misturar/retimar as contribuicoes.
    videos = suite._video_clips(project)
    fps = float(metadata["fps"])
    if not videos or fps <= 0 or not math.isfinite(fps):
        return {}
    if len({c.get("trackId", "video") for c in videos}) != 1:
        return {}
    if any(abs(float(a) - float(b)) > 1e-6 for a, b in metadata.get("timeMap") or []):
        return {}
    if any(not _spatial_effects(t.get("effects") or []) for t in project.get("tracks") or []):
        return {}
    assets = {a.get("assetId"): a for a in project.get("assets") or []}
    spans = {}
    previous_end = 0.0
    for clip in videos:
        asset = assets.get(clip.get("assetId"), {})
        cid = clip.get("clipId")
        if not cid or cid in spans or not asset:
            return {}
        if (clip.get("maskTracking") or clip.get("transitionIn") or clip.get("reverse") or clip.get("freeze")
                or clip.get("speedRamp") or float(clip.get("speed", 1) or 1) != 1
                or clip.get("timeInterpolation", "sampling") not in (None, "sampling")
                or not _spatial_effects(suite._stacked_clip_effects(project, clip))):
            return {}
        if asset.get("kind") != "image" and float(asset.get("fps") or 0) != fps:
            return {}
        start = float(clip.get("timelineStart") or 0)
        duration = float(clip.get("duration") or 0)
        source_start = float(clip.get("sourceStart") or 0)
        if (not all(math.isfinite(v) and v >= 0 for v in (start, duration, source_start))
                or duration < 1 / fps
                # O grafo escreve tempos com seis casas decimais. Não assumir
                # posição exata se essa escrita já desloca o corte do frame.
                or any(abs(round(v, 6) * fps - round(v * fps)) > 1e-6
                       for v in (start, duration, source_start))
                or start < previous_end - 1e-6 or (not spans and start != 0)):
            return {}
        previous_end = start + duration
        spans[cid] = (start, previous_end)
    source_durations = _source_grid_durations(suite, project, videos, fps)
    if not source_durations or any(
            float(c.get("sourceStart") or 0) + float(c["duration"])
            > source_durations[c["assetId"]] + 1e-6 for c in videos):
        return {}
    return spans


def _preview_input_seeks(suite, project, fps):
    """Pula prefixos descartados pelo trim, sem mudar o relógio do grafo.

    Só usa entrada local MP4/MKV com origem zero, vídeo H.264/HEVC CFR
    confirmado por ffprobe, áudio AAC-LC/E-AC-3 a 48 kHz e cortes alinhados ao
    FPS de saída. O áudio nunca recebe seek: quando presente, o render abre
    uma segunda entrada sem busca para preservar amostras e sincronização.
    Vídeo mantém um segundo de pré-roll antes do trim; formatos, relógios e
    filtros não comprovados continuam decodificando desde zero.
    """
    try:
        fps = float(fps)
    except (TypeError, ValueError, OverflowError):
        return {}
    if fps <= 0 or not math.isfinite(fps):
        return {}
    cache = getattr(suite, "_preview_seek_origin_cache", None)
    if cache is None:
        cache = suite._preview_seek_origin_cache = {}
    seeks = {}
    deadline = time.monotonic() + 3
    for clip in suite._video_clips(project):
        if clip.get("sequenceId") or clip.get("renderSpanId") or clip.get("compositionGroupIds"):
            continue  # Busca da filha pertence ao seu grafo, nao a uma entrada de arquivo.
        try:
            start = float(clip.get("timelineStart") or 0)
            duration = float(clip.get("duration") or 0)
            source_start = float(clip.get("sourceStart") or 0)
            clip_fps = float(clip.get("speed") or 1)
        except (TypeError, ValueError, OverflowError):
            continue
        seek = math.floor(source_start) - 1
        if (seek <= 0 or source_start <= 0 or duration <= 0
                or clip.get("maskTracking") or clip_fps != 1 or clip.get("transitionIn") or clip.get("reverse")
                or clip.get("freeze") or clip.get("speedRamp")
                or clip.get("timeInterpolation", "sampling") not in (None, "sampling")
                or not _spatial_effects(suite._stacked_clip_effects(project, clip))
                or any(abs(round(value, 6) * fps - round(value * fps)) > 1e-6
                       for value in (start, duration, source_start))):
            continue
        asset = suite._asset(project, clip["assetId"])
        if asset.get("kind") != "video":
            continue
        path = suite._asset_local_path(project, clip["assetId"])
        stat = path.stat()
        key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns)
        if key not in cache:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                result = subprocess.run(
                    [suite.ffprobe, "-v", "error", "-show_streams", "-show_format",
                     "-of", "json", str(path)], capture_output=True, timeout=remaining,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                probe = json.loads(result.stdout)
                streams = [s for s in probe["streams"]
                           if s.get("codec_type") in ("video", "audio")]
                videos = [s for s in streams if s.get("codec_type") == "video"]
                audios = [s for s in streams if s.get("codec_type") == "audio"]
                formats = set(probe["format"]["format_name"].split(","))
                clocks_match = all(
                    float(s["start_time"]) == 0 for s in streams
                )
                supported_audio = all(
                    s.get("sample_rate") == "48000"
                    and (s.get("codec_name") == "eac3"
                         or (s.get("codec_name") == "aac" and s.get("profile") == "LC"))
                    for s in audios
                )
                cfr_video = all(
                    s.get("codec_name") in ("h264", "hevc")
                    and Fraction(s["avg_frame_rate"]) > 0
                    and Fraction(s["avg_frame_rate"]) == Fraction(s["r_frame_rate"])
                    for s in videos
                )
                valid = (
                    result.returncode == 0
                    and not result.stderr.strip()
                    and bool(formats.intersection({"mp4", "matroska"}))
                    and float(probe["format"]["start_time"]) == 0
                    and bool(videos)
                    and len(videos) == 1
                    and clocks_match
                    and supported_audio
                    and cfr_video
                )
            except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError,
                    OverflowError, subprocess.TimeoutExpired):
                valid = False
            if len(cache) >= 128:
                cache.pop(next(iter(cache)))
            cache[key] = valid
        if cache[key]:
            seeks[clip["clipId"]] = float(seek)
    return seeks


def segment_plan(suite, project, spec, metadata):
    """Identidade sem revisão global: uma legenda local não invalida outros trechos.

Estrutura/mixagem, efeitos não auditados, transições, grade, fontes e
configuração entram em todos os hashes. Só os campos de vídeo explicitamente
provados por _local_video_spans são retirados da dependência global.
"""
    clips = project.get("clips") or []
    texts = [c for c in clips if c.get("track") in ("caption", "text") and not c.get("compositionGroupIds")]
    media = [c for c in clips if c.get("track") not in ("caption", "text") or c.get("compositionGroupIds")]
    try:
        local_spans = _local_video_spans(suite, project, metadata)
    except (TypeError, ValueError, OverflowError):
        # O render tolera vários defaults de projetos legados. Não tornar
        # essa tolerância uma falha só para tentar otimizar a identidade.
        local_spans = {}
    global_media = [{k: v for k, v in c.items()
                     if not (c.get("clipId") in local_spans and k in _LOCAL_VIDEO_FIELDS)}
                    for c in media]
    used = {c.get("assetId") for c in media if c.get("assetId")}
    from .composition_support import support_records
    used.update(c.get('assetId') for _gid,c in support_records(project) if c.get('assetId'))
    from .group_composition import sequence_dependencies
    nested = sequence_dependencies(project)
    for sequence in nested.values():
        used.update(c.get("assetId") for c in sequence.get("clips") or [] if c.get("assetId"))
        used.update(c.get('assetId') for _gid,c in support_records(sequence) if c.get('assetId'))
        sequence["tracks"] = _track_dependencies(sequence.get("tracks"))
    assets = []
    for asset in project.get("assets") or []:
        if asset.get("assetId") not in used:
            continue
        path = suite._asset_local_path(project, asset["assetId"])
        stat = path.stat()
        assets.append((asset, str(path.resolve()), stat.st_size, stat.st_mtime_ns))
    from text_overlay import default_font
    font = Path(default_font())
    font_stat = font.stat()
    from .grade_controls import lut_resource_state
    base = _digest({
        "lutResource":lut_resource_state(project),
        "version": CACHE_VERSION, "media": global_media, "assets": assets, "sequences": nested,
        "interpolationResources": spec.get('_interpolationResources'),
        "compositionGroups": project.get("compositionGroups") or [],
        "globals": {**{key: project.get(key) for key in
                       ("settings", "grade", "captionStyle", "timecode", "submixes")},
                    "tracks": _track_dependencies(project.get("tracks"))},
        "font": (str(font), font_stat.st_size, font_stat.st_mtime_ns),
        "divisor": spec.get("resolutionDivisor"), "encoder": spec.get("encoder", "cpu"),
        "highQualityPlayback": spec.get('highQualityPlayback', True),
        "geometry": [metadata[k] for k in ("width", "height", "fps")],
        "timeMap": metadata.get("timeMap"),
    })
    total = float(metadata["duration"])
    fps = float(metadata["fps"])
    points = metadata.get("timeMap") or []
    plan = []
    for index in range(math.ceil((total - 1e-6) / SEGMENT_SECONDS)):
        start = index * SEGMENT_SECONDS
        end = min(total, start + SEGMENT_SECONDS)
        local = []
        for clip in texts:
            begin = to_output_time(float(clip.get("timelineStart") or 0), points)
            finish = to_output_time(float(clip.get("timelineStart") or 0)
                                    + float(clip.get("duration") or 0), points)
            # Drawtext usa between() inclusivo. A margem de um frame inclui
            # a borda e o arredondamento dos timestamps do grafo.
            if begin < end + 1 / fps and finish >= start - 1 / fps:
                local.append(clip)
        visual = []
        for clip in media:
            span = local_spans.get(clip.get("clipId"))
            if span and span[0] < end + 1 / fps and span[1] >= start - 1 / fps:
                visual.append((clip["clipId"], {k: clip.get(k) for k in sorted(_LOCAL_VIDEO_FIELDS)}))
        key = _digest((base, start, end, visual, local))
        plan.append({"key": key, "base": base, "start": start, "end": end, "index": index,
                     "cleanKey": _digest((base, start, end, visual, [])),
                     "localVideo": bool(local_spans)})
    return plan


def _check(suite, job_id):
    if suite.job_service.is_canceled(job_id):
        raise PreviewCanceled()


def _run(suite, job_id, command, seconds, message, low, high):
    _check(suite, job_id)
    process = suite.start_process(job_id, subprocess.Popen,command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace",
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    tail = []
    progress = low
    suite._update_job(job_id, progress=low, message=message)
    try:
        for line in process.stdout:
            tail.append(line.strip())
            tail = tail[-100:]
            if line.startswith("out_time_us="):
                try:
                    elapsed = int(line.split("=", 1)[1]) / 1_000_000
                    value = min(high, low + int((high - low) * elapsed / max(seconds, .001)))
                except ValueError:
                    continue
                if value > progress:
                    progress = value
                    suite._update_job(job_id, progress=value, message=message)
            _check(suite, job_id)
        code = process.wait()
        _check(suite, job_id)
        if code:
            raise EditorSuiteError("PREVIEW_CACHE_FAILED", "Falha ao preparar trechos da prévia.",
                                   500, "\n".join(tail)[-4000:])
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        suite.unregister_process(job_id)


def cache_command(command, fps, output, *, split):
    """GOP fechado sem B frames, PCM alinhado a 4 s e timestamps sem perdas (NUT)."""
    cmd = list(command)
    from .group_composition import _graph_option
    graph_index = _graph_option(cmd) + 1
    scripted = cmd[graph_index-1] == '-filter_complex_script'
    graph = Path(cmd[graph_index]).read_text(encoding='utf-8') if scripted else cmd[graph_index]
    if "-c:a" in cmd:
        audio_map = [i + 1 for i, value in enumerate(cmd) if value == "-map"][1]
        label = cmd[audio_map]
        graph += (f";{label}aformat=sample_fmts=s16:sample_rates=48000:"
                  "channel_layouts=stereo,apad,asetnsamples=n=512:p=0[acache]")
        cmd[audio_map] = "[acache]"
        cmd[cmd.index("-c:a") + 1] = "pcm_s16le"
    if scripted or len(graph) > 8000:
        path = Path(output).parent / ('cache-'+hashlib.sha256(graph.encode()).hexdigest()[:16]+'.ffgraph')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(graph, encoding='utf-8')
        cmd[graph_index-1:graph_index+1] = ['-filter_complex_script', str(path)]
    else:
        cmd[graph_index] = graph
    for option in ("-b:a", "-movflags"):
        if option in cmd:
            i = cmd.index(option)
            del cmd[i:i + 2]
    # O -f final é o muxer de saída. Entradas de imagem podem ter outros -f.
    index = max(i for i, value in enumerate(cmd) if value == "-f")
    cmd[index + 1] = "segment" if split else "nut"
    extra = ["-bf", "0", "-g", str(int(fps) * SEGMENT_SECONDS),
             "-keyint_min", str(int(fps) * SEGMENT_SECONDS), "-sc_threshold", "0"]
    if split:
        extra += ["-segment_time", str(SEGMENT_SECONDS), "-reset_timestamps", "1",
                  "-segment_format", "nut", "-segment_time_delta", str(.5 / fps)]
    return cmd[:-1] + extra + [str(output)]


def _valid(path, key):
    try:
        data = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        return (data["key"] == key and path.stat().st_size == data["size"]
                and _sha256_file(path) == data["sha256"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _checked_digest(suite, job_id, path):
    """Verifica todos os bytes, permitindo cancelar durante a leitura."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while data := stream.read(1024 * 1024):
            _check(suite, job_id)
            digest.update(data)
    _check(suite, job_id)
    return digest.hexdigest()


def _reuse_composition(suite, job_id, directory, output, key, *, cache_field='compositionCache'):
    """Reutiliza somente MP4 publicado, íntegro e da mesma composição.

    O hard link mantém um nome próprio para a nova revisão, sem duplicar
    bytes. A remoção de uma revisão antiga não remove os dados da nova.
    Volumes sem suporte usam cópia; arquivos parciais nunca são candidatos.
    """
    for sidecar in directory.glob("preview-r*.json"):
        _check(suite, job_id)
        path = sidecar.with_suffix(".mp4")
        try:
            if path.resolve().parent != directory.resolve():
                continue
            previous = json.loads(sidecar.read_text(encoding="utf-8"))
            cached = previous.get(cache_field) or {}
            if cached.get("key") != key:
                continue
            before = path.stat()
            if before.st_size != cached.get("size") or not before.st_size:
                continue
            suite._update_job(job_id, progress=10, message="Conferindo prévia já composta…")
            if _checked_digest(suite, job_id, path) != cached.get("sha256"):
                continue
            after = path.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                continue
            _check(suite, job_id)
            try:
                os.link(path, output)
            except OSError:
                # Cópia em blocos também permite cancelar em volumes lentos.
                with path.open("rb") as source, output.open("xb") as target:
                    while data := source.read(1024 * 1024):
                        _check(suite, job_id)
                        target.write(data)
            _check(suite, job_id)
            return cached
        except (OSError, ValueError, AttributeError, TypeError):
            output.unlink(missing_ok=True)
            continue
    return None


def prune_segments(directory, protected=(), budget=CACHE_BUDGET_BYTES):
    """LRU limitado por espaço. Arquivos abertos/protegidos nunca causam falha de render."""
    protected = set(protected)
    entries = []
    for path in list(directory.glob("*.nut")) + list(directory.glob("*.m4a")):
        try:
            stat = path.stat()
            sidecar = path.with_suffix(".json")
            stamp = sidecar.stat().st_mtime if sidecar.is_file() else stat.st_mtime
            entries.append((stamp, path, stat.st_size))
        except OSError:
            continue
    total = sum(size for _, _, size in entries)
    for _, path, size in sorted(entries):
        if total <= budget:
            break
        if path.stem in protected:
            continue
        try:
            path.unlink(missing_ok=True)
            path.with_suffix(".json").unlink(missing_ok=True)
            total -= size
        except OSError:
            continue
    return total


def render_cached_preview(suite, project, spec, job_id, work_dir, output, metadata, command):
    with cache_lock(suite, project["projectId"]):
        _check(suite, job_id)
        if spec.get('_interpolationResources'):
            from .interpolation_cache import transactional_segments
            return transactional_segments(suite, project, spec, job_id, work_dir, output, metadata, command, _render_cached_preview)
        return _render_cached_preview(suite, project, spec, job_id, work_dir, output, metadata, command)


def _render_cached_preview(suite, project, spec, job_id, work_dir, output, metadata, command, *, cache_directory=None):
    plan = segment_plan(suite, project, spec, metadata)
    directory = cache_directory if cache_directory is not None else segment_directory(suite, project["projectId"])
    directory.mkdir(parents=True, exist_ok=True)
    composition_key = _digest([item["key"] for item in plan])
    if not spec.get("rebuildCache"):
        cached = _reuse_composition(suite, job_id, directory.parent, output, composition_key)
        if cached:
            budget = budget_mib(suite) * 1024**2
            metadata["compositionCache"] = cached
            metadata["segmentCache"] = {
                "total": len(plan), "reused": len(plan), "rendered": 0,
                "wholeReused": True, "audioReused": "-c:a" in command,
                "textFromCache": 0, "baseRendered": 0,
                "secondsPerSegment": SEGMENT_SECONDS,
                "dependencyMode": ("local-text-spatial-video" if plan[0]["localVideo"]
                                   else "conservative-media-local-text"),
                "budgetBytes": budget, "bytes": prune_segments(directory, budget=budget),
            }
            return
    for item in plan:
        item["path"] = directory / (item["key"] + ".nut")
        _check(suite, job_id)
        item["cached"] = not spec.get("rebuildCache") and _valid(item["path"], item["key"])
    missing = [item for item in plan if not item["cached"]]
    reused = len(plan) - len(missing)
    fps = float(metadata["fps"])
    duration = float(metadata["duration"])
    has_audio = "-c:a" in command
    audio_key = plan[0]["base"]
    audio_path = directory / ("audio-" + audio_key + ".m4a")
    reuse_audio = (has_audio and not spec.get("rebuildCache")
                   and _valid(audio_path, audio_key))
    text_from_cache = 0
    base_rendered = 0
    layer_text = (spec.get("resolutionDivisor") == 1 and not any(
        c.get("compositionGroupIds") and c.get("track") in ("caption", "text")
        for c in project.get("clips") or []))
    clean_project = {**project, "clips": [c for c in project.get("clips", [])
                                        if c.get("track") not in ("caption", "text")]}

    def clean_item(item):
        return {**item, "key": item["cleanKey"],
                "path": directory / (item["cleanKey"] + ".nut")}

    def publish(item, staged):
        if not staged.is_file() or not staged.stat().st_size:
            raise EditorSuiteError("PREVIEW_CACHE_FAILED", "Trecho de prévia incompleto.")
        digest = _sha256_file(staged)
        with suite.lock:
            _check(suite, job_id)
            os.replace(staged, item["path"])
            _atomic_json(item["path"].with_suffix(".json"), {
                "key": item["key"], "size": item["path"].stat().st_size,
                "sha256": digest, "start": item["start"], "end": item["end"],
                "createdAt": time.time(),
            })

    pending = missing
    all_bases_cached = (layer_text and len(missing) == len(plan)
                        and not spec.get("rebuildCache")
                        and all(_valid(clean_item(i)["path"], i["cleanKey"]) for i in plan))
    cold_start = len(missing) == len(plan) and not all_bases_cached
    cold_bases = layer_text and cold_start
    input_seeks = _preview_input_seeks(suite, project, fps) if missing else {}
    if cold_start:
        # Cache frio: UMA passagem pelo grafo, não N renders do mesmo prefixo.
        pattern = work_dir / "cache-%06d.nut"
        if layer_text or input_seeks:
            # Guarda também a composição sem texto. Alterações futuras não
            # precisam repetir o prefixo só porque já havia legenda ao abrir.
            command, _ = suite._render_command(
                clean_project if layer_text else project, pattern, profile="preview", encoder="cpu", work_dir=work_dir,
                preview=True, spec=spec, preview_input_seeks=input_seeks, canvas_duration=duration)
        cold_command = cache_command(command, fps, pattern, split=True)
        _run(suite, job_id, cold_command, duration, "Preparando cache por trechos…", 5, 65 if layer_text else 85)
        for item in plan:
            publish(clean_item(item) if layer_text else item,
                    work_dir / f"cache-{item['index']:06d}.nut")
        base_rendered = len(plan) if layer_text else 0
        pending = [i for i in missing if layer_text and i["key"] != i["cleanKey"]]
    if pending:
        # Vizinhos são uma passagem só: uma legenda sobre a fronteira de
        # dois trechos não deve decodificar o mesmo prefixo duas vezes.
        groups = []
        for item in pending:
            if groups and item["index"] == groups[-1][-1]["index"] + 1:
                groups[-1].append(item)
            else:
                groups.append([item])
        finished = 0
        for number, group in enumerate(groups):
            split = len(group) > 1
            staged = work_dir / (f"updated-{number}-%06d.nut" if split else f"updated-{number}.nut")
            window = (group[0]["start"], group[-1]["end"])
            clean_paths = [directory / (item["cleanKey"] + ".nut") for item in group]
            # Só resolução total: compor texto depois de reduzir mudaria fonte,
            # stroke e margens. Ausência/corrupção/forçar atualização usa o grafo.
            clean_available = (layer_text
                               and all(_valid(path, item["cleanKey"])
                                       for path, item in zip(clean_paths, group, strict=True)))
            cached_base = clean_available and not cold_bases
            if layer_text and not clean_available:
                # Migração de cache antigo ou base podada/corrompida: uma
                # passagem sem texto reconstrói a base, reutilizável depois.
                base_pattern = work_dir / (f"base-{number}-%06d.nut" if split else f"base-{number}.nut")
                base_cmd, seconds = suite._render_command(
                    clean_project, base_pattern, profile="preview", encoder="cpu", work_dir=work_dir,
                    preview=True, spec=spec, output_window=window, preview_input_seeks=input_seeks,
                    canvas_duration=duration)
                _run(suite, job_id, cache_command(base_cmd, fps, base_pattern, split=split), seconds,
                     "Preparando composição reutilizável do trecho…", 5, 65)
                for index, item in enumerate(group):
                    publish(clean_item(item), work_dir / f"base-{number}-{index:06d}.nut" if split else base_pattern)
                base_rendered += len(group)
                clean_available = True
            if clean_available and all(i["key"] == i["cleanKey"] for i in group):
                finished += len(group)
                continue
            if clean_available:
                listing = work_dir / f"clean-{number}.ffconcat"
                rows = ["ffconcat version 1.0"]
                for path, item in zip(clean_paths, group, strict=True):
                    escaped = path.resolve().as_posix().replace("'", "'\\''")
                    rows += [f"file '{escaped}'", f"duration {item['end'] - item['start']:.9f}"]
                    os.utime(path.with_suffix(".json"), None)
                listing.write_text("\n".join(rows) + "\n", encoding="utf-8")
                cmd, seconds = suite._cached_text_command(
                    project, spec, listing, staged, window, metadata, work_dir, has_audio=has_audio)
                if cached_base:
                    text_from_cache += sum(i["key"] != i["cleanKey"] for i in group)
            else:
                cmd, seconds = suite._render_command(
                    project, staged, profile="preview", encoder="cpu", work_dir=work_dir,
                    preview=True, spec=spec, output_window=window, preview_input_seeks=input_seeks)
            cmd = cache_command(cmd, fps, staged, split=split)
            _run(suite, job_id, cmd, seconds,
                 f"Reutilizando {reused}/{len(plan)} trechos; atualizando {finished + 1}–{finished + len(group)}/{len(missing)}…",
                 65 + int(20 * finished / len(pending)), 65 + int(20 * (finished + len(group)) / len(pending)))
            for index, item in enumerate(group):
                # Nunca substituir a base sem texto por uma recodificação:
                # isso acumularia perdas ao editar repetidamente.
                if not layer_text or item["key"] != item["cleanKey"]:
                    publish(item, work_dir / f"updated-{number}-{index:06d}.nut" if split else staged)
            finished += len(group)
    _check(suite, job_id)
    # Manifesto só contém nomes gerados dentro do diretório de cache. A
    # duração explícita evita somar arredondamentos de contêiner nas emendas.
    listing = work_dir / "cache.ffconcat"
    rows = ["ffconcat version 1.0"]
    for item in plan:
        path = item["path"].resolve().as_posix().replace("'", "'\\''")
        rows += [f"file '{path}'", f"duration {item['end'] - item['start']:.9f}"]
        os.utime(item["path"].with_suffix(".json"), None)
    listing.write_text("\n".join(rows) + "\n", encoding="utf-8")
    join = [suite.ffmpeg, "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", str(listing)]
    if reuse_audio:
        join += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"]
        os.utime(audio_path.with_suffix(".json"), None)
    else:
        bitrate = command[command.index("-b:a") + 1] if "-b:a" in command else "192k"
        join += ["-map", "0:v:0", "-map", "0:a?", "-c:a", "aac", "-b:a", bitrate]
    join += ["-c:v", "copy",
            "-t", f"{duration:.9f}", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
            "-f", "mp4", str(output)]
    _run(suite, job_id, join, duration, "Montando prévia contínua…", 86, 97)
    if has_audio and not reuse_audio:
        # Guarda UMA codificação contínua. Edições de legenda não modificam
        # o mix, portanto podem copiar o AAC inteiro sem recodificar/emendar.
        staged_audio = work_dir / "continuous.m4a"
        extract = [suite.ffmpeg, "-hide_banner", "-y", "-i", str(output), "-map", "0:a:0",
                   "-c:a", "copy", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
                   str(staged_audio)]
        _run(suite, job_id, extract, duration, "Guardando áudio contínuo…", 97, 98)
        publish({"key": audio_key, "path": audio_path, "start": 0, "end": duration}, staged_audio)
    budget = budget_mib(suite) * 1024**2
    metadata["segmentCache"] = {"total": len(plan), "reused": reused, "rendered": len(missing),
                                "audioReused": bool(reuse_audio),
                                "textFromCache": text_from_cache,
                                "baseRendered": base_rendered,
                                "inputSeekCount": len(input_seeks),
                                "inputSkippedSeconds": sum(input_seeks.values()),
                                "secondsPerSegment": SEGMENT_SECONDS,
                                "dependencyMode": ("local-text-spatial-video" if plan[0]["localVideo"]
                                                   else "conservative-media-local-text"),
                                "budgetBytes": budget}
    with suite.lock:
        _check(suite, job_id)
        # A concatenação já fechou os arquivos: até o projeto atual pode ser
        # podado se sozinho exceder o orçamento, sem afetar o MP4 pronto.
        metadata["segmentCache"]["bytes"] = prune_segments(directory, budget=budget)
    metadata["compositionCache"] = {
        "key": composition_key, "size": output.stat().st_size,
        "sha256": _checked_digest(suite, job_id, output),
    }
