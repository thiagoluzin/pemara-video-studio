"""Painéis vivos: destaque, retorno, persistência, foco e recuperação offscreen."""
import json
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from desktop.controllers.workspace_controller import WorkspaceController, DEFAULT_GEOMETRY
from tests.test_commands_desktop import stage as stage, project, evaluate


def wait(predicate):
    for _ in range(150):
        if predicate():return
        QTest.qWait(20)
    assert predicate()


def test_detach_close_layout_restore_and_text_focus_preserve_project(stage):
    ctl=project(stage);workspace=stage['projectController'].workspace
    win=stage['win'];suite=stage['suite'];pid=stage['projectController'].currentProjectId
    original=suite.get_project(pid)
    library=win.findChild(QObject,'libraryPane');host=win.findChild(QObject,'libraryHost')
    assert host and library
    original_window=library.window();decoder=stage['playerController']._player
    assert evaluate(stage,'executeCommand("view.layouts")')
    assert evaluate(stage,'layoutDialog.visible')
    evaluate(stage,'layoutDialog.close()')
    assert workspace.setDetached('library',True)
    wait(lambda:library.window()!=original_window)
    floating=library.window()
    assert floating.isVisible() and floating.objectName()=='libraryFloatingWindow'
    assert stage['playerController']._player is decoder
    assert suite.get_project(pid)['clips']==original['clips']
    floating.resize(420,500)
    QTest.qWait(250)
    assert workspace.saveLayout('Meu destaque',{'tools':7,'monitor':0})
    saved=WorkspaceController(suite)
    assert saved.panels['library']['detached']
    assert 'Meu destaque' in saved.layouts
    search=win.findChild(QObject,'mediaSearch');assert search
    floating.requestActivate();search.forceActiveFocus()
    wait(lambda:workspace.textInputActive)
    ctl.setPlayhead(1)
    history=ctl.historyIndex
    QTest.keyClick(floating,Qt.Key_S)
    QTest.qWait(40)
    assert search.property('text')=='s'
    assert ctl.historyIndex==history and len(suite.get_project(pid)['clips'])==1
    floating.close()
    wait(lambda:library.window()==original_window)
    assert not workspace.panels['library']['detached']
    assert workspace.applyLayout('Meu destaque')
    wait(lambda:library.window()!=original_window)
    assert evaluate(stage,'abaFerramentas')==7
    assert suite.get_project(pid)['clips']==original['clips']
    assert workspace.resetLayout()
    wait(lambda:library.window()==original_window)
    assert workspace.geometry==DEFAULT_GEOMETRY
    assert not [w for w in stage['warnings'] if 'PanelHost' in w or 'LayoutDialog' in w],stage['warnings']


def test_geometry_save_preserves_layouts_and_recovers_removed_screen(stage):
    suite=stage['suite'];workspace=stage['projectController'].workspace
    assert workspace.saveWindow('tools',2700,200,600,800)
    assert workspace.setDetached('tools',True)
    assert workspace.saveLayout('Segunda tela',{'tools':3,'monitor':1})
    assert workspace.saveGeometry(.25,.3,.4)
    recovered=WorkspaceController.fitWindow({'x':2700,'y':200,'width':600,'height':800},[(0,0,1366,768)])
    assert recovered['x']==0 and recovered['y']==0 and recovered['height']==768
    fresh=WorkspaceController(suite)
    assert fresh.panels['tools']['detached']
    assert 'Segunda tela' in fresh.layouts
    assert fresh.geometry=={'library':.25,'inspector':.3,'timeline':.4}
    assert fresh.applyLayout('Segunda tela')
    assert fresh.resetLayout()


def test_legacy_boolean_migration_and_corrupt_preferences(stage):
    from editor_suite import WorkspaceSave
    suite=stage['suite']
    suite.save_workspace(WorkspaceSave(name='Legado',layout={'media':False,'timeline':False,'qc':False}))
    fresh=WorkspaceController(suite)
    assert not fresh.panels['library']['visible'] and not fresh.panels['timeline']['visible']
    assert not fresh.legacyVisible('qc')
    assert 'Legado' in fresh.layouts
    assert fresh.saveGeometry(.2,.3,.4)
    assert WorkspaceController(suite).panels['library']['visible'] is False
    path=suite.root/'desktop_layout.json'
    data=json.loads(path.read_bytes());data['panels']['tools']['x']='NaN';path.write_text(json.dumps(data))
    assert WorkspaceController(suite).windowGeometry('tools')['width']>=260


