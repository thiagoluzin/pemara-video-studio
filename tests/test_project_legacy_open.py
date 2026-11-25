"""Abertura legada não pode admitir formato inválido ou sobrescrever versão futura."""
import json

import pytest
from PySide6.QtGui import QGuiApplication
from app.bootstrap import create_suite, shutdown_suite
from desktop.controllers.project_controller import ProjectController
from editor_suite import EditorSuiteError, ProjectCreate, ProjectPatch

@pytest.fixture
def saved(tmp_path):
    suite = create_suite(tmp_path/'editor_suite')
    made = suite.create_project(ProjectCreate(name='Legado com acentos',width=640,height=360,fps=25))
    path = suite._project_path(made['projectId'])
    yield suite, made['projectId'], path
    shutdown_suite(suite)

def write(path, edit):
    doc = json.loads(path.read_bytes())
    edit(doc)
    path.write_text(json.dumps(doc,ensure_ascii=False),encoding='utf-8')
    return path.read_bytes()

@pytest.mark.parametrize('schema_present',[False,True])
def test_legacy_flat_opens_without_rewriting(saved,schema_present):
    suite,pid,path = saved
    def flatten(doc):
        for key in ('sequences','activeSequenceId','tracks','submixes'):
            doc.pop(key,None)
        if not schema_present:
            doc.pop('schemaVersion',None)
        doc['legacyNote'] = 'metadado conservado'
    before = write(path,flatten)
    opened = suite.get_project(pid)
    assert opened['settings']['width'] == 640 and opened['settings']['fps'] == 25
    assert opened['legacyNote'] == 'metadado conservado' and opened['sequences']
    assert path.read_bytes() == before

@pytest.mark.parametrize('version',[999,0,True,'1'])
def test_unknown_schema_is_rejected_without_writing(saved,version):
    suite,pid,path = saved
    before = write(path,lambda doc:doc.update(schemaVersion=version))
    with pytest.raises(EditorSuiteError) as error:
        suite.get_project(pid)
    assert error.value.code == 'PROJECT_VERSION_UNSUPPORTED' and 'versão' in str(error.value).lower()
    assert path.read_bytes() == before

@pytest.mark.parametrize('field,value',[('width',0),('height',True),('fps',0),('fps',float('nan')),('width',640.5)])
def test_invalid_legacy_format_is_rejected_without_writing(saved,field,value):
    suite,pid,path = saved
    before = write(path,lambda doc:doc['settings'].update({field:value}))
    with pytest.raises(EditorSuiteError) as error:
        suite.get_project(pid)
    assert error.value.code == 'CORRUPT_STATE' and 'formato' in str(error.value).lower()
    assert path.read_bytes() == before

def test_unsupported_schema_preserves_current_and_does_not_offer_repair(saved):
    _app = QGuiApplication.instance() or QGuiApplication([])
    suite,pid,path = saved
    healthy = suite.create_project(ProjectCreate(name='Aberto saudável'))['projectId']
    controller = ProjectController(suite)
    errors,repairs = [],[]
    controller.errorOccurred.connect(errors.append)
    controller.repairRequested.connect(lambda:repairs.append(True))
    try:
        assert controller.openProject(healthy)
        before = write(path,lambda doc:doc.update(schemaVersion=999))
        assert not controller.openProject(pid)
        assert controller.currentProjectId == healthy and not repairs
        assert errors and 'versão' in errors[-1].lower()
        assert path.read_bytes() == before
    finally:
        controller.shutdown()

def test_boolean_schema_backup_is_not_valid(saved):
    suite,pid,path = saved
    updated = suite.patch_project(pid, ProjectPatch(expectedRevision=1, name='Backup real'))
    revision = updated['revision']
    backup = path.parent/'history'/f'r{revision:06d}.json'
    before = write(backup,lambda doc:doc.update(schemaVersion=True))
    assert all(item['revision'] != revision for item in suite.list_history(pid)['items'])
    assert backup.read_bytes() == before
