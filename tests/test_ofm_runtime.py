from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

import ofm_runtime  # noqa: E402


def test_missing_runtime_reports_installation_requirement(tmp_path, monkeypatch):
    monkeypatch.setenv('PVS_OFM_CONFIG', str(tmp_path / 'absent.json'))
    with pytest.raises(RuntimeError, match='não está instalada'):
        ofm_runtime.runtime_config()


def test_wrapper_and_package_specs_include_managed_service():
    assert (ROOT / 'backend/ofm_service.mjs').is_file()
    for spec in ('pvs.spec', 'pvs_raiz.spec'):
        assert 'ofm_service.mjs' in (ROOT / 'packaging' / spec).read_text(encoding='utf-8')


def test_frozen_wrapper_uses_packaged_backend_directory(tmp_path, monkeypatch):
    wrapper = tmp_path / 'backend' / 'ofm_service.mjs'
    wrapper.parent.mkdir()
    wrapper.write_text('// package fixture', encoding='utf-8')
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
    assert ofm_runtime._service_wrapper() == wrapper
    assert ofm_runtime._service_wrapper().is_file()


def test_source_wrapper_resolves_beside_runtime_module():
    assert ofm_runtime._service_wrapper() == ROOT / 'backend/ofm_service.mjs'


def test_live_service_is_not_terminated_or_its_lock_deleted(tmp_path, monkeypatch):
    config = {'nodePath': str(Path(sys.executable)), 'servicePath': str(ROOT / 'backend/ofm_service.mjs'),
              'runtimeRoot': str(ROOT), 'dataDir': str(tmp_path)}
    cfg = tmp_path / 'config.json'
    cfg.write_text(json.dumps(config), encoding='utf-8')
    monkeypatch.setenv('PVS_OFM_CONFIG', str(cfg))
    lock = tmp_path / 'service.lock'
    lock.write_text('{"pid":123,"product":"our-free-model-standalone"}', encoding='utf-8')
    monkeypatch.setattr(ofm_runtime, '_pid_alive', lambda pid: True)
    with pytest.raises(RuntimeError, match='outra instância'):
        ofm_runtime.ensure_service(refresh=False)
    assert lock.read_text(encoding='utf-8') == '{"pid":123,"product":"our-free-model-standalone"}'


def test_runtime_service_cannot_point_outside_pinned_tree(tmp_path, monkeypatch):
    cfg = tmp_path / 'config.json'
    cfg.write_text(json.dumps({'nodePath': sys.executable, 'servicePath': str(ROOT / 'backend/ofm_service.mjs'),
                              'runtimeRoot': str(tmp_path), 'dataDir': str(tmp_path / 'data')}), encoding='utf-8')
    monkeypatch.setenv('PVS_OFM_CONFIG', str(cfg))
    with pytest.raises(RuntimeError, match='inválida'):
        ofm_runtime.runtime_config()
