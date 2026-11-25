from __future__ import annotations
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.release_manager import install_release, rollback_release  # noqa: E402


def package(tmp_path, files):
    source = tmp_path / 'pacote com acentuação'
    source.mkdir(exist_ok=True)
    entries = []
    for name, data in files.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        entries.append({'path': name, 'source': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    manifest = source / 'release.json'
    manifest.write_text(json.dumps({'schemaVersion': 1, 'release': 'test', 'files': entries}), encoding='utf-8')
    return manifest


def test_install_and_rollback_exact_bytes_preserves_user_data(tmp_path):
    root = tmp_path / 'Instalação com espaço'
    root.mkdir()
    (root / 'PemaraVideoStudio.exe').write_bytes(b'old exe')
    (root / 'projects').mkdir()
    project = root / 'projects/edit.json'
    project.write_bytes(b'project WIP')
    (root / 'preferences.json').write_bytes(b'personal')
    manifest = package(tmp_path, {'PemaraVideoStudio.exe': b'new exe', 'bin/helper.bin': b'helper'})
    result = install_release(manifest, root)
    assert result['status'] == 'installed'
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'new exe'
    assert project.read_bytes() == b'project WIP'
    assert rollback_release(result['receipt'])['status'] == 'rolled_back'
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'old exe'
    assert not (root / 'bin/helper.bin').exists()
    assert (root / 'preferences.json').read_bytes() == b'personal'
    assert project.read_bytes() == b'project WIP'


def test_tampered_package_does_not_replace_installed_version(tmp_path):
    manifest = package(tmp_path, {'PemaraVideoStudio.exe': b'correct'})
    (manifest.parent / 'PemaraVideoStudio.exe').write_bytes(b'incorrect')
    root = tmp_path / 'install'
    root.mkdir()
    (root / 'PemaraVideoStudio.exe').write_bytes(b'previous')
    with pytest.raises(ValueError):
        install_release(manifest, root)
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'previous'


@pytest.mark.parametrize('relative', ['../escape.exe', 'projects/active.json', 'dados/settings.json', '.pvs-releases/receipt.json'])
def test_package_cannot_touch_projects_or_escape_root(tmp_path, relative):
    manifest = tmp_path / 'bad.json'
    manifest.write_text(json.dumps({'schemaVersion': 1, 'files': [{'path': relative, 'source': 'payload', 'size': 1, 'sha256': '0'*64}]}))
    with pytest.raises(ValueError):
        install_release(manifest, tmp_path / 'install')


def test_rollback_refuses_modified_configuration_and_preserves_backup(tmp_path):
    manifest = package(tmp_path, {'runtime.json': b'new config'})
    root = tmp_path / 'install'
    root.mkdir()
    (root / 'runtime.json').write_bytes(b'old config')
    installed = install_release(manifest, root)
    (root / 'runtime.json').write_bytes(b'personal change')
    with pytest.raises(ValueError, match='alterado'):
        rollback_release(installed['receipt'])
    assert (root / 'runtime.json').read_bytes() == b'personal change'
    backup = Path(installed['receipt']).parent / 'before/runtime.json'
    assert backup.read_bytes() == b'old config'


def test_interrupted_http_download_resumes_before_replacing_version(tmp_path):
    payload = b'abcdefgh' * 8192
    ranges = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            request_range = self.headers.get('Range')
            ranges.append(request_range)
            offset = int(request_range.split('=')[1].split('-')[0]) if request_range else 0
            self.send_response(206 if request_range else 200)
            self.send_header('Content-Length', str(len(payload) - offset))
            if request_range:
                self.send_header('Content-Range', f'bytes {offset}-{len(payload)-1}/{len(payload)}')
            self.end_headers()
            self.wfile.write(payload[offset:] if request_range else payload[:16384])
            self.wfile.flush()
            self.close_connection = True

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        manifest = package(tmp_path, {'PemaraVideoStudio.exe': payload})
        data = json.loads(manifest.read_text())
        data['files'][0]['source'] = f'http://127.0.0.1:{server.server_port}/exe'
        manifest.write_text(json.dumps(data))
        root = tmp_path / 'install'
        root.mkdir()
        (root / 'PemaraVideoStudio.exe').write_bytes(b'previous')
        with pytest.raises((ValueError, OSError)):
            install_release(manifest, root)
        assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'previous'
        assert next((root / '.pvs-stage').rglob('*.part')).stat().st_size == 16384
        result = install_release(manifest, root)
        assert ranges == [None, 'bytes=16384-']
        assert (root / 'PemaraVideoStudio.exe').read_bytes() == payload
        rollback_release(result['receipt'])
        assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'previous'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_interrupted_activation_recovers_before_next_install(tmp_path):
    manifest = package(tmp_path, {'PemaraVideoStudio.exe': b'new exe', 'runtime.json': b'new config'})
    root = tmp_path / 'install'
    root.mkdir()
    (root / 'PemaraVideoStudio.exe').write_bytes(b'old exe')
    (root / 'runtime.json').write_bytes(b'old config')
    installed = install_release(manifest, root)
    receipt = Path(installed['receipt'])
    record = json.loads(receipt.read_text())
    record['status'] = 'applying'
    receipt.write_text(json.dumps(record))
    # Simulate interruption after only the first managed file was activated.
    (root / 'runtime.json').write_bytes(b'old config')
    second = install_release(manifest, root)
    assert json.loads(receipt.read_text())['status'] == 'rolled_back'
    assert second['status'] == 'installed'
    rollback_release(second['receipt'])
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'old exe'
    assert (root / 'runtime.json').read_bytes() == b'old config'