@pytest.mark.parametrize('key,name',[('tools','toolsPane'),('timeline','timeline'),('monitors','sourceMonitor')])
def test_each_group_moves_without_recreation_and_main_close_preserves_state(stage,key,name):
    project(stage)
    workspace=stage['projectController'].workspace
    item=stage['win'].findChild(QObject,name);assert item
    original=item.window()
    assert workspace.setDetached(key,True)
    wait(lambda:item.window()!=original)
    window=item.window()
    assert window.isVisible()
    assert workspace.saveLayout('Destaque',{'tools':0,'monitor':0})
    workspace.beginShutdown()
    wait(lambda:not window.isVisible())
    assert WorkspaceController(stage['suite']).panels[key]['detached']


def test_full_reset_collapses_detached_host_and_persists_tabs_on_close(stage):
    project(stage);workspace=stage['projectController'].workspace;win=stage['win']
    host=win.findChild(QObject,'libraryHost');tools=win.findChild(QObject,'toolsHost')
    library=win.findChild(QObject,'libraryPane');original_window=library.window()
    before=stage['suite']._project_path(stage['projectController'].currentProjectId).read_bytes()
    assert workspace.setDetached('library',True)
    wait(lambda:not host.isVisible())
    floating=library.window();assert floating!=original_window and floating.isVisible()
    previous=workspace.geometry
    assert workspace.saveDockSizes({'library':0,'monitor':700,'inspector':300},{'timeline':300,'workspace':500})
    assert workspace.geometry['library']==previous['library']
    assert workspace.setPanelVisible('tools',False)
    assert not tools.isVisible()
    assert evaluate(stage,'executeCommand("view.reset_layout")')
    wait(lambda:host.isVisible() and tools.isVisible())
    assert library.window()==original_window and not floating.isVisible()
    evaluate(stage,'abaFerramentas=8; abaMonitor=1')
    win.close()
    restored=WorkspaceController(stage['suite'])
    assert restored.uiState=={'tools':8,'monitor':1}
    assert stage['suite']._project_path(stage['projectController'].currentProjectId).read_bytes()==before


def test_saved_layout_validation_delete_and_corrupt_ui_preserve_project(stage):
    workspace=stage['projectController'].workspace;suite=stage['suite']
    project(stage);path=suite._project_path(stage['projectController'].currentProjectId);before=path.read_bytes()
    assert not workspace.saveLayout('Audio',{'tools':8,'monitor':0})
    assert workspace.applyLayout('Audio') and workspace.uiState['tools']==8
    assert not workspace.removeLayout('Audio')
    assert workspace.saveLayout('Completo',{'tools':'bad','monitor':float('nan')})
    assert workspace.applyLayout('Completo') and workspace.uiState=={'tools':0,'monitor':0}
    assert workspace.isCustomLayout('Completo') and workspace.removeLayout('Completo')
    assert 'Completo' not in WorkspaceController(suite).layouts
    data=json.loads(workspace._path.read_bytes());data['ui']={'tools':{},'monitor':float('inf')}
    workspace._path.write_text(json.dumps(data))
    assert WorkspaceController(suite).uiState=={'tools':0,'monitor':0}
    assert path.read_bytes()==before


def test_saved_layout_using_factory_name_is_migrated_without_loss(stage):
    suite=stage['suite'];workspace=stage['projectController'].workspace
    panels=workspace.panels;panels['library']['visible']=False
    old={'geometry':dict(DEFAULT_GEOMETRY),'panels':panels,'ui':{'tools':7,'monitor':1},'flags':{}}
    workspace._path.write_text(json.dumps({'layouts':{'Audio':old}}),encoding='utf-8')
    fresh=WorkspaceController(suite)
    assert fresh.applyLayout('Audio (importado)')
    assert fresh.uiState=={'tools':7,'monitor':1} and not fresh.panels['library']['visible']
    assert fresh.applyLayout('Audio') and fresh.uiState['tools']==8
    reloaded=WorkspaceController(suite)
    assert 'Audio (importado)' in reloaded.layouts and 'Audio (importado 2)' not in reloaded.layouts
