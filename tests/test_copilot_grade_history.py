"""Real plan execution: grade/mixed undo, recovery truth and revision guards."""
import pytest
from PySide6.QtGui import QGuiApplication
from app.bootstrap import create_suite,shutdown_suite
from copilot.autonomous import execute_plan,run_autonomous
from copilot.task_groups import get_history
from editor_core.common import ProjectCreate,ProjectPatch,GradePatch,ClipCreate,EditorSuiteError

@pytest.fixture
def plan_project(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='AI GRADE'))['projectId']
    yield suite,pid,get_history(suite)
    shutdown_suite(suite)


def grade_step():return dict(tool='grade.set',args=dict(contrast=1.2))
def text_step():return dict(tool='timeline.add_clip',args=dict(track='text',text='Plano',timelineStart=0,duration=1))
def bad_step():return dict(tool='timeline.remove_clip',args=dict(clipId='missing01'))


def test_grade_only_plan_is_one_scoped_history_and_preserves_later_work(plan_project):
    suite,pid,history=plan_project
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],enabled=True))
    result=execute_plan(suite,pid,[grade_step()]);assert result['ok'] and result['historyRecorded'] and result['observed']['gradeChanged']
    assert len(history._undo[pid])==1
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],saturation=.6))
    suite.patch_project(pid,ProjectPatch(expectedRevision=suite.get_project(pid)['revision'],name='Manter'))
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',text='Independente',duration=1))
    before=suite.get_project(pid);history.undo(suite,pid);after=suite.get_project(pid)
    assert after['grade']['contrast']==1 and after['grade']['saturation']==.6
    assert after['clips']==before['clips'] and after['name']=='Manter'
    history.redo(suite,pid);assert suite.get_project(pid)['grade']['contrast']==1.2


def test_mixed_plan_undo_redo_restores_grade_and_clips_in_one_operation(plan_project):
    suite,pid,history=plan_project;before=suite.get_project(pid)
    result=execute_plan(suite,pid,[grade_step(),text_step()]);assert result['ok'] and len(history._undo[pid])==1
    applied=suite.get_project(pid);assert applied['grade']['contrast']==1.2 and len(applied['clips'])==1
    history.undo(suite,pid);undone=suite.get_project(pid)
    assert undone['grade']==before['grade'] and undone['clips']==before['clips']
    history.redo(suite,pid);assert suite.get_project(pid)['grade']==applied['grade'] and suite.get_project(pid)['clips']==applied['clips']


def test_failed_mixed_plan_recovers_actual_grade_and_clips(plan_project):
    suite,pid,history=plan_project;before=suite.get_project(pid)
    result=execute_plan(suite,pid,[grade_step(),text_step(),bad_step()])
    assert not result['ok'] and result['undone'] and result['rollbackStatus']=='restored'
    after=suite.get_project(pid);assert after['grade']==before['grade'] and after['clips']==before['clips']
    assert not history.can_undo(pid)


def test_cancel_after_grade_rolls_it_back(plan_project):
    suite,pid,history=plan_project;before=suite.get_project(pid);calls=[]
    def canceled():calls.append(1);return len(calls)==2
    result=execute_plan(suite,pid,[grade_step(),text_step()],is_canceled=canceled)
    assert not result['ok'] and result['undone'] and result['rollbackStatus']=='restored'
    after=suite.get_project(pid);assert after['grade']==before['grade'] and after['clips']==before['clips']
    assert not history.can_undo(pid)


def test_failed_recovery_is_reported_without_claiming_undo(plan_project,monkeypatch):
    suite,pid,history=plan_project
    def refuse(*args,**kwargs):raise EditorSuiteError('RESTORE_DENIED','Falha de restauração controlada.',409)
    monkeypatch.setattr(suite,'restore_project',refuse)
    result=execute_plan(suite,pid,[grade_step(),text_step(),bad_step()])
    assert not result['ok'] and not result['undone'] and result['rollbackStatus']=='failed'
    assert 'RESTORE_DENIED' in result['rollbackError'] and not result['historyRecorded']
    after=suite.get_project(pid);assert after['grade']['contrast']==1.2 and len(after['clips'])==1
    assert not history.can_undo(pid)


