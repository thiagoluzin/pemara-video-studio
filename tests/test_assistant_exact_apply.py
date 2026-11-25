"""Stored reviewed plans must commit entirely with ordinary edit refusals."""
from pathlib import Path
import copy
import pytest
from PySide6.QtGui import QGuiApplication
from editor_suite import (EditorSuite,ProjectCreate,ProjectPatch,ClipCreate,ClipPatch,TrackPatch,
                          AssistantAction,AssistantApply,EditorSuiteError)
from desktop.controllers.copilot_controller import CopilotController
from copilot.task_groups import get_history

@pytest.fixture
def scene(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='Reviewed'))['projectId']
    p=suite.add_clip(pid,ClipCreate(expectedRevision=1,track='text',text='Original',duration=2))
    yield suite,pid,p['clips'][0]['clipId']
    suite.shutdown()

def proposal(suite,pid,actions):
    p=suite.get_project(pid);job=suite._create_job(pid,'assistant','Deterministic QA proposal')
    suite._update_job(job['jobId'],status='completed',result=dict(sourceRevision=p['revision'],proposal=dict(actions=copy.deepcopy(actions))))
    return dict(proposalId=job['jobId'],sourceRevision=p['revision'],actions=copy.deepcopy(actions))

def apply(suite,pid,packet):
    return suite.apply_assistant_proposal(pid,AssistantApply(expectedRevision=packet['sourceRevision'],proposalId=packet['proposalId'],actions=[AssistantAction(**a) for a in packet['actions']]))

@pytest.mark.parametrize('lock',['clip','track'])
def test_locked_target_refuses_entire_stored_plan_and_disk_is_identical(scene,lock):
    suite,pid,cid=scene;p=suite.get_project(pid)
    if lock=='clip':suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],locked=True))
    else:suite.patch_track(pid,'text',TrackPatch(expectedRevision=p['revision'],locked=True))
    packet=proposal(suite,pid,[dict(type='rename_project',name='Should not persist'),dict(type='delete_clip',clipId=cid)])
    before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError,match='trav') as exc:apply(suite,pid,packet)
    assert exc.value.code in ('CLIP_LOCKED','TRACK_LOCKED') and suite._project_path(pid).read_bytes()==before

def test_second_delete_refuses_without_saving_first_delete(scene):
    suite,pid,cid=scene;packet=proposal(suite,pid,[dict(type='delete_clip',clipId=cid)]*2);before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:apply(suite,pid,packet)
    assert exc.value.code=='CLIP_NOT_FOUND' and suite._project_path(pid).read_bytes()==before

@pytest.mark.parametrize('invalid',[dict(type='voar'),dict(type='add_text',text='X',shell='ignored before')])
def test_raw_planner_response_never_silently_discards_action_or_field(scene,invalid):
    suite,pid,_=scene;before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:suite._validate_assistant_actions(dict(actions=[dict(type='rename_project',name='Valid'),invalid]))
    assert exc.value.code=='LLM_INVALID_RESPONSE' and suite._project_path(pid).read_bytes()==before

def test_short_text_duration_and_position_are_applied_exactly_in_one_revision(scene):
    suite,pid,_=scene;packet=proposal(suite,pid,[dict(type='rename_project',name='Exact'),dict(type='add_text',text='Curto',start=1.25,duration=.1)])
    after=apply(suite,pid,packet)['project'];clip=next(c for c in after['clips'] if c['text']=='Curto')
    assert after['revision']==packet['sourceRevision']+1 and after['name']=='Exact' and clip['duration']==.1 and clip['timelineStart']==1.25

@pytest.mark.parametrize('bad',[dict(type='set_volume'),dict(type='move_clip',order=1),dict(type='set_effect',effectType='voar',effectValue=1),dict(type='add_transition'),dict(type='set_speed',speed=2)])
def test_inapplicable_action_refuses_whole_plan_without_defaulting_or_skipping(scene,bad):
    suite,pid,cid=scene;bad=dict(bad,clipId=cid);packet=proposal(suite,pid,[dict(type='rename_project',name='Do not save'),bad]);before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError):apply(suite,pid,packet)
    assert suite._project_path(pid).read_bytes()==before

