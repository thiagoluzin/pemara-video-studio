"""V07.01 — espaço insuficiente no staging do instalador de runtimes.

Três momentos são exercitados: pré-check, cópia para o staging e ativação
atômica. Em todos, a versão anterior e os dados do usuário sobrevivem e uma
nova tentativa completa a instalação.
"""
from __future__ import annotations

import errno
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import release_manager  # noqa: E402
from tests.test_release_manager import package  # noqa: E402


def _install(root):
    return release_manager.install_release(root[0], root[1])


def _root(tmp_path, manifest=None):
    root = tmp_path / 'Instalação com acentos'
    root.mkdir()
    (root / 'PemaraVideoStudio.exe').write_bytes(b'versao-anterior')
    (root / 'projects').mkdir()
    (root / 'projects' / ' edicao.json').write_bytes(b'trabalho do usuario')
    (root / 'voices').mkdir()
    (root / 'voices' / 'perfil.bin').write_bytes(b'perfil do usuario')
    manifest = manifest or package(tmp_path, {'bin/runtime.bin': b'runtime-novo' * 512})
    return root, manifest


def _receipts(root, status):
    return [json.loads(p.read_text()) for p in (root / '.pvs-releases').glob('*/receipt.json')
            if json.loads(p.read_text()).get('status') == status]


def test_espaco_insuficiente_no_precheck_nao_altera_instalacao(tmp_path, monkeypatch):
    root, manifest = _root(tmp_path)
    monkeypatch.setattr(release_manager.shutil, 'disk_usage',
                        lambda _path: SimpleNamespace(total=1 << 30, used=1 << 30, free=1024))
    with pytest.raises(OSError, match='Espaço insuficiente'):
        _install((manifest, root))
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'versao-anterior'
    assert not (root / '.pvs-stage').exists()
    assert not _receipts(root, 'installed')

    # Com espaço de volta, a mesma tentativa é reiniciável.
    monkeypatch.setattr(release_manager.shutil, 'disk_usage',
                        lambda _path: SimpleNamespace(total=1 << 30, used=0, free=1 << 30))
    result = _install((manifest, root))
    assert result['status'] == 'installed'
    assert (root / 'bin/runtime.bin').read_bytes() == b'runtime-novo' * 512
    assert (root / 'projects' / ' edicao.json').read_bytes() == b'trabalho do usuario'
    assert (root / 'voices' / 'perfil.bin').read_bytes() == b'perfil do usuario'


def test_enospc_durante_staging_deixa_partial_recuperavel(tmp_path, monkeypatch):
    root, manifest = _root(tmp_path)
    real_copyfile = release_manager.shutil.copyfile
    calls = []

    def disco_cheio_no_staging(origin, destination, *_args, **_kwargs):
        if str(destination).endswith('.part') and not calls:
            calls.append(destination)
            Path(destination).write_bytes(Path(origin).read_bytes()[:64])
            raise OSError(errno.ENOSPC, 'Disco cheio ao preparar runtime')
        return real_copyfile(origin, destination, *_args, **_kwargs)

    monkeypatch.setattr(release_manager.shutil, 'copyfile', disco_cheio_no_staging)
    with pytest.raises(OSError, match='Disco cheio'):
        _install((manifest, root))
    partial = next((root / '.pvs-stage').rglob('*.part'))
    assert partial.stat().st_size == 64
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'versao-anterior'
    assert not _receipts(root, 'installed')

    monkeypatch.setattr(release_manager.shutil, 'copyfile', real_copyfile)
    result = _install((manifest, root))
    assert result['status'] == 'installed'
    assert (root / 'bin/runtime.bin').read_bytes() == b'runtime-novo' * 512
    assert not list((root / '.pvs-stage').rglob('*.part'))
    assert release_manager.rollback_release(result['receipt'])['status'] == 'rolled_back'
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'versao-anterior'
    assert (root / 'projects' / ' edicao.json').read_bytes() == b'trabalho do usuario'


def test_enospc_na_ativacao_faz_rollback_e_permite_reinstalar(tmp_path, monkeypatch):
    manifest = package(tmp_path, {'PemaraVideoStudio.exe': b'versao-nova',
                                  'bin/runtime.bin': b'runtime-novo' * 512})
    root, manifest = _root(tmp_path, manifest)
    real_copyfile = release_manager.shutil.copyfile
    attempts = []

    def disco_cheio_na_ativacao(origin, destination, *_args, **_kwargs):
        if str(destination).endswith('.pvs-new') and not attempts:
            attempts.append(destination)
            Path(destination).write_bytes(b'parcial')
            raise OSError(errno.ENOSPC, 'Disco cheio ao ativar runtime')
        return real_copyfile(origin, destination, *_args, **_kwargs)

    monkeypatch.setattr(release_manager.shutil, 'copyfile', disco_cheio_na_ativacao)
    with pytest.raises(OSError, match='Disco cheio'):
        _install((manifest, root))
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'versao-anterior'
    assert not (root / 'bin' / 'runtime.bin').exists()
    assert len(_receipts(root, 'rolled_back')) == 1
    assert (root / 'projects' / ' edicao.json').read_bytes() == b'trabalho do usuario'
    assert (root / 'voices' / 'perfil.bin').read_bytes() == b'perfil do usuario'

    monkeypatch.setattr(release_manager.shutil, 'copyfile', real_copyfile)
    result = _install((manifest, root))
    assert result['status'] == 'installed'
    assert (root / 'bin/runtime.bin').read_bytes() == b'runtime-novo' * 512
    assert (root / 'PemaraVideoStudio.exe').read_bytes() == b'versao-nova'
