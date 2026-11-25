"""Recuperação de projeto inválido por revisão íntegra, sem perder o original."""
import copy
import errno
import json

import pytest

from app.bootstrap import create_suite, shutdown_suite
from editor_core.common import EditorSuiteError
from editor_suite import ProjectCreate, ProjectPatch, ProjectLock


@pytest.fixture
def saved(tmp_path):
    suite = create_suite(tmp_path/'editor_suite')
    created = suite.create_project(ProjectCreate(name='Projeto recuperável'))
    pid = created['projectId']
    suite.patch_project(pid, ProjectPatch(expectedRevision=1, name='Última versão'))
    directory = suite.projects_root/pid
    valid = json.loads((directory/'project.json').read_text(encoding='utf-8'))
    yield suite, pid, directory, valid
    shutdown_suite(suite)


def damage(directory, data=b'{"interrompido":'):
    (directory/'project.json').write_bytes(data)
    return data


def test_projeto_invalido_continua_visivel(saved):
    suite, pid, directory, _ = saved
    before = damage(directory)
    items = suite.list_projects(1,100)['items']
    item = next(item for item in items if item['projectId'] == pid)
    assert item['needsRepair'] and item['recoveryAvailable']
    assert (directory/'project.json').read_bytes() == before


@pytest.mark.parametrize('invalid', [b'{', b'[]', b'\xff', b'{"projectId":"outro"}'])
def test_recuperar_preserva_original_e_revisao(saved, invalid):
    suite, pid, directory, valid = saved
    damage(directory,invalid)
    info = suite.project_recovery_info(pid)
    assert info['available'] and info['revision'] == 2
    assert not (directory/'recovery').exists()
    result = suite.recover_damaged_project(pid, info['token'])
    restored = json.loads((directory/'project.json').read_text(encoding='utf-8'))
    for key,value in valid.items():
        if key not in ('revision','updatedAt'):
            assert restored[key] == value
    assert restored['revision'] > valid['revision']
    assert result['project']['projectId'] == pid
    assert (directory/result['preservedRelativePath']).read_bytes() == invalid
    assert suite.get_project(pid)['name'] == 'Última versão'


@pytest.mark.parametrize('bad', ['json','identity','clips','reference','settings','nan','cycle'])
def test_ignora_backup_invalido_mais_novo(saved, bad):
    suite, pid, directory, valid = saved
    newer = copy.deepcopy(valid)
    newer['revision'] = 3
    if bad == 'identity': newer['projectId'] = 'outro'
    if bad == 'clips': newer['clips'] = 'invalido'
    if bad == 'reference':
        newer['clips'] = [{'clipId':'clip0001','track':'video','assetId':'ausente01','duration':2}]
    if bad == 'settings': newer['settings']['fps'] = 0
    if bad == 'nan': newer['settings']['fps'] = float('nan')
    if bad == 'cycle':
        newer['clips'] = [{'clipId':'clip0001','track':'video','sequenceId':'main',
            'sourceStart':0,'sourceEnd':1,'duration':1,'timelineStart':0}]
    (directory/'history/r000003.json').write_text('{' if bad == 'json' else json.dumps(newer),encoding='utf-8')
    damage(directory)
    info = suite.project_recovery_info(pid)
    assert info['available'] and info['revision'] == 2
    result = suite.recover_damaged_project(pid,info['token'])
    assert result['project']['name'] == valid['name']
    assert result['project']['revision'] > 3


def test_sem_backup_nao_altera_arquivo(saved):
    suite,pid,directory,_ = saved
    (directory/'history/r000002.json').write_text('{',encoding='utf-8')
    original = damage(directory)
    assert suite.project_recovery_info(pid)['available'] is False
    with pytest.raises(EditorSuiteError,match='versão válida'):
        suite.recover_damaged_project(pid,'qualquer')
    assert (directory/'project.json').read_bytes() == original
    assert not (directory/'recovery').exists()


@pytest.mark.parametrize('changed', ['current','history','healthy'])
def test_confere_estado_antes_de_substituir(saved,changed):
    suite,pid,directory,valid = saved
    damage(directory)
    info = suite.project_recovery_info(pid)
    if changed == 'current': damage(directory,b'{"alterado":')
    elif changed == 'healthy':
        (directory/'project.json').write_text(json.dumps(valid),encoding='utf-8')
    else:
        valid['name'] = 'Mudou após oferecer recuperação'
        (directory/'history/r000002.json').write_text(json.dumps(valid),encoding='utf-8')
    before = (directory/'project.json').read_bytes()
    with pytest.raises(EditorSuiteError):
        suite.recover_damaged_project(pid,info['token'])
    assert (directory/'project.json').read_bytes() == before
    assert not (directory/'recovery').exists()


