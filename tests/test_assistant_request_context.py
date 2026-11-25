"""Request generations bind project, cancellation and GUI result delivery."""
import threading,time
import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QGuiApplication
from editor_suite import EditorSuite,ProjectCreate
from desktop.controllers.copilot_controller import CopilotController
from copilot.task_groups import get_history
from copilot.autonomous import execute_plan

@pytest.fixture
def scene(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor');a=suite.create_project(ProjectCreate(name='A'))['projectId'];b=suite.create_project(ProjectCreate(name='B'))['projectId'];ctl=CopilotController(suite);ctl.setProjectId(a)
    yield suite,a,b,ctl
    ctl.setProjectId('');suite.shutdown()

def wait(predicate):
    end=time.monotonic()+5
    while not predicate() and time.monotonic()<end:QCoreApplication.processEvents();time.sleep(.005)
    assert predicate()

def response(text):return dict(proposal=dict(reply=text,actions=[dict(type='rename_project',name=text)]))

def test_short_instruction_is_explained_without_dispatch_or_raw_validation(scene,monkeypatch):
    suite,_,_,ctl=scene;errors=[];ctl.errorOccurred.connect(errors.append)
    def forbidden(*args,**kwargs):raise AssertionError('Dispatched invalid instruction')
    monkeypatch.setattr(suite,'start_assistant',forbidden)
    assert not ctl.sendInstruction('A') and not ctl.busy and ctl._request is None
    assert errors==['Escreva um pedido com pelo menos dois caracteres.']

def test_assisted_switch_cancels_old_job_and_new_request_receives_only_own_result(scene,monkeypatch):
    suite,a,b,ctl=scene;old_started=threading.Event();old_release=threading.Event();new_release=threading.Event()
    def propose(pid,*args,**kwargs):
        if pid==a:old_started.set();assert old_release.wait(5);return response('Old A')
        assert new_release.wait(5);return response('New B')
    monkeypatch.setattr(suite,'assist',propose)
    try:
        assert ctl.sendInstruction('Pedido A');assert old_started.wait(3);old_job=ctl._job_id
        ctl.setProjectId(b);assert not ctl.busy and not ctl._job_id and not ctl.proposal
        assert suite.get_job(old_job)['status']=='canceled'
        assert ctl.sendInstruction('Pedido B');new_job=ctl._job_id;old_release.set()
        for _ in range(5):QCoreApplication.processEvents()
        assert ctl.busy and ctl._job_id==new_job and [m['text'] for m in ctl.messages]==['Pedido B']
        new_release.set();wait(lambda:not ctl.busy)
        assert ctl.proposal['proposalId']==new_job and ctl.proposal['reply']=='New B'
        assert suite.get_project(a)['name']=='A' and suite.get_project(b)['name']=='B'
    finally:old_release.set();new_release.set()

def test_queued_autonomous_switch_never_plans_old_request_or_edits_new_project(scene,monkeypatch):
    suite,a,b,ctl=scene;pending=[];real=threading.Thread;planned=[];ui_threads=[]
    class Deferred:
        def __init__(self,**kwargs):pending.append(kwargs)
        def start(self):pass
    ctl.autonomous_propose=lambda _suite,pid,_text:planned.append(pid) or [dict(tool='rename_project',args=dict(name='New B'))]
    original_say=ctl._say
    def say(*args):ui_threads.append(threading.get_ident());original_say(*args)
    monkeypatch.setattr(ctl,'_say',say);ctl.setAutonomy('autonomo')
    with monkeypatch.context() as patch:
        patch.setattr(threading,'Thread',Deferred)
        assert ctl.sendInstruction('Old A');ctl.setProjectId(b);assert ctl.sendInstruction('New B')
    t=real(target=pending[0]['target'],args=pending[0]['args']);t.start();t.join(5);assert not t.is_alive()
    for _ in range(5):QCoreApplication.processEvents()
    assert ctl.busy and planned==[] and suite.get_project(a)['name']=='A' and suite.get_project(b)['name']=='B'
    t=real(target=pending[1]['target'],args=pending[1]['args']);t.start();t.join(5);assert not t.is_alive();wait(lambda:not ctl.busy)
    assert planned==[b] and suite.get_project(a)['name']=='A' and suite.get_project(b)['name']=='New B'
    assert all(tid==threading.get_ident() for tid in ui_threads)

def test_running_autonomous_plan_cannot_resume_after_project_switch_or_clear_new_busy(scene,monkeypatch):
    suite,a,b,ctl=scene;started=threading.Event();release=threading.Event();new_release=threading.Event();finished=threading.Event()
    def plan(*args):started.set();assert release.wait(5);finished.set();return [dict(tool='rename_project',args=dict(name='Must not apply'))]
    ctl.autonomous_propose=plan;ctl.setAutonomy('autonomo')
    monkeypatch.setattr(suite,'assist',lambda *args,**kwargs: new_release.wait(5) and response('B only'))
    try:
        assert ctl.sendInstruction('Pedido A');assert started.wait(3);ctl.setProjectId(b);ctl.setAutonomy('assistido');assert ctl.sendInstruction('Pedido B')
        release.set();assert finished.wait(3)
        for _ in range(20):QCoreApplication.processEvents();time.sleep(.005)
        assert ctl.busy and suite.get_project(a)['name']=='A' and suite.get_project(b)['name']=='B'
        assert [m['text'] for m in ctl.messages]==['Pedido B']
        new_release.set();wait(lambda:not ctl.busy);assert ctl.proposal['reply']=='B only'
        assert not get_history(suite).can_undo(a)
    finally:release.set();new_release.set()

def test_cancel_after_last_tool_restores_instead_of_committing_success(scene,monkeypatch):
    import copilot.autonomous as autonomous
    suite,a,_,_=scene;cancel=threading.Event();original=autonomous.call
    def canceled_after_write(*args,**kwargs):result=original(*args,**kwargs);cancel.set();return result
    monkeypatch.setattr(autonomous,'call',canceled_after_write)
    result=execute_plan(suite,a,[dict(tool='rename_project',args=dict(name='Temporary'))],is_canceled=cancel.is_set)
    assert not result['ok'] and result['undone'] and result['rollbackStatus']=='restored' and 'TASK_CANCELED' in result['error']
    assert suite.get_project(a)['name']=='A' and not get_history(suite).can_undo(a)

def test_cancel_completed_assisted_job_discards_proposal_before_poll(scene,monkeypatch):
    suite,a,_,ctl=scene;monkeypatch.setattr(suite,'assist',lambda *args,**kwargs:response('Never apply'))
    ctl.setAutonomy('automatico');assert ctl.sendInstruction('Pedido A');job=ctl._job_id
    end=time.monotonic()+5
    while suite.get_job(job)['status']!='completed' and time.monotonic()<end:time.sleep(.005)
    assert suite.get_job(job)['status']=='completed';ctl.cancelRequest();ctl._poll()
    assert not ctl.busy and not ctl.proposal and suite.get_project(a)['name']=='A'

@pytest.mark.parametrize('before,after',[('assistido','automatico'),('automatico','assistido')])
def test_mode_change_does_not_escalate_or_keep_disabled_auto_apply(scene,monkeypatch,before,after):
    suite,a,_,ctl=scene;release=threading.Event()
    monkeypatch.setattr(suite,'assist',lambda *args,**kwargs:release.wait(5) and response('Review'))
    try:
        ctl.setAutonomy(before);assert ctl.sendInstruction('Pedido A');ctl.setAutonomy(after);release.set();wait(lambda:not ctl.busy)
        assert ctl.proposal and suite.get_project(a)['name']=='A'
    finally:release.set()

def test_project_switch_reentered_from_status_signal_rejects_old_poll_delivery(scene,monkeypatch):
    suite,a,b,ctl=scene;monkeypatch.setattr(suite,'assist',lambda *args,**kwargs:response('Old A'))
    assert ctl.sendInstruction('Pedido A');job=ctl._job_id
    end=time.monotonic()+5
    while suite.get_job(job)['status']!='completed' and time.monotonic()<end:time.sleep(.005)
    ctl.statusChanged.connect(lambda:ctl.setProjectId(b) if ctl.projectId==a else None)
    ctl._poll();assert ctl.projectId==b and not ctl.proposal and ctl.messages==[] and not ctl.busy