def test_changed_project_during_proposal_is_refused_before_applying(plan_project):
    suite,pid,history=plan_project
    def propose(core,project_id,instruction):
        core.patch_project(project_id,ProjectPatch(expectedRevision=core.get_project(project_id)['revision'],name='Mudança humana'))
        return [grade_step()]
    with pytest.raises(EditorSuiteError) as exc:run_autonomous(suite,pid,'contraste',propose=propose)
    assert exc.value.code=='REVISION_CONFLICT'
    after=suite.get_project(pid);assert after['name']=='Mudança humana' and after['grade']['contrast']==1 and not history.can_undo(pid)


def test_external_change_between_steps_is_preserved_and_recovery_refused(plan_project):
    suite,pid,history=plan_project;calls=[]
    def changed():
        calls.append(1)
        if len(calls)==2:suite.patch_project(pid,ProjectPatch(expectedRevision=suite.get_project(pid)['revision'],name='Preservar independente'))
        return False
    result=execute_plan(suite,pid,[grade_step(),text_step()],is_canceled=changed)
    assert not result['ok'] and not result['undone'] and 'ROLLBACK_CONFLICT' in result['rollbackError']
    after=suite.get_project(pid);assert after['name']=='Preservar independente' and after['grade']['contrast']==1.2 and after['clips']==[]
    assert not history.can_undo(pid)


def test_failing_tool_that_writes_then_raises_is_recovered(plan_project,monkeypatch):
    import copilot.autonomous as autonomous
    suite,pid,history=plan_project;before=suite.get_project(pid);original=autonomous.call
    def write_then_fail(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('falha depois do commit')
    monkeypatch.setattr(autonomous,'call',write_then_fail)
    result=execute_plan(suite,pid,[grade_step()]);assert not result['ok'] and result['undone'] and result['rollbackStatus']=='restored'
    assert suite.get_project(pid)['grade']==before['grade'] and not history.can_undo(pid)


def test_read_only_plan_does_not_claim_or_create_history(plan_project):
    suite,pid,history=plan_project;before=suite.get_project(pid)
    result=execute_plan(suite,pid,[dict(tool='grade.options',args={})])
    assert result['ok'] and not result['historyRecorded'] and not result['observed']['gradeChanged']
    assert suite.get_project(pid)==before and not history.can_undo(pid)


def test_mixed_history_conflict_refuses_atomically_before_reverting_clips(plan_project):
    suite,pid,history=plan_project;assert execute_plan(suite,pid,[grade_step(),text_step()])['ok']
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],contrast=1.8))
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError) as exc:history.undo(suite,pid)
    assert exc.value.code=='GRADE_CONFLICT' and suite.get_project(pid)==before and len(history._undo[pid])==1


def test_controller_reports_recovery_failure_and_refreshes_partial_state(plan_project,monkeypatch):
    import time
    from types import SimpleNamespace
    import ai_bridge
    from PySide6.QtCore import QCoreApplication
    from desktop.controllers.copilot_controller import CopilotController
    suite,pid,_=plan_project
    monkeypatch.setattr(ai_bridge,'load_config',lambda:SimpleNamespace(ai=SimpleNamespace(mode='local')))
    def refuse(*args,**kwargs):raise EditorSuiteError('RESTORE_DENIED','Falha controlada.',409)
    monkeypatch.setattr(suite,'restore_project',refuse)
    controller=CopilotController(suite);controller.setProjectId(pid)
    controller.autonomous_propose=lambda *_:[grade_step(),text_step(),bad_step()]
    changed=[];controller.projectChangedExternally.connect(lambda:changed.append(True))
    assert controller.setAutonomy('autonomo') and controller.sendInstruction('Aplicar plano controlado')
    deadline=time.monotonic()+15
    while controller.busy and time.monotonic()<deadline:QCoreApplication.processEvents();time.sleep(.005)
    assert not controller.busy
    for _ in range(4):QCoreApplication.processEvents();time.sleep(.005)
    texts=[m['text'] for m in controller.messages]
    assert any('Reversão automática não concluída' in t and 'RESTORE_DENIED' in t for t in texts),texts
    assert not any('Nada foi alterado' in t for t in texts) and changed
    assert suite.get_project(pid)['grade']['contrast']==1.2 and len(suite.get_project(pid)['clips'])==1
