"""Cópia independente da edição atual, publicada após copiar toda a mídia."""
from __future__ import annotations

import errno
import os
from pathlib import Path
import shutil
import uuid

from .common import EditorSuiteError, _atomic_json, _clone, _now_iso, _safe_project_name
from .project_recovery import validate_snapshot


def duplicate_project(suite, project_id, spec, *, cancel_event=None, progress_callback=None):
    def check_cancel():
        if cancel_event is not None and cancel_event.is_set():
            raise EditorSuiteError('PROJECT_DUPLICATE_CANCELED', 'Duplicação cancelada. O original foi mantido.', 409)

    check_cancel()
    with suite.lock:
        source_dir = suite._project_dir(project_id)
        original_bytes = suite._project_path(project_id).read_bytes()
        suite._check_project_lock(project_id)
        current = suite._load_project(project_id)
        suite._check_revision(current, spec.expectedRevision)
        try:
            document = validate_snapshot(suite, project_id, current)
            suite._version_token(document)
        except (ValueError, TypeError, KeyError) as exc:
            raise EditorSuiteError('PROJECT_DUPLICATE_INVALID',
                'Não foi possível validar o projeto para duplicar. O original foi mantido.', 422) from exc

    new_id = uuid.uuid4().hex
    destination = suite._project_dir(new_id)
    staging = suite.projects_root / ('.duplicate-' + new_id)
    assert staging.resolve().parent == suite.projects_root and not staging.exists()
    document.update(projectId=new_id, name=_safe_project_name(spec.name or (document['name'][:111] + ' — cópia')),
                    revision=1, createdAt=_now_iso(), updatedAt=_now_iso(), exports=[])
    files = {}
    for asset in document['assets']:
        for field in ('relativePath', 'proxyPath', 'thumbPath', 'wavePath'):
            relative = str(asset.get(field) or '')
            if not relative:
                continue
            path = Path(relative)
            source = (source_dir / path).resolve()
            if (path.is_absolute() or path.drive or '..' in path.parts
                    or not source.is_relative_to(source_dir)
                    or path.parts[0].lower() in ('project.json', 'history', 'recovery', '.lock')):
                raise EditorSuiteError('INVALID_MEDIA_PATH', 'Caminho de mídia inválido. O original foi mantido.', 422)
            if source.is_file():
                stat = source.stat()
                files[path] = (source, (stat.st_size, stat.st_mtime_ns, stat.st_ino))
            elif field != 'relativePath':
                asset.pop(field, None)
    total = sum(info[1][0] for info in files.values())
    if total > shutil.disk_usage(suite.projects_root).free:
        raise EditorSuiteError('INSUFFICIENT_DISK_SPACE', 'Espaço insuficiente para duplicar a mídia do projeto.', 507)
    copied = 0
    committed = False
    try:
        staging.mkdir()
        for relative, (source, stamp) in files.items():
            check_cancel()
            if source.resolve() != source:
                raise EditorSuiteError('MEDIA_CHANGED', 'A mídia mudou durante a duplicação. Tente novamente.', 409)
            from .assets import _copy_local_file
            def report(done, required, base_copied=copied):
                check_cancel()
                if progress_callback is not None:
                    progress_callback(base_copied + done, total)
            _copy_local_file(source, staging / relative, progress_callback=report, cancel_event=cancel_event)
            after = source.stat()
            if (after.st_size, after.st_mtime_ns, after.st_ino) != stamp:
                raise EditorSuiteError('MEDIA_CHANGED', 'A mídia mudou durante a duplicação. Tente novamente.', 409)
            copied += stamp[0]
        check_cancel()
        for folder in ('media', 'work', 'exports', 'history'):
            (staging / folder).mkdir(exist_ok=True)
        _atomic_json(staging / 'project.json', document)
        _atomic_json(staging / 'history/r000001.json', document)
        with suite.lock:
            check_cancel()
            suite._check_project_lock(project_id)
            if suite._project_path(project_id).read_bytes() != original_bytes:
                raise EditorSuiteError('PROJECT_CHANGED', 'O projeto mudou durante a duplicação. Tente novamente.', 409)
            for source, stamp in files.values():
                stat = source.stat()
                if source.resolve() != source or (stat.st_size, stat.st_mtime_ns, stat.st_ino) != stamp:
                    raise EditorSuiteError('MEDIA_CHANGED', 'A mídia mudou durante a duplicação. Tente novamente.', 409)
            os.rename(staging, destination)
            committed = True
        return _clone(document)
    except EditorSuiteError as exc:
        if exc.code == 'IMPORT_CANCELLED':
            raise EditorSuiteError('PROJECT_DUPLICATE_CANCELED', 'Duplicação cancelada. O original foi mantido.', 409) from exc
        raise
    except OSError as exc:
        if exc.errno == errno.ENOSPC or getattr(exc, 'winerror', None) == 112:
            raise EditorSuiteError('INSUFFICIENT_DISK_SPACE', 'O disco ficou sem espaço. O original foi mantido.', 507) from exc
        raise EditorSuiteError('PROJECT_DUPLICATE_FAILED', 'Não foi possível copiar o projeto. O original foi mantido.', 500) from exc
    finally:
        if not committed and staging.exists():
            assert staging.resolve().parent == suite.projects_root and staging.name == '.duplicate-' + new_id
            shutil.rmtree(staging)
