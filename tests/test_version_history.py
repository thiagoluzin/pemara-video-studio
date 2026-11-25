"""Item 275: historico de revisoes do projeto (nucleo, sem FFmpeg)."""

from __future__ import annotations

import os
import json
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
from editor_suite import ProjectCreate, ProjectPatch, VersionRestore  # noqa: E402


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def test_lista_e_restaura_revisao(suite):
    pid = suite.create_project(ProjectCreate(name="HIST"))["projectId"]
    suite.patch_project(
        pid, ProjectPatch(expectedRevision=_rev(suite, pid), name="Primeiro")
    )
    suite.patch_project(
        pid, ProjectPatch(expectedRevision=_rev(suite, pid), name="Segundo")
    )
    historico = suite.list_history(pid)
    assert historico["count"] >= 2
    assert historico["items"][0]["revision"] >= 3

    projeto = suite.restore_revision(
        pid, VersionRestore(expectedRevision=_rev(suite, pid), revision=2)
    )
    assert projeto["name"] == "Primeiro"
    # A restauracao vira uma revisao NOVA (nao reescreve a antiga).
    assert int(projeto["revision"]) > 2
    assert suite.get_project(pid)["name"] == "Primeiro"


def test_explain_changes_resume_a_ultima_revisao(suite):
    pid = suite.create_project(ProjectCreate(name="EXP"))["projectId"]
    suite.patch_project(
        pid, ProjectPatch(expectedRevision=_rev(suite, pid), name="Antes")
    )
    suite.patch_project(
        pid, ProjectPatch(expectedRevision=_rev(suite, pid), name="Depois")
    )
    info = suite.explain_changes(pid)
    assert info["fromRevision"] < info["toRevision"]
    assert any(c["type"] == "name" for c in info["changes"]), info


def test_explain_changes_sem_revisao_anterior(suite):
    pid = suite.create_project(ProjectCreate(name="EXP2"))["projectId"]
    info = suite.explain_changes(pid)
    assert info["changes"] == []
    assert info["fromRevision"] is None


def test_revisao_inexistente_e_recusada(suite):
    pid = suite.create_project(ProjectCreate(name="HIST2"))["projectId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.restore_revision(
            pid, VersionRestore(expectedRevision=_rev(suite, pid), revision=999)
        )
    assert caught.value.code == "VERSION_NOT_FOUND"


def test_historico_podado_no_limite(suite):
    pid = suite.create_project(ProjectCreate(name="HIST3"))["projectId"]
    for indice in range(25):
        suite.patch_project(
            pid,
            ProjectPatch(expectedRevision=_rev(suite, pid), name=f"n{indice}"),
        )
    # O limite e 20: o mais antigo guardado nao e a revisao 2.
    historico = suite.list_history(pid)
    assert historico["count"] <= 20
    assert min(item["revision"] for item in historico["items"]) > 2


@pytest.fixture(params=['truncated', 'utf8', 'identity', 'fps', 'revision', 'clips', 'schema', 'metadata_nan'])
def damaged_history(suite, request):
    project = suite.create_project(ProjectCreate(name='Before'))
    pid = project['projectId']
    path = suite._project_path(pid)
    snapshot = json.loads(path.read_bytes())
    suite.patch_project(pid, ProjectPatch(expectedRevision=project['revision'], name='Current'))
    if request.param == 'identity':
        snapshot['projectId'] = 'unrelated-project'
    elif request.param == 'fps':
        snapshot['settings']['fps'] = 0
    elif request.param == 'revision':
        snapshot['revision'] = 99
    elif request.param == 'clips':
        snapshot['clips'] = ['not a clip']
    elif request.param == 'schema':
        snapshot['schemaVersion'] = 999
    elif request.param == 'metadata_nan':
        snapshot['metadata'] = {'invalidNumber': float('nan')}
    data = json.dumps(snapshot).encode('utf-8')
    if request.param == 'truncated':
        data = b'{"interrupted":'
    elif request.param == 'utf8':
        data = b'\xff\xfe'
    backup = suite._history_dir(pid) / 'r000001.json'
    backup.write_bytes(data)
    return pid, path, backup


def test_invalid_backup_is_not_offered_and_current_stays_intact(suite, damaged_history):
    pid, path, backup = damaged_history
    original, damaged = path.read_bytes(), backup.read_bytes()
    result = suite.list_history(pid)
    assert [item['revision'] for item in result['items']] == [2]
    assert path.read_bytes() == original
    assert backup.read_bytes() == damaged