@pytest.mark.parametrize('phase',['backup','replace'])
def test_falha_preserva_original_e_permite_repetir(saved,monkeypatch,phase):
    from editor_core import project_recovery as recovery
    suite,pid,directory,_ = saved
    original = damage(directory)
    info = suite.project_recovery_info(pid)
    with monkeypatch.context() as patch:
        def fail(*args): raise OSError(errno.ENOSPC,'disk full')
        patch.setattr(recovery,'_preserve_original' if phase == 'backup' else '_atomic_json',fail)
        with pytest.raises(OSError): suite.recover_damaged_project(pid,info['token'])
    assert (directory/'project.json').read_bytes() == original
    result = suite.recover_damaged_project(pid,info['token'])
    assert result['project']['projectId'] == pid


def test_recuperacao_respeita_trava(saved):
    suite,pid,directory,_ = saved
    suite.lock_project(pid,ProjectLock())
    damage(directory)
    other = create_suite(suite.root)
    try:
        info = other.project_recovery_info(pid)
        with pytest.raises(EditorSuiteError) as caught:
            other.recover_damaged_project(pid,info['token'])
        assert caught.value.code == 'PROJECT_LOCKED'
        assert not (directory/'recovery').exists()
    finally: shutdown_suite(other)


def test_projeto_ausente_recupera_do_historico(saved):
    suite,pid,directory,_ = saved
    (directory/'project.json').unlink()
    assert any(item['projectId'] == pid for item in suite.list_projects(1,100)['items'])
    info = suite.project_recovery_info(pid)
    restored = suite.recover_damaged_project(pid,info['token'])
    assert restored['project']['name'] == 'Última versão'
    assert restored['preservedRelativePath'] == ''


def test_projeto_saudavel_nao_oferece_reparo(saved):
    suite,pid,directory,_ = saved
    before = (directory/'project.json').read_bytes()
    assert suite.project_recovery_info(pid) == {}
    with pytest.raises(EditorSuiteError): suite.recover_damaged_project(pid,'qualquer')
    assert (directory/'project.json').read_bytes() == before


def test_midia_referenciada_e_historico_de_outra_sessao_preservados(saved):
    from copilot.task_groups import get_history
    suite,pid,directory,valid = saved
    media = directory/'media/fixture.bin'
    media.write_bytes('Mídia do usuário'.encode('utf-8'))
    valid['assets'] = [{'assetId':'asset0001','kind':'video','duration':5,
        'name':'Mídia','relativePath':'media/fixture.bin'}]
    valid['clips'] = [{'clipId':'clip0001','track':'video','trackId':'video','assetId':'asset0001',
        'sourceStart':0,'sourceEnd':5,'duration':5,'timelineStart':0}]
    valid['sequences'][0]['clips'] = copy.deepcopy(valid['clips'])
    (directory/'history/r000002.json').write_text(json.dumps(valid),encoding='utf-8')
    history = get_history(suite)
    history._undo[pid] = [{'label':'Estado anterior à falha'}]
    history._redo[pid] = [{'label':'Estado futuro inválido'}]
    history._undo['outro'] = [{'label':'Outro projeto'}]
    damage(directory)
    info = suite.project_recovery_info(pid)
    suite.recover_damaged_project(pid,info['token'])
    restored = suite.get_project(pid)
    assert restored['clips'] == valid['clips']
    assert restored['assets'][0]['assetId'] == 'asset0001'
    assert media.read_bytes() == 'Mídia do usuário'.encode('utf-8')
    assert not history.can_undo(pid) and not history.can_redo(pid)
    assert history.can_undo('outro')


def test_backup_alterado_durante_copia_nao_substitui_original(saved,monkeypatch):
    from editor_core import project_recovery as recovery
    suite,pid,directory,valid = saved
    original = damage(directory)
    info = suite.project_recovery_info(pid)
    preserve = recovery._preserve_original
    def changed(*args):
        path = preserve(*args)
        valid['name'] = 'Alterado durante preservação'
        (directory/'history/r000002.json').write_text(json.dumps(valid),encoding='utf-8')
        return path
    monkeypatch.setattr(recovery,'_preserve_original',changed)
    with pytest.raises(EditorSuiteError) as caught:
        suite.recover_damaged_project(pid,info['token'])
    assert caught.value.code == 'RECOVERY_CHANGED'
    assert (directory/'project.json').read_bytes() == original


def test_backup_copia_falha_no_fsync_mantem_arquivo(saved,monkeypatch):
    from editor_core import project_recovery as recovery
    suite,pid,directory,_ = saved
    original = damage(directory)
    info = suite.project_recovery_info(pid)
    with monkeypatch.context() as patch:
        def failed(*args): raise OSError(errno.ENOSPC,'disk full')
        patch.setattr(recovery.os,'fsync',failed)
        with pytest.raises(OSError): suite.recover_damaged_project(pid,info['token'])
    assert (directory/'project.json').read_bytes() == original
    assert not list((directory/'recovery').iterdir())
    assert suite.recover_damaged_project(pid,info['token'])['project']['projectId'] == pid
