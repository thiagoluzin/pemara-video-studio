"""An assisted apply and its history must be one backend critical section."""
import threading
import pytest
from PySide6.QtGui import QGuiApplication
from editor_suite import EditorSuite,ProjectCreate,ProjectPatch
from desktop.controllers.copilot_controller import CopilotController
from copilot.task_groups import get_history
from editor_core.edit_commands import EditCommandManager,AddTextClipCommand

@pytest.fixture
def scene(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='Original'))['projectId']
    controller=CopilotController(suite);controller.setProjectId(pid)
    yield suite,pid,controller,get_history(suite)
    suite.shutdown()

def prepare(suite,pid,name='AI'):
    actions=[dict(type='rename_project',name=name)];revision=suite.get_project(pid)['revision']
    job=suite._create_job(pid,'assistant','Deterministic planner')
    suite._update_job(job['jobId'],status='completed',result=dict(sourceRevision=revision,proposal=dict(actions=actions)))
    return dict(proposalId=job['jobId'],sourceRevision=revision,actions=actions)

def test_independent_command_cannot_enter_ai_history_and_undo_keeps_real_order(scene,monkeypatch):
    suite,pid,controller,history=scene;controller._proposal=prepare(suite,pid)
    permit=threading.Event();checked=threading.Event();available=[];errors=[];original=suite.apply_assistant_proposal
    def intercepted(*args,**kwargs):
        result=original(*args,**kwargs);permit.set();assert checked.wait(3);return result
    monkeypatch.setattr(suite,'apply_assistant_proposal',intercepted)
    def independent():
        try:
            assert permit.wait(3)
            acquired=suite.lock.acquire(blocking=False);available.append(acquired)
            if acquired:suite.lock.release()
            checked.set()
            EditCommandManager(suite,history).execute(pid,AddTextClipCommand(text='Independente',start=1,duration=1,label='Texto independente'))
        except Exception as exc:errors.append(repr(exc));checked.set()
    thread=threading.Thread(target=independent);thread.start()
    try:assert controller.applyProposal()
    finally:permit.set();thread.join(5)
    assert not thread.is_alive() and not errors and available==[False]
    assert [g['label'] for g in history._undo[pid]]==['AI TASK #1','Texto independente']
    assert history._undo[pid][0]['after']['clips']==[]
    assert suite.get_project(pid)['name']=='AI' and len(suite.get_project(pid)['clips'])==1
    history.undo(suite,pid);p=suite.get_project(pid);assert p['name']=='AI' and p['clips']==[]
    history.undo(suite,pid);p=suite.get_project(pid);assert p['name']=='Original' and p['clips']==[]
    history.redo(suite,pid);history.redo(suite,pid);p=suite.get_project(pid)
    assert p['name']=='AI' and len(p['clips'])==1 and p['clips'][0]['text']=='Independente'

def test_stale_failure_releases_lock_and_keeps_proposal(scene):
    suite,pid,controller,history=scene;packet=prepare(suite,pid);controller._proposal=packet
    suite.patch_project(pid,ProjectPatch(expectedRevision=packet['sourceRevision'],name='Manual'))
    assert not controller.applyProposal() and controller.proposal==packet and not history.can_undo(pid)
    errors=[]
    def subsequent():
        try:EditCommandManager(suite,history).execute(pid,AddTextClipCommand(text='Depois',start=0,duration=1))
        except Exception as exc:errors.append(repr(exc))
    thread=threading.Thread(target=subsequent);thread.start();thread.join(5)
    assert not thread.is_alive() and not errors and suite.get_project(pid)['name']=='Manual'
    assert len(suite.get_project(pid)['clips'])==1

def test_context_switch_keeps_history_on_original_project_and_does_not_message_other(scene,monkeypatch):
    suite,pid,controller,history=scene;controller._proposal=prepare(suite,pid)
    other=suite.create_project(ProjectCreate(name='Other'))['projectId'];before=suite.get_project(other);original=suite.apply_assistant_proposal
    def switched(*args,**kwargs):
        result=original(*args,**kwargs);controller.setProjectId(other);return result
    monkeypatch.setattr(suite,'apply_assistant_proposal',switched)
    assert controller.applyProposal() and controller.projectId==other and controller.messages==[]
    assert history.can_undo(pid) and not history.can_undo(other) and suite.get_project(other)==before
    history.undo(suite,pid);assert suite.get_project(pid)['name']=='Original' and suite.get_project(other)==before

def test_new_proposal_arriving_during_apply_is_preserved(scene,monkeypatch):
    suite,pid,controller,history=scene;controller._proposal=prepare(suite,pid);original=suite.apply_assistant_proposal;next_packet=[]
    def replacement(*args,**kwargs):
        result=original(*args,**kwargs);next_packet.append(prepare(suite,pid,'Next'));controller._proposal=next_packet[0];return result
    monkeypatch.setattr(suite,'apply_assistant_proposal',replacement)
    assert controller.applyProposal() and controller.proposal==next_packet[0] and suite.get_project(pid)['name']=='AI'
    monkeypatch.setattr(suite,'apply_assistant_proposal',original)
    assert controller.applyProposal() and not controller.proposal and suite.get_project(pid)['name']=='Next'
    assert len(history._undo[pid])==2
    history.undo(suite,pid);assert suite.get_project(pid)['name']=='AI'
    history.undo(suite,pid);assert suite.get_project(pid)['name']=='Original'
