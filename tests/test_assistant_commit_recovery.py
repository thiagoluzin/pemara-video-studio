"""No-op and failed history recording must report the actual persisted state."""
import pytest
from PySide6.QtGui import QGuiApplication
from editor_suite import EditorSuite,ProjectCreate,ProjectPatch,ClipCreate,EditorSuiteError
from desktop.controllers.copilot_controller import CopilotController
from copilot.task_groups import get_history
from editor_core.edit_commands import EditCommandManager,AddTextClipCommand
from copilot.autonomous import execute_plan

@pytest.fixture
def scene(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='Original'))['projectId']
    suite.add_clip(pid,ClipCreate(expectedRevision=1,track='text',text='Base',duration=1))
    ctl=CopilotController(suite);ctl.setProjectId(pid);history=get_history(suite);manager=EditCommandManager(suite,history)
    manager.execute(pid,AddTextClipCommand(text='Anterior',start=1,duration=1));history.undo(suite,pid)
    yield suite,pid,ctl,history
    suite.shutdown()

def packet(suite,pid,actions):
    revision=suite.get_project(pid)['revision'];job=suite._create_job(pid,'assistant','Deterministic planner')
    suite._update_job(job['jobId'],status='completed',result=dict(sourceRevision=revision,proposal=dict(actions=actions)))
    return dict(proposalId=job['jobId'],sourceRevision=revision,actions=actions)

@pytest.mark.parametrize('kind',['rename','net-zero','empty-effects'])
def test_assisted_noop_preserves_bytes_revision_redo_and_counter(scene,kind):
    suite,pid,ctl,history=scene;cid=suite.get_project(pid)['clips'][0]['clipId']
    actions=([dict(type='rename_project',name='Original')] if kind=='rename' else
        [dict(type='rename_project',name='Temporary'),dict(type='rename_project',name='Original')] if kind=='net-zero' else
        [dict(type='clear_effects',clipId=cid)])
    ctl._proposal=packet(suite,pid,actions);before=suite._project_path(pid).read_bytes();mtime=suite._project_path(pid).stat().st_mtime_ns;stack=history.capture_stack(pid)
    assert ctl.applyProposal() and not ctl.proposal
    assert suite._project_path(pid).read_bytes()==before and suite._project_path(pid).stat().st_mtime_ns==mtime
    assert history.capture_stack(pid)==stack and history.can_redo(pid)
    assert any('Nenhuma alteração necessária' in m['text'] for m in ctl.messages) and not any('Ctrl+Z' in m['text'] for m in ctl.messages)

@pytest.mark.parametrize('after_append',[False,True])
def test_failed_history_rolls_back_model_and_restores_previous_stack(scene,monkeypatch,after_append):
    suite,pid,ctl,history=scene;before=suite.get_edit_state(pid);stack=history.capture_stack(pid)
    ctl._proposal=packet(suite,pid,[dict(type='rename_project',name='Changed'),dict(type='add_text',text='Temporary',start=2,duration=1)])
    original=history.commit;errors=[];refresh=[];ctl.errorOccurred.connect(errors.append);ctl.projectChangedExternally.connect(lambda:refresh.append(True))
    def fail(*args,**kwargs):
        if after_append:original(*args,**kwargs)
        raise RuntimeError('Controlled history failure')
    monkeypatch.setattr(history,'commit',fail)
    assert not ctl.applyProposal();after=suite.get_edit_state(pid)
    assert after['name']==before['name'] and after['clips']==before['clips'] and after['revision']==before['revision']+2
    assert history.capture_stack(pid)==stack and history.can_redo(pid) and refresh==[True]
    assert errors and 'Alterações revertidas' in errors[-1] and not any('Ctrl+Z' in m['text'] for m in ctl.messages)

def test_failed_rollback_preserves_partial_model_and_blocks_unsafe_history(scene,monkeypatch):
    suite,pid,ctl,history=scene;stack=history.capture_stack(pid);errors=[];ctl.errorOccurred.connect(errors.append)
    ctl._proposal=packet(suite,pid,[dict(type='rename_project',name='Changed')])
    def fail(*args,**kwargs):raise RuntimeError('Controlled history failure')
    def refused(*args,**kwargs):raise EditorSuiteError('RESTORE_DENIED','Controlled restore refusal',409)
    monkeypatch.setattr(history,'commit',fail);monkeypatch.setattr(suite,'restore_project',refused)
    assert not ctl.applyProposal() and suite.get_project(pid)['name']=='Changed'
    current=history.capture_stack(pid)
    assert current['undo']==stack['undo'] and current['redo']==stack['redo'] and not history.can_undo(pid) and not history.can_redo(pid)
    before=suite._project_path(pid).read_bytes()
    for action in (history.undo,history.redo):
        with pytest.raises(EditorSuiteError) as exc:action(suite,pid)
        assert exc.value.code=='HISTORY_RECOVERY_REQUIRED'
    assert suite._project_path(pid).read_bytes()==before and errors and 'Reversão automática não concluída' in errors[-1] and 'RESTORE_DENIED' in errors[-1]
    ctl._proposal=packet(suite,pid,[dict(type='rename_project',name='Must not apply over blocked history')])
    assert not ctl.applyProposal() and 'HISTORY_RECOVERY_REQUIRED' in errors[-1] and suite._project_path(pid).read_bytes()==before

