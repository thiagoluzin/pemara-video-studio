"""Comandos e histórico contra o worker real de thumbnail, com disputa dirigida."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

TREE = Path(os.environ.get('PVS_TRANSACTION_TREE', Path(__file__).resolve().parents[1])).resolve()
sys.path[:0] = [str(TREE), str(TREE / 'backend')]
from app.bootstrap import create_suite, shutdown_suite, resolve_ffmpeg  # noqa: E402
from copilot.task_groups import get_history  # noqa: E402
from editor_core.edit_commands import AddClipCommand, EditCommandManager  # noqa: E402
from editor_suite import ProjectCreate, EditorSuiteError  # noqa: E402
from engines.media.thumbnails import ensure_thumbnail, thumb_path_for  # noqa: E402

pytestmark = pytest.mark.ffmpeg


@pytest.fixture
def project(tmp_path):
    image = tmp_path / 'source.png'
    subprocess.run([resolve_ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i',
                    'color=c=red:s=64x64', '-frames:v', '1', str(image)],
                   check=True, capture_output=True, timeout=30)
    suite = create_suite(tmp_path / 'suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Cache concorrente'))['projectId']
        asset = suite.add_local_file(pid, image)
        source, _ = suite.asset_path(pid, asset['assetId'])
        thumbnail = thumb_path_for(suite.root.parent / 'cache', asset['assetId'])
        assert ensure_thumbnail(suite.ffmpeg, source, thumbnail, still_image=True) == thumbnail
        assert not suite.get_project(pid)['assets'][0].get('thumbPath')
        history = get_history(suite)
        yield suite, pid, asset['assetId'], EditCommandManager(suite, history), thumbnail
    finally:
        shutdown_suite(suite)


@pytest.mark.parametrize('operation', ['execute', 'undo', 'redo', 'jump'])
def test_command_and_history_survive_real_cache_commit(project, monkeypatch, operation):
    suite, pid, aid, manager, thumbnail = project
    command = AddClipCommand(asset_id=aid, track='overlay')
    if operation != 'execute':
        manager.execute(pid, command)
    if operation == 'redo':
        manager.undo(pid)
    baseline = suite.get_project(pid)['revision']
    started, done = threading.Event(), threading.Event()
    errors = []

    def cache_worker():
        started.set()
        try:
            suite.ensure_asset_previews(pid, aid)
        except BaseException as exc:
            errors.append(exc)
        finally:
            done.set()

    worker = threading.Thread(target=cache_worker, name='test-real-asset-cache')
    original = suite.get_project
    armed = True

    def read_with_cache_attempt(project_id):
        nonlocal armed
        value = original(project_id)
        if armed:
            armed = False
            # Só controla a ordem: o worker executa o serviço real, sem
            # fabricar revisão, thumbnail ou resultado de command.run.
            worker.start()
            assert started.wait(5)
            done.wait(0.5)
        return value

    monkeypatch.setattr(suite, 'get_project', read_with_cache_attempt)
    try:
        if operation == 'execute':
            manager.execute(pid, command)
        elif operation == 'jump':
            manager.jump_to(pid, 0)
        else:
            getattr(manager, operation)(pid)
    finally:
        if worker.ident is not None:
            worker.join(10)
    assert done.is_set() and not worker.is_alive()
    assert not errors, errors
    current = original(pid)
    assert current['revision'] == baseline + 2
    assert len(current['clips']) == (1 if operation in ('execute', 'redo') else 0)
    assert suite.asset_preview_file(pid, aid, 'thumb') == thumbnail
    # Cache não cria entrada de edição; desfazer/refazer não perde o asset.
    assert len(manager.states(pid)['entries']) == 2
    if operation in ('execute', 'redo'):
        manager.undo(pid)
        assert not original(pid)['clips']
        manager.redo(pid)
        assert len(original(pid)['clips']) == 1
    else:
        manager.redo(pid)
        assert len(original(pid)['clips']) == 1
    assert suite.asset_preview_file(pid, aid, 'thumb') == thumbnail


def test_explicit_stale_revision_is_rejected_without_history(project):
    suite, pid, aid, manager, _ = project
    revision = suite.get_project(pid)['revision']
    suite.ensure_asset_previews(pid, aid)
    with pytest.raises(EditorSuiteError) as raised:
        manager.execute(pid, AddClipCommand(asset_id=aid, track='overlay'), revision=revision)
    assert raised.value.code == 'REVISION_CONFLICT'
    assert not suite.get_project(pid)['clips']
    assert not manager.can_undo(pid) and not manager.can_redo(pid)


def test_reusing_ready_preview_does_not_create_revision(project):
    suite, pid, aid, _, thumbnail = project
    suite.ensure_asset_previews(pid, aid)
    baseline = suite.get_project(pid)
    suite.ensure_asset_previews(pid, aid)
    suite.ensure_asset_previews(pid, aid)
    assert suite.get_project(pid) == baseline
    assert suite.asset_preview_file(pid, aid, 'thumb') == thumbnail


def test_failed_preview_without_metadata_change_does_not_create_revision(project):
    suite, pid, aid, _, thumbnail = project
    source, _ = suite.asset_path(pid, aid)
    # Exclusivamente a mídia da fixture: falha real do decoder, não mock.
    thumbnail.unlink()
    source.write_bytes(b'corrupt image fixture')
    baseline = suite.get_project(pid)
    suite.ensure_asset_previews(pid, aid)
    assert suite.get_project(pid) == baseline
    assert suite.asset_preview_file(pid, aid, 'thumb') is None
