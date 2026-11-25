"""Criacao pela janela QML: formato/FPS, persistencia e erros recuperaveis."""
import pytest
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

from desktop.controllers.project_controller import ProjectController
from tests.test_commands_desktop import stage as command_stage, evaluate, key


@pytest.fixture
def stage(tmp_path, monkeypatch):
    yield from command_stage.__wrapped__(tmp_path, monkeypatch)


def item(ui, name):
    found = ui['win'].findChild(QObject, name)
    assert found is not None, name
    return found


def click_confirm(ui):
    QTest.qWait(40)  # A abertura do formulario altera a geometria do cabecalho.
    button = item(ui, 'confirmProject')
    point = button.mapToScene(QPoint(round(button.width()/2), round(button.height()/2))).toPoint()
    QTest.mouseClick(ui['win'], Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(40)


def select_by_keyboard(ui, name, index):
    control = item(ui, name)
    control.forceActiveFocus()
    key(ui, Qt.Key_Home)
    for _ in range(index):
        key(ui, Qt.Key_Down)
    assert control.property('currentIndex') == index


@pytest.mark.parametrize('orientation,resolution,custom,fps,expected', [
    (0,0,None,'30',(1920,1080,30)),
    (1,0,None,'25',(1080,1920,25)),
    (1,1,None,'60',(2160,3840,60)),
    (2,4,(1440,1440),'29,97',(1440,1440,29.97)),
    (0,3,None,'24',(854,480,24)),
])
def test_create_project_format_through_qml_and_reopen(stage, orientation,resolution,custom,fps,expected):
    evaluate(stage, 'modoProjeto = "novo"')
    item(stage,'newProjectName').setProperty('text','Formato de projeto')
    select_by_keyboard(stage,'newProjectFormat',orientation)
    select_by_keyboard(stage,'newProjectResolution',resolution)
    if custom:
        item(stage,'newProjectWidth').setProperty('text',str(custom[0]))
        item(stage,'newProjectHeight').setProperty('text',str(custom[1]))
    item(stage,'newProjectFps').setProperty('text',fps)
    click_confirm(stage)
    controller = stage['projectController']
    pid = controller.currentProjectId
    assert pid and evaluate(stage,'modoProjeto') == ''
    settings = stage['suite'].get_project(pid)['settings']
    assert (settings['width'],settings['height'],settings['fps']) == expected
    # Outro controller relê o disco; não usa os valores editados no formulário.
    reopened = ProjectController(stage['suite'])
    assert reopened.openProject(pid)
    active = next(s for s in reopened.sequences if s['sequenceId']==reopened.activeSequenceId)
    assert tuple(active['settings'][k] for k in ['width','height','fps'])==expected
    assert not stage['warnings']


def test_invalid_fps_keeps_form_and_does_not_create_project(stage):
    evaluate(stage,'modoProjeto = "novo"')
    item(stage,'newProjectName').setProperty('text','FPS invalido')
    item(stage,'newProjectFps').setProperty('text','121')
    click_confirm(stage)
    assert evaluate(stage,'modoProjeto') == 'novo'
    assert 'FPS' in evaluate(stage,'lastError')
    assert not stage['suite'].list_projects(1,100)['items']


def test_create_failure_preserves_name_and_error_for_retry(stage, monkeypatch):
    evaluate(stage,'modoProjeto = "novo"')
    item(stage,'newProjectName').setProperty('text','Manter meu nome')
    original = stage['suite'].create_project
    def failure(_request):
        raise OSError('Disco indisponivel')
    monkeypatch.setattr(stage['suite'],'create_project',failure)
    click_confirm(stage)
    assert evaluate(stage,'modoProjeto')=='novo'
    assert item(stage,'newProjectName').property('text')=='Manter meu nome'
    assert 'Disco indisponivel' in evaluate(stage,'lastError')
    assert not stage['suite'].list_projects(1,100)['items']
    monkeypatch.setattr(stage['suite'],'create_project',original)
    click_confirm(stage)
    assert stage['projectController'].currentProjectId
    assert evaluate(stage,'modoProjeto')==''


def test_rename_failure_does_not_dismiss_form(stage, monkeypatch):
    controller = stage['projectController']
    pid = controller.createProject('Nome original')
    assert controller.openProject(pid)
    evaluate(stage,'modoProjeto = "renomear"')
    item(stage,'newProjectName').setProperty('text','Novo nome')
    def failure(*_args):
        raise OSError('Projeto indisponivel')
    monkeypatch.setattr(stage['suite'],'patch_project',failure)
    click_confirm(stage)
    assert evaluate(stage,'modoProjeto')=='renomear'
    assert 'Projeto indisponivel' in evaluate(stage,'lastError')
    assert stage['suite'].get_project(pid)['name']=='Nome original'