def test_extra_revision_refuses_rollback_without_overwriting_independent_work(scene,monkeypatch):
    suite,pid,ctl,history=scene;ctl._proposal=packet(suite,pid,[dict(type='rename_project',name='Changed')]);original=suite.apply_assistant_proposal;errors=[];ctl.errorOccurred.connect(errors.append)
    def changed(*args,**kwargs):
        result=original(*args,**kwargs)
        suite.patch_project(pid,ProjectPatch(expectedRevision=result['project']['revision'],name='Independent'))
        raise RuntimeError('Controlled post-commit failure')
    monkeypatch.setattr(suite,'apply_assistant_proposal',changed)
    assert not ctl.applyProposal() and suite.get_project(pid)['name']=='Independent'
    assert 'ROLLBACK_CONFLICT' in errors[-1] and not history.can_redo(pid)

@pytest.mark.parametrize('net_zero',[False,True])
def test_autonomous_noop_has_no_phantom_history(scene,net_zero):
    suite,pid,_,history=scene;before=suite.get_project(pid);count=len(history._undo.get(pid,[]));redo=list(history._redo[pid])
    plan=([dict(tool='rename_project',args=dict(name='Temporary'))] if net_zero else [])+[dict(tool='rename_project',args=dict(name='Original'))]
    result=execute_plan(suite,pid,plan)
    assert result['ok'] and not result['historyRecorded'] and suite.get_project(pid)['name']=='Original'
    assert len(history._undo.get(pid,[]))==count and history._redo[pid]==redo
    if not net_zero:assert suite.get_project(pid)['revision']==before['revision']

def test_legacy_direct_assist_noop_uses_same_transaction_without_network(scene,monkeypatch):
    import json,urllib.request
    from editor_suite import AssistantCreate
    suite,pid,_,_=scene;before=suite._project_path(pid).read_bytes()
    monkeypatch.setattr(suite,'_ollama_models',lambda:['qa'])
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self):return json.dumps(dict(message=dict(content=json.dumps(dict(reply='Same',summary='Same',actions=[dict(type='rename_project',name='Original')]))))).encode()
    monkeypatch.setattr(urllib.request,'urlopen',lambda *args,**kwargs:Response())
    result=suite.assist(pid,AssistantCreate(expectedRevision=suite.get_project(pid)['revision'],instruction='Renomear para Original',model='qa',apply=True))
    assert result['ok'] and not result['applied'] and suite._project_path(pid).read_bytes()==before

@pytest.mark.parametrize('target,applied',[('Original',False),('Changed',True)])
def test_ai_bridge_direct_assist_uses_same_transaction_without_network(tmp_path,monkeypatch,target,applied):
    from types import SimpleNamespace
    import ai_bridge
    from config import AiSettings
    from editor_suite import AssistantCreate
    suite=ai_bridge.PemaraEditorSuite(tmp_path/'bridge');pid=suite.create_project(ProjectCreate(name='Original'))['projectId']
    settings=AiSettings(mode='local',provider='local-openai',model='qa')
    class Provider:
        def __init__(self,settings):self.settings=settings
        def chat_json(self,messages):return dict(reply='Same',summary='Same',actions=[dict(type='rename_project',name=target)])
    decision=SimpleNamespace(requires_review=False,high_risk=False,needs_transcript=False,max_tokens=1024,max_actions=20,short_circuit=False,complexity='trivial',to_dict=lambda:dict(via='qa-local'))
    monkeypatch.setattr(ai_bridge,'load_config',lambda:SimpleNamespace(initialized=True,ai=settings))
    monkeypatch.setattr(ai_bridge,'is_configured',lambda *_:True);monkeypatch.setattr(ai_bridge,'build_provider',Provider)
    monkeypatch.setattr(ai_bridge,'triage_edit_request',lambda *args,**kwargs:decision)
    suite._model_cache.update(models=['qa'],at=__import__('time').time())
    try:
        before=suite._project_path(pid).read_bytes();result=suite.assist(pid,AssistantCreate(expectedRevision=1,instruction='Renomear para Original',model='qa',apply=True))
        assert result['ok'] and result['applied'] is applied and not result['requiresReview'] and suite.get_project(pid)['name']==target
        if not applied:assert suite._project_path(pid).read_bytes()==before
    finally:suite.shutdown()

def test_qml_history_disables_replay_and_explains_preserved_blocked_entries(scene):
    from pathlib import Path
    from PySide6.QtCore import QUrl,QCoreApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent
    from PySide6.QtQuick import QQuickWindow
    from desktop.controllers.timeline_controller import TimelineController
    suite,pid,_,history=scene;timeline=TimelineController(suite);timeline.setProjectId(pid)
    history.block(pid,'Histórico preservado e bloqueado; confira o projeto e reabra o aplicativo.');timeline.refresh()
    engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/HistoryPanel.qml')))
    panel=component.createWithInitialProperties(dict(timeline=timeline));assert panel is not None,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(600,600);panel.setParentItem(window.contentItem());panel.setWidth(600);panel.setHeight(600);window.show()
    for _ in range(8):QCoreApplication.processEvents()
    def find(node,name):
        if node.objectName()==name:return node
        for child in node.childItems() if hasattr(node,'childItems') else []:
            found=find(child,name)
            if found is not None:return found
        return None
    notice=find(panel,'historyRecoveryNotice');assert notice is not None and 'bloqueado' in notice.property('text')
    assert not find(panel,'historyUndo').property('enabled') and not find(panel,'historyRedo').property('enabled')
    assert history.states(pid)['entries'] and history.states(pid)['recoveryMessage']
    window.close();panel.deleteLater();QCoreApplication.processEvents()
