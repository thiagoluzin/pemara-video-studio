"""Itens 143/144: Consolidate (midia usada) e Project Manager (pacote)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_core.project_tools import used_asset_ids  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    ProjectConsolidate,
    ProjectCreate,
    ProjectLock,
    ProjectPatch,
)


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _asset_com_arquivo(suite, pid, asset_id):
    destino = suite.projects_root / pid / "media" / f"{asset_id}.mp4"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(b"conteudo")
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {
            "assetId": asset_id,
            "kind": "video",
            "duration": 5.0,
            "name": f"{asset_id}.mp4",
            "relativePath": f"media/{asset_id}.mp4",
        }
    )
    path.write_text(json.dumps(project), encoding="utf-8")


def test_used_asset_ids():
    project = {
        "clips": [{"assetId": "a"}, {"assetId": ""}],
        "sequences": [{"clips": [{"assetId": "b"}]}],
    }
    assert used_asset_ids(project) == {"a", "b"}


def _duplicate(suite, pid, **kwargs):
    from editor_suite import ProjectDuplicate
    return suite.duplicate_project(pid, ProjectDuplicate(expectedRevision=_rev(suite, pid)), **kwargs)


def test_duplicate_has_independent_media_and_preserves_edit(suite):
    import hashlib
    pid = suite.create_project(ProjectCreate(name='Edição á · 9:16', width=1080, height=1920, fps=25))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), track='video',
        assetId='arquivo0001', sourceStart=1, sourceEnd=4, timelineStart=2))
    original = suite._project_path(pid).read_bytes()
    before = json.loads(original)
    made = _duplicate(suite, pid)
    duplicate_id = made['projectId']
    assert duplicate_id != pid and made['revision'] == 1
    assert made['name'] == 'Edição á · 9:16 — cópia'
    assert suite._project_path(pid).read_bytes() == original
    for field in ('assets', 'clips', 'tracks', 'sequences', 'activeSequenceId', 'settings', 'grade'):
        assert made[field] == before[field]
    source = suite._project_dir(pid) / before['assets'][0]['relativePath']
    target = suite._project_dir(duplicate_id) / before['assets'][0]['relativePath']
    assert source != target and hashlib.sha256(source.read_bytes()).digest() == hashlib.sha256(target.read_bytes()).digest()
    assert made['exports'] == []
    assert suite.list_history(duplicate_id)['items'][0]['revision'] == 1
    suite.delete_project(pid)
    assert target.read_bytes() == b'conteudo'
    assert suite.get_project(duplicate_id)['clips'] == before['clips']


def test_duplicate_cancel_publishes_nothing_and_keeps_original(suite):
    from threading import Event
    pid = suite.create_project(ProjectCreate(name='Cancelar'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    original = suite._project_path(pid).read_bytes()
    cancel = Event()
    def cancel_during_copy(done, total):
        cancel.set()
    with pytest.raises(EditorSuiteError) as caught:
        _duplicate(suite, pid, cancel_event=cancel, progress_callback=cancel_during_copy)
    assert caught.value.code == 'PROJECT_DUPLICATE_CANCELED'
    assert suite._project_path(pid).read_bytes() == original
    assert [p.name for p in suite.projects_root.iterdir()] == [pid]


def test_duplicate_source_edit_during_copy_is_rejected(suite):
    pid = suite.create_project(ProjectCreate(name='Atual'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    changed = False
    def change_source(done, total):
        nonlocal changed
        if not changed:
            changed = True
            suite.patch_project(pid, ProjectPatch(expectedRevision=_rev(suite, pid), name='Mudou'))
    with pytest.raises(EditorSuiteError) as caught:
        _duplicate(suite, pid, progress_callback=change_source)
    assert caught.value.code == 'PROJECT_CHANGED'
    assert suite.get_project(pid)['name'] == 'Mudou'
    assert [p.name for p in suite.projects_root.iterdir()] == [pid]


def test_duplicate_copy_error_rolls_back_private_destination(suite, monkeypatch):
    import errno
    import editor_core.assets as assets
    pid = suite.create_project(ProjectCreate(name='Disco'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    original = suite._project_path(pid).read_bytes()
    def fail(*args, **kwargs):
        raise OSError(errno.ENOSPC, 'Disco cheio')
    monkeypatch.setattr(assets, '_copy_local_file', fail)
    with pytest.raises(EditorSuiteError) as caught:
        _duplicate(suite, pid)
    assert caught.value.code == 'INSUFFICIENT_DISK_SPACE'
    assert suite._project_path(pid).read_bytes() == original
    assert [p.name for p in suite.projects_root.iterdir()] == [pid]


def test_duplicate_rejects_media_outside_project(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name='Caminho'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    path = suite._project_path(pid)
    data = json.loads(path.read_bytes())
    outside = tmp_path / 'não copiar.bin'
    outside.write_bytes(b'fora')
    data['assets'][0]['relativePath'] = str(outside)
    path.write_text(json.dumps(data), encoding='utf-8')
    original = path.read_bytes()
    with pytest.raises(EditorSuiteError):
        _duplicate(suite, pid)
    assert path.read_bytes() == original and outside.read_bytes() == b'fora'
    assert [p.name for p in suite.projects_root.iterdir()] == [pid]


def test_duplicate_preserves_nested_sequences_metadata_and_derivatives(suite):
    from editor_suite import SequenceCreate, SequenceOpen
    pid = suite.create_project(ProjectCreate(name='Sequências'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    p = suite.get_project(pid)
    root_id = p['activeSequenceId']
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p['revision'], name='Filha'))
    child_id = next(s['sequenceId'] for s in p['sequences'] if s['sequenceId'] != root_id)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child_id))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video',
        assetId='arquivo0001', sourceStart=0, sourceEnd=2))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=root_id))
    suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video',
        sequenceId=child_id, sourceStart=0, sourceEnd=2))
    path = suite._project_path(pid)
    data = json.loads(path.read_bytes())
    data['notes'] = {'review': 'Acentos e escolhas preservados'}
    for field, rel in [('proxyPath', 'proxies/arquivo0001.mp4'), ('thumbPath', 'cache/thumb.jpg'), ('wavePath', 'cache/wave.json')]:
        data['assets'][0][field] = rel
        file = suite._project_dir(pid) / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(field.encode())
    path.write_text(json.dumps(data), encoding='utf-8')
    original = path.read_bytes()
    made = _duplicate(suite, pid)
    for key in ('sequences', 'activeSequenceId', 'clips', 'assets', 'notes'):
        assert made[key] == data[key]
    for field in ('proxyPath', 'thumbPath', 'wavePath'):
        assert (suite._project_dir(made['projectId']) / data['assets'][0][field]).read_bytes() == field.encode()
    assert path.read_bytes() == original


def test_duplicate_keeps_offline_asset_and_does_not_invent_media(suite):
    pid = suite.create_project(ProjectCreate(name='Offline'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    asset = suite.get_project(pid)['assets'][0]
    (suite._project_dir(pid) / asset['relativePath']).unlink()
    made = _duplicate(suite, pid)
    assert made['assets'][0]['relativePath'] == asset['relativePath']
    assert not (suite._project_dir(made['projectId']) / asset['relativePath']).exists()


def test_duplicate_media_changed_during_copy_is_rejected(suite):
    pid = suite.create_project(ProjectCreate(name='Mídia'))['projectId']
    _asset_com_arquivo(suite, pid, 'arquivo0001')
    path = suite._project_dir(pid) / 'media/arquivo0001.mp4'
    def change_media(done, total):
        if done:
            path.write_bytes(b'conteudo alterado pelo usuario')
    with pytest.raises(EditorSuiteError) as caught:
        _duplicate(suite, pid, progress_callback=change_media)
    assert caught.value.code == 'MEDIA_CHANGED'
    assert path.read_bytes() == b'conteudo alterado pelo usuario'
    assert [p.name for p in suite.projects_root.iterdir()] == [pid]


def test_consolidate_copia_so_a_usada(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name="CONS"))["projectId"]
    _asset_com_arquivo(suite, pid, "assetusado01")
    _asset_com_arquivo(suite, pid, "assetsobra01")
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId="assetusado01",
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    destino = tmp_path / "copia"
    info = suite.consolidate_project(
        pid,
        ProjectConsolidate(
            expectedRevision=_rev(suite, pid), destination=str(destino)
        ),
    )
    assert info["copied"] == 1
    assert info["mode"] == "usado"
    assert (destino / "project.json").is_file()
    assert (destino / "media" / "assetusado01.mp4").is_file()
    assert not (destino / "media" / "assetsobra01.mp4").exists()
    manifesto = json.loads((destino / "manifest.json").read_text(encoding="utf-8"))
    assert manifesto["projectId"] == pid


def test_package_copia_tudo_e_zipa(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name="PKG"))["projectId"]
    _asset_com_arquivo(suite, pid, "assetusado01")
    _asset_com_arquivo(suite, pid, "assetsobra01")
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId="assetusado01",
            sourceStart=0.0,
            sourceEnd=2.0,
            timelineStart=0.0,
        ),
    )
    destino = tmp_path / "pacote"
    info = suite.package_project(
        pid,
        ProjectConsolidate(
            expectedRevision=_rev(suite, pid), destination=str(destino), zip=True
        ),
    )
    assert info["mode"] == "completo"
    assert info["copied"] == 2
    assert (destino / "media" / "assetsobra01.mp4").is_file()
    assert info["zip"].endswith(".zip")
    assert (tmp_path / "pacote.zip").is_file()


def test_lock_bloqueia_outra_instancia(tmp_path):
    raiz = tmp_path / "editor_suite"
    instancia_a = create_suite(raiz)
    instancia_b = create_suite(raiz)
    try:
        pid = instancia_a.create_project(ProjectCreate(name="LOCK"))["projectId"]
        instancia_a.lock_project(pid, ProjectLock())

        estado = instancia_a.project_lock_status(pid)
        assert estado["locked"] is True
        assert estado["ownedByMe"] is True
        assert instancia_b.project_lock_status(pid)["ownedByMe"] is False

        # B nao consegue gravar: o save passa pela trava.
        with pytest.raises(EditorSuiteError) as caught:
            instancia_b.patch_project(
                pid,
                ProjectPatch(expectedRevision=_rev(instancia_b, pid), name="invasor"),
            )
        assert caught.value.code == "PROJECT_LOCKED"

        # A (dona) continua editando normalmente.
        instancia_a.patch_project(
            pid,
            ProjectPatch(expectedRevision=_rev(instancia_a, pid), name="dono"),
        )
        assert instancia_a.get_project(pid)["name"] == "dono"

        # B nao libera o lock da outra instancia sem force.
        with pytest.raises(EditorSuiteError):
            instancia_b.unlock_project(pid, ProjectLock())

        instancia_a.unlock_project(pid, ProjectLock())
        assert instancia_a.project_lock_status(pid)["locked"] is False
        # Liberado, B edita.
        instancia_b.patch_project(
            pid,
            ProjectPatch(expectedRevision=_rev(instancia_b, pid), name="livre"),
        )
    finally:
        shutdown_suite(instancia_a)
        shutdown_suite(instancia_b)


def test_force_assume_o_lock_de_outra_instancia(tmp_path):
    raiz = tmp_path / "editor_suite"
    instancia_a = create_suite(raiz)
    instancia_b = create_suite(raiz)
    try:
        pid = instancia_a.create_project(ProjectCreate(name="LOCK2"))["projectId"]
        instancia_a.lock_project(pid, ProjectLock())
        instancia_b.lock_project(pid, ProjectLock(force=True))
        assert instancia_b.project_lock_status(pid)["ownedByMe"] is True
        with pytest.raises(EditorSuiteError):
            instancia_a.patch_project(
                pid,
                ProjectPatch(expectedRevision=_rev(instancia_a, pid), name="x"),
            )
    finally:
        shutdown_suite(instancia_a)
        shutdown_suite(instancia_b)
