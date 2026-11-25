"""Troca de referência sem sobrescrever mídia ainda usada ou salva no histórico."""
from __future__ import annotations

import errno
import inspect
import json
import math
import mimetypes
from pathlib import Path
from threading import Event
from typing import Callable
import uuid

from .assets import _copy_local_file
from .common import AssetRelink, EditorSuiteError, IMAGE_SUFFIXES, _safe_id, _safe_leaf


def _stamp(path: Path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


def _cancel(event):
    if event is not None and event.is_set():
        raise EditorSuiteError('MEDIA_RELINK_CANCELED',
            'Religação cancelada. A mídia atual foi mantida.', 409)


def _validate_replacement(project, asset, probe, source):
    kind = str(asset.get('kind') or '')
    compatible = ((kind == 'video' and probe.get('hasVideo'))
        or (kind == 'audio' and probe.get('hasAudio'))
        or (kind == 'image' and probe.get('hasVideo') and source.suffix.lower() in IMAGE_SUFFIXES))
    if not compatible:
        raise EditorSuiteError('MEDIA_KIND_MISMATCH',
            'O arquivo precisa conter o mesmo tipo de mídia. A mídia atual foi mantida.', 422)
    if kind == 'image':
        return
    duration = float(probe.get('duration') or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise EditorSuiteError('INVALID_MEDIA', 'O arquivo não possui duração válida.', 422)
    # Saved source decisions exist before any multicam cut reaches the timeline.
    for source_config in project.get('multicam') or []:
        for angle in source_config.get('angles') or []:
            if angle.get('assetId')!=asset['assetId']:continue
            if max(float(angle.get('inPoint') or 0),float(angle.get('outPoint') or 0))>duration+.00001:
                raise EditorSuiteError('MEDIA_TOO_SHORT',
                    'O arquivo novo termina antes de um intervalo salvo no multicam. A mídia atual foi mantida.',422)
            selected=angle.get('audioStream',0 if asset.get('hasAudio') else -1)
            selections=[(selected,True)]
            if source_config.get('audioMode')=='master' and source_config.get('masterAngleId')==angle.get('angleId'):
                selections.append((source_config.get('masterAudioStream',0),False))
            for selected,silent_allowed in selections:
                if selected==-1 and silent_allowed:continue
                if type(selected) is not int or not probe.get('hasAudio') or not 0<=selected<len(probe.get('audioStreams') or []):
                    raise EditorSuiteError('MEDIA_AUDIO_STREAM_MISSING',
                        'O arquivo novo não contém o áudio escolhido na fonte multicam. A mídia atual foi mantida.',422)
    clips = list(project.get('clips') or [])
    for sequence in project.get('sequences') or []:
        clips.extend(sequence.get('clips') or [])
    for clip in clips:
        if clip.get('assetId') != asset['assetId']:
            continue
        start = float(clip.get('sourceStart') or 0)
        end = float(clip.get('sourceEnd', start + float(clip.get('duration') or 0)))
        if max(start, end) > duration + 0.00001:
            raise EditorSuiteError('MEDIA_TOO_SHORT',
                'O arquivo novo termina antes de um trecho usado na timeline. '
                'Escolha uma mídia que contenha todos os cortes; a mídia atual foi mantida.', 422)
        selected = clip.get('audioStream')
        if selected is not None and (type(selected) is not int or selected < 0
                or selected >= len(probe.get('audioStreams') or [])):
            raise EditorSuiteError('MEDIA_AUDIO_STREAM_MISSING',
                'O arquivo novo não contém uma faixa de áudio selecionada na timeline. '
                'A mídia atual foi mantida.', 422)
        uses_audio = (clip.get('track') in ('audio', 'voice', 'music', 'sfx')
            or kind == 'video' and asset.get('hasAudio') and clip.get('audioLinked', True))
        if uses_audio and not probe.get('hasAudio'):
            raise EditorSuiteError('MEDIA_AUDIO_STREAM_MISSING',
                'O arquivo novo não contém o áudio usado na timeline. A mídia atual foi mantida.', 422)


def _relink_filename(media_dir: Path, asset_id: str, generation: str, source_name: str) -> str:
    """Nome curto e unico dentro de `media/`, sem estourar MAX_PATH no Windows."""
    leaf = _safe_leaf(source_name)
    prefix_asset = f'{asset_id}_'
    if leaf.startswith(prefix_asset):
        leaf = leaf[len(prefix_asset):] or 'arquivo'
    parts = leaf.split('_', 1)
    if len(parts) == 2 and len(parts[0]) in (12, 32) and all(c in '0123456789abcdef' for c in parts[0].lower()):
        leaf = parts[1] or 'arquivo'
    ext = Path(leaf).suffix[:16]
    stem = Path(leaf).stem if ext else leaf
    media_len = len(str(media_dir.resolve()))
    prefix = f'{asset_id}_{generation[:12]}_'
    if media_len + 1 + len(prefix) + len(ext) + 8 > 245:
        prefix = f'{asset_id[:16]}_{generation[:12]}_'
    budget = max(8, 240 - media_len - 1 - len(prefix) - len(ext))
    trimmed = (stem[:budget].rstrip(' .') or 'media') + ext
    return f'{prefix}{trimmed}'


def relink_media(suite, project_id: str, asset_id: str, spec: AssetRelink, *,
        cancel_event: Event | None = None,
        progress_callback: Callable[[int, int], None] | None = None) -> dict:
    asset_id = _safe_id(asset_id, 'Arquivo')
    requested_source = Path(spec.path)
    if not requested_source.is_file():
        raise EditorSuiteError('FILE_NOT_FOUND', 'Arquivo não encontrado.', 404)
    source = requested_source.resolve(strict=True)
    stamp = _stamp(source)
    _cancel(cancel_event)
    with suite.lock:
        project = suite._load_project(project_id)
        suite._check_revision(project, spec.expectedRevision)
        suite._check_project_lock(project_id)
        suite._asset(project, asset_id)
        project_dir = suite._project_dir(project_id)
    generation = uuid.uuid4().hex
    media_dir = project_dir / 'media'
    target = (media_dir / _relink_filename(media_dir, asset_id, generation, source.name)).resolve()
    if project_dir not in target.parents:
        raise EditorSuiteError('INVALID_MEDIA_PATH', 'Destino de mídia inválido.', 400)
    relative = target.relative_to(project_dir).as_posix()
    committed = False
    try:
        size = _copy_local_file(source, target, progress_callback=progress_callback, cancel_event=cancel_event)
        _cancel(cancel_event)
        probe_fn = suite._probe
        if cancel_event is not None:
            params = inspect.signature(probe_fn).parameters
            accepts_cancel = 'cancel_event' in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
            probe = probe_fn(target, cancel_event=cancel_event) if accepts_cancel else probe_fn(target)
        else:
            probe = probe_fn(target)
        _cancel(cancel_event)
        with suite.lock:
            try:
                changed = requested_source.resolve(strict=True) != source or _stamp(source) != stamp
            except OSError:
                changed = True
            if changed or size != stamp[0]:
                raise EditorSuiteError('MEDIA_CHANGED',
                    'O arquivo mudou durante a religação. Tente novamente; a mídia atual foi mantida.', 409)
            project = suite._load_project(project_id)
            suite._check_revision(project, spec.expectedRevision)
            suite._check_project_lock(project_id)
            asset = suite._asset(project, asset_id)
            _validate_replacement(project, asset, probe, source)
            _cancel(cancel_event)
            asset.update(relativePath=relative, name=_safe_leaf(source.name), size=size,
                duration=probe['duration'], width=int(probe.get('width') or 0),
                height=int(probe.get('height') or 0), fps=float(probe.get('fps') or 0),
                frames=int(probe.get('frames') or 0), hasAudio=bool(probe.get('hasAudio')),
                audioStreams=probe.get('audioStreams') or [], colorInfo=probe.get('colorInfo') or {}, sourcePath=str(source),
                mediaType=mimetypes.guess_type(source.name)[0] or 'application/octet-stream',
                mediaGeneration=generation)
            for key in ('offline', 'proxyPath', 'proxyPreset', 'proxyAudioStreams', 'thumbPath', 'wavePath'):
                asset.pop(key, None)
            saved = suite._save_project(project)
            committed = True
            return next(item for item in suite._decorate_project(saved)['assets'] if item['assetId'] == asset_id)
    except EditorSuiteError as exc:
        if exc.code == 'IMPORT_CANCELLED':
            raise EditorSuiteError('MEDIA_RELINK_CANCELED',
                'Religação cancelada. A mídia atual foi mantida.', 409) from exc
        if exc.code == 'INSUFFICIENT_DISK_SPACE':
            raise EditorSuiteError(exc.code,
                'Espaço insuficiente para a nova cópia. Libere espaço e tente novamente. '
                'A mídia atual foi mantida.', 507) from exc
        raise
    except OSError as exc:
        if exc.errno == errno.ENOSPC or getattr(exc, 'winerror', None) == 112:
            raise EditorSuiteError('INSUFFICIENT_DISK_SPACE',
                'O disco ficou sem espaço durante a religação. A mídia atual foi mantida.', 507) from exc
        raise
    except Exception as exc:
        if getattr(exc,'code','')=='MEDIA_TASK_CANCELLED':
            raise EditorSuiteError('MEDIA_RELINK_CANCELED',
                'Religação cancelada. A mídia atual foi mantida.',409) from exc
        raise
    finally:
        if not committed:
            # Uma falha posterior ao replace do JSON não autoriza apagar um
            # arquivo que já pode estar referenciado. Na dúvida, preserve-o.
            with suite.lock:
                try:
                    current = json.loads(suite._project_path(project_id).read_bytes())
                    committed = any(a.get('relativePath') == relative for a in current.get('assets', []))
                except FileNotFoundError:
                    committed = False
                except (OSError, ValueError, TypeError, AttributeError):
                    committed = True
            if not committed:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
