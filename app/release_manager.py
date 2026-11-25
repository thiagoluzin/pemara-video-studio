"""Resumable, hash-verified release installation with persistent rollback.

Only files explicitly owned by a package are managed. User projects, voices,
preferences and the installation journal are never accepted as payload paths.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


def sha256(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _json(path: Path, data: dict) -> None:
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def _owned(root: Path, relative: str) -> Path:
    windows = PureWindowsPath(relative)
    parts = windows.parts
    forbidden = {'dados', 'projects', 'voices', 'profiles', 'preferences', 'editor_suite'}
    if (not parts or windows.drive or windows.is_absolute() or ':' in relative
            or any(part in {'.', '..'} or part.rstrip(' .') != part for part in parts)
            or parts[0].lower() in forbidden or parts[0].startswith('.')):
        raise ValueError(f'Caminho de pacote não permitido: {relative}')
    target = root.joinpath(*parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('O pacote aponta para fora da instalação.')
    return target


@contextmanager
def _lock(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.pvs-install.lock').open('a+b') as stream:
        if stream.tell() == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def _validate_manifest(path: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads(path.read_text(encoding='utf-8-sig'))
    if manifest.get('schemaVersion') != 1 or not isinstance(manifest.get('files'), list):
        raise ValueError('Manifesto de instalação inválido.')
    files, seen = [], set()
    for entry in manifest['files']:
        relative = str(entry.get('path', ''))
        _owned(path.parent, relative)
        key = str(PureWindowsPath(relative)).casefold()
        digest = str(entry.get('sha256', ''))
        size = entry.get('size')
        if key in seen or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest.lower()):
            raise ValueError('Nome duplicado ou hash inválido no manifesto.')
        if type(size) is not int or size < 0 or not isinstance(entry.get('source'), str):
            raise ValueError('Tamanho/origem inválido no manifesto.')
        seen.add(key)
        files.append({**entry, 'path': relative, 'sha256': digest.lower()})
    if not files:
        raise ValueError('O pacote não contém arquivos.')
    return manifest, files


def _fetch(entry: dict, folder: Path, stage: Path) -> None:
    stage.parent.mkdir(parents=True, exist_ok=True)
    if stage.is_file() and stage.stat().st_size == entry['size'] and sha256(stage) == entry['sha256']:
        return
    partial = stage.with_suffix(stage.suffix + '.part')
    source = entry['source']
    parsed = urllib.parse.urlsplit(source)
    if parsed.scheme in {'http', 'https'}:
        if parsed.scheme == 'http' and parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}:
            raise ValueError('Download externo exige HTTPS.')
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > entry['size']:
            partial.unlink()
            offset = 0
        if offset == entry['size'] and partial.exists():
            if sha256(partial) == entry['sha256']:
                partial.replace(stage)
                return
            partial.unlink()
            offset = 0
        headers = {'Accept-Encoding': 'identity'}
        if offset:
            headers['Range'] = f'bytes={offset}-'
        request = urllib.request.Request(source, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            resume = offset > 0 and response.status == 206
            if response.status == 206:
                content_range = response.headers.get('Content-Range', '')
                expected_start = offset if resume else 0
                if not content_range.startswith(f'bytes {expected_start}-'):
                    raise ValueError('Servidor retomou o download em posição incorreta.')
            with partial.open('ab' if resume else 'wb') as output:
                total = offset if resume else 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > entry['size']:
                        raise ValueError('Download excedeu o tamanho do manifesto.')
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
    else:
        origin = Path(source)
        if not origin.is_absolute():
            origin = folder / origin
        if origin.stat().st_size != entry['size']:
            raise ValueError(f'Arquivo local com tamanho incorreto: {entry["path"]}')
        shutil.copyfile(origin, partial)
    if partial.stat().st_size != entry['size'] or sha256(partial) != entry['sha256']:
        raise ValueError(f'Verificação do arquivo falhou: {entry["path"]}')
    partial.replace(stage)


def _rollback(record: dict, receipt: Path) -> dict:
    root = Path(record['destination']).resolve()
    if receipt.resolve().parent.parent != root / '.pvs-releases':
        raise ValueError('Recibo fora da pasta de instalação.')
    # Verify all backups and current ownership before changing any file.
    for entry in record['files']:
        target = _owned(root, entry['path'])
        old = entry.get('previousSha256')
        if target.exists() and sha256(target) not in {entry['sha256'], old}:
            raise ValueError(f'Arquivo alterado após instalação; preservado: {entry["path"]}')
        if old:
            backup = _owned(receipt.parent / 'before', entry['path'])
            if not backup.is_file() or sha256(backup) != old:
                raise ValueError('Backup anterior ausente ou alterado.')
    for entry in reversed(record['files']):
        target = _owned(root, entry['path'])
        if entry.get('previousSha256'):
            backup = _owned(receipt.parent / 'before', entry['path'])
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.pvs-restore')
            shutil.copyfile(backup, temporary)
            temporary.replace(target)
        elif target.exists():
            target.unlink()
    record.update(status='rolled_back', rolledBackAt=time.time())
    _json(receipt, record)
    return record


def rollback_release(receipt_path: str | Path) -> dict:
    receipt = Path(receipt_path).resolve()
    record = json.loads(receipt.read_text(encoding='utf-8'))
    if record.get('status') == 'rolled_back':
        return record
    with _lock(Path(record['destination'])):
        return _rollback(record, receipt)


def install_release(manifest_path: str | Path, destination: str | Path) -> dict:
    path = Path(manifest_path).resolve()
    manifest, files = _validate_manifest(path)
    root = Path(destination).resolve()
    with _lock(root):
        for prior in sorted((root / '.pvs-releases').glob('*/receipt.json')):
            record = json.loads(prior.read_text(encoding='utf-8'))
            if record.get('status') == 'applying':
                _rollback(record, prior)
        required = sum(e['size'] for e in files)
        required += sum(_owned(root, e['path']).stat().st_size for e in files if _owned(root, e['path']).is_file())
        if shutil.disk_usage(root).free < required + 32 * 1024**2:
            raise OSError('Espaço insuficiente para staging e backup verificado.')
        stage_root = root / '.pvs-stage' / sha256(path)
        for entry in files:
            _fetch(entry, path.parent, _owned(stage_root, entry['path']))
        transaction = root / '.pvs-releases' / uuid.uuid4().hex
        transaction.mkdir(parents=True)
        receipt = transaction / 'receipt.json'
        record = {'schemaVersion': 1, 'status': 'backed_up', 'destination': str(root),
                  'release': manifest.get('release', ''), 'manifestSha256': sha256(path),
                  'createdAt': time.time(), 'receipt': str(receipt), 'files': []}
        for entry in files:
            target = _owned(root, entry['path'])
            previous = None
            if target.is_file():
                backup = _owned(transaction / 'before', entry['path'])
                backup.parent.mkdir(parents=True, exist_ok=True)
                previous = sha256(target)
                shutil.copy2(target, backup)
                if sha256(backup) != previous:
                    raise OSError('Backup não confere; instalação interrompida.')
            record['files'].append({'path': entry['path'], 'sha256': entry['sha256'], 'previousSha256': previous})
        _json(receipt, record)
        record['status'] = 'applying'
        _json(receipt, record)
        try:
            for entry in files:
                target = _owned(root, entry['path'])
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(target.name + '.pvs-new')
                shutil.copyfile(_owned(stage_root, entry['path']), temporary)
                temporary.replace(target)
                if sha256(target) != entry['sha256']:
                    raise OSError('Arquivo instalado diverge do pacote.')
        except Exception:
            _rollback(record, receipt)
            raise
        record.update(status='installed', installedAt=time.time())
        _json(receipt, record)
        return record