def test_stale_current_revision_preserves_manual_edit_and_proposal(scene):
    suite,pid,_=scene;packet=proposal(suite,pid,[dict(type='rename_project',name='AI')]);suite.patch_project(pid,ProjectPatch(expectedRevision=packet['sourceRevision'],name='Manual'))
    controller=CopilotController(suite);controller.setProjectId(pid);controller._proposal=packet;errors=[];controller.errorOccurred.connect(errors.append);before=suite._project_path(pid).read_bytes()
    assert not controller.applyProposal() and controller.proposal==packet and errors and 'REVISION_CONFLICT' in errors[-1]
    assert suite._project_path(pid).read_bytes()==before and not get_history(suite).can_undo(pid)

def test_tampered_review_packet_is_refused_before_any_edit(scene):
    suite,pid,_=scene;packet=proposal(suite,pid,[dict(type='rename_project',name='Reviewed')]);packet['actions'][0]['name']='Tampered';before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:apply(suite,pid,packet)
    assert exc.value.code=='INVALID_PROPOSAL' and suite._project_path(pid).read_bytes()==before

def test_controller_applies_one_history_and_undo_redo_restores_name_and_clips(scene):
    suite,pid,_=scene;before=suite.get_project(pid);packet=proposal(suite,pid,[dict(type='rename_project',name='Approved'),dict(type='add_text',text='Curto',start=2,duration=.1)])
    controller=CopilotController(suite);controller.setProjectId(pid);controller._proposal=packet
    assert controller.applyProposal() and not controller.proposal
    history=get_history(suite);assert len(history._undo[pid])==1
    history.undo(suite,pid);p=suite.get_project(pid);assert p['name']==before['name'] and p['clips']==before['clips']
    history.redo(suite,pid);p=suite.get_project(pid);assert p['name']=='Approved' and len(p['clips'])==2

def test_qml_review_shows_parameter_values_and_defaults_as_plain_text(scene,monkeypatch):
    from PySide6.QtCore import QUrl,QCoreApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent,QQmlExpression
    from PySide6.QtQuick import QQuickWindow
    suite,pid,_=scene;monkeypatch.setattr(suite,'capabilities',lambda:dict(assistant=dict(configured=False,disabled=True)))
    controller=CopilotController(suite);controller.setProjectId(pid);controller._proposal=dict(actions=[dict(type='add_text',text='<b>literal</b>',duration=.1,start=1.25),dict(type='add_text',text='Defaults')])
    engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/CopilotPanel.qml')))
    panel=component.createWithInitialProperties(dict(controller=controller));assert panel is not None,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(800,900);panel.setParentItem(window.contentItem());panel.setWidth(800);panel.setHeight(900);window.show()
    controller.proposalChanged.emit()
    for _ in range(8):QCoreApplication.processEvents()
    def find(node,name):
        if node.objectName()==name:return node
        for child in node.childItems() if hasattr(node,'childItems') else []:
            result=find(child,name)
            if result is not None:return result
        return None
    one=find(panel,'copilotAction_0');two=find(panel,'copilotAction_1')
    assert one is not None and two is not None
    expression=QQmlExpression(QQmlEngine.contextForObject(one),one,'Number(textFormat) === 0')
    plain=expression.evaluate();assert not expression.hasError(),expression.error().toString()
    assert all(t in one.property('text') for t in ('<b>literal</b>','0.1','1.25')) and plain[0] is True
    assert 'Duração (s): 3' in two.property('text') and 'Início (s): 0' in two.property('text')
    window.close();panel.deleteLater();QCoreApplication.processEvents()