def test_restore_invalid_backup_preserves_all_project_files(suite, damaged_history):
    pid, path, backup = damaged_history
    before = {str(p.relative_to(path.parent)): p.read_bytes() for p in path.parent.rglob('*') if p.is_file()}
    with pytest.raises(EditorSuiteError) as caught:
        suite.restore_revision(pid, VersionRestore(expectedRevision=2, revision=1))
    assert caught.value.code == 'VERSION_INVALID'
    assert 'inválid' in str(caught.value).lower()
    after = {str(p.relative_to(path.parent)): p.read_bytes() for p in path.parent.rglob('*') if p.is_file()}
    assert after == before
    assert suite.get_project(pid)['name'] == 'Current'


def test_change_summary_skips_invalid_previous_backup(suite, damaged_history):
    pid, path, backup = damaged_history
    original, damaged = path.read_bytes(), backup.read_bytes()
    result = suite.explain_changes(pid)
    assert result['fromRevision'] is None
    assert result['toRevision'] == 2
    assert result['changes'] == []
    assert path.read_bytes() == original
    assert backup.read_bytes() == damaged


def saved_pair(suite):
    created = suite.create_project(ProjectCreate(name='Antes'))
    pid = created['projectId']
    suite.patch_project(pid, ProjectPatch(expectedRevision=1, name='Versão anterior'))
    suite.patch_project(pid, ProjectPatch(expectedRevision=2, name='Versão atual'))
    return pid, suite._project_path(pid), suite._history_dir(pid) / 'r000002.json'


def test_list_history_has_name_and_snapshot_identity(suite):
    pid, _, _ = saved_pair(suite)
    rows = suite.list_history(pid)['items']
    assert [row['name'] for row in rows] == ['Versão atual', 'Versão anterior']
    assert all(len(row['snapshotToken']) == 64 for row in rows)
    assert rows[0]['snapshotToken'] != rows[1]['snapshotToken']


def test_restore_preserves_current_project_bytes(suite):
    pid, path, _ = saved_pair(suite)
    original = path.read_bytes()
    result = suite.restore_revision(pid, VersionRestore(expectedRevision=3, revision=2))
    assert (path.parent / result['preservedRelativePath']).read_bytes() == original
    assert result['name'] == 'Versão anterior'
    assert result['revision'] == 4


def test_changed_snapshot_is_refused_before_writing(suite):
    pid, path, backup = saved_pair(suite)
    row = next(row for row in suite.list_history(pid)['items'] if row['revision'] == 2)
    data = json.loads(backup.read_bytes())
    data['name'] = 'Backup alterado depois da escolha'
    backup.write_text(json.dumps(data), encoding='utf-8')
    original = path.read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.restore_revision(pid, VersionRestore(expectedRevision=3, revision=2,
            expectedSnapshotToken=row['snapshotToken']))
    assert error.value.code == 'VERSION_CHANGED'
    assert path.read_bytes() == original
    assert not (path.parent / 'recovery').exists()


def test_preservation_failure_keeps_current_and_allows_retry(suite, monkeypatch):
    from editor_core import project_recovery
    pid, path, _ = saved_pair(suite)
    original = path.read_bytes()
    def denied(*args, **kwargs):
        raise PermissionError('Preservação recusada')
    with monkeypatch.context() as patch:
        patch.setattr(project_recovery, '_preserve_original', denied)
        with pytest.raises(PermissionError):
            suite.restore_revision(pid, VersionRestore(expectedRevision=3, revision=2))
        assert path.read_bytes() == original
    result = suite.restore_revision(pid, VersionRestore(expectedRevision=3, revision=2))
    assert (path.parent / result['preservedRelativePath']).read_bytes() == original


def test_snapshot_changed_while_archiving_keeps_main(suite, monkeypatch):
    from editor_core import project_recovery
    pid, path, backup = saved_pair(suite)
    original = path.read_bytes()
    preserve = project_recovery._preserve_original
    def changed(*args, **kwargs):
        result = preserve(*args, **kwargs)
        data = json.loads(backup.read_bytes())
        data['name'] = 'Backup mudou durante a cópia'
        backup.write_text(json.dumps(data), encoding='utf-8')
        return result
    monkeypatch.setattr(project_recovery, '_preserve_original', changed)
    with pytest.raises(EditorSuiteError) as error:
        suite.restore_revision(pid, VersionRestore(expectedRevision=3, revision=2))
    assert error.value.code == 'VERSION_CHANGED'
    assert path.read_bytes() == original
    assert next((path.parent / 'recovery').glob('*.json')).read_bytes() == original


def test_restore_uses_new_revision_without_overwriting_existing_backup(suite):
    pid, path, backup = saved_pair(suite)
    future = json.loads(backup.read_bytes())
    future['revision'] = 50
    future_file = backup.parent / 'r000050.json'
    future_file.write_text(json.dumps(future), encoding='utf-8')
    before = future_file.read_bytes()
    result = suite.restore_revision(pid, VersionRestore(expectedRevision=3, revision=2))
    assert result['revision'] == 51
    assert future_file.read_bytes() == before
