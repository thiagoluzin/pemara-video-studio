"""Export a bounded diagnostic snapshot; no project/media/config/environment."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import platform
import tempfile
from datetime import datetime, timezone
import zipfile

from app.log_safety import redact_metadata, redact_text
from app.logging_setup import log_dir_for

MAX_LOG_BYTES = 32*1024*1024


def export_support_bundle(data_root, destination, metadata):
    destination = Path(destination).expanduser().absolute()
    if destination.suffix.lower() != '.zip':
        raise ValueError('Escolha um arquivo .zip para o diagnóstico.')
    if destination.exists():
        raise FileExistsError('O arquivo já existe. Escolha outro nome para preservar o anterior.')
    logs = log_dir_for(data_root)
    if logs.is_symlink() or getattr(logs, 'is_junction', lambda: False)():
        raise ValueError('A pasta de logs é um redirecionamento. Escolha um perfil com logs locais.')
    for name in ('pvs', 'render', 'copilot'):
        for handler in logging.getLogger('pvs.'+name).handlers:
            handler.flush()
    manifest = dict(schemaVersion=1, app='Pemara Video Studio',
        createdAt=datetime.now(timezone.utc).isoformat(), platform=platform.system(),
        metadata=redact_metadata(metadata), logs=[], omitted=[],
        includes=['sanitized logs', 'operation and project summary'],
        excludes=['credentials', 'configuration files', 'environment', 'projects', 'media'])
    descriptor, temporary = tempfile.mkstemp(prefix='.pvs-diagnostic-', suffix='.tmp', dir=destination.parent)
    os.close(descriptor)
    temporary = Path(temporary)
    try:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            remaining = MAX_LOG_BYTES
            for name in ('pvs', 'render', 'copilot'):
                for suffix in ('', '.1', '.2', '.3'):
                    source = logs/(name+'.log'+suffix)
                    if not source.is_file():
                        continue
                    if source.is_symlink() or source.resolve().parent != logs.resolve():
                        manifest['omitted'].append(dict(name=source.name, reason='redirected'))
                        continue
                    if source.stat().st_size > remaining:
                        manifest['omitted'].append(dict(name=source.name, reason='size limit'))
                        continue
                    with source.open('rb') as stream:
                        raw = stream.read(remaining+1)
                    if len(raw) > remaining:
                        manifest['omitted'].append(dict(name=source.name, reason='size limit'))
                        continue
                    remaining -= len(raw)
                    payload = redact_text(raw.decode('utf-8', errors='replace')).encode('utf-8')
                    member = 'logs/'+source.name
                    archive.writestr(member, payload)
                    manifest['logs'].append(dict(path=member, bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest()))
            archive.writestr('manifest.json', json.dumps(manifest, indent=2, ensure_ascii=False).encode('utf-8'))
        with temporary.open('r+b') as stream:
            os.fsync(stream.fileno())
        if os.name == 'nt':
            os.rename(temporary, destination)  # Windows refuses a destination created concurrently.
        else:
            os.link(temporary, destination)
        return dict(ok=True, path=str(destination), bytes=destination.stat().st_size,
                    logs=len(manifest['logs']), message='Diagnóstico salvo: '+str(destination))
    finally:
        temporary.unlink(missing_ok=True)
