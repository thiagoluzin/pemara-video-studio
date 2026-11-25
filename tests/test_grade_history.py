"""Grade edits use shared history without reverting independent project work."""
import pytest
from PySide6.QtGui import QGuiApplication
from app.bootstrap import create_suite,shutdown_suite
from editor_core.common import ProjectCreate,ProjectPatch,ClipCreate,GradePatch
from desktop.controllers.timeline_controller import TimelineController
from desktop.controllers.grade_controller import GradeController

@pytest.fixture
def grade_project(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='GRADE'))['projectId']
    timeline=TimelineController(suite);grade=GradeController(suite)
    grade.editApplied.connect(timeline.refresh);timeline.timelineChanged.connect(grade.refresh)
    timeline.setProjectId(pid);grade.setProjectId(pid)
    yield suite,pid,timeline,grade
    shutdown_suite(suite)


def test_grade_undo_is_shared_and_does_not_undo_the_previous_mix_change(grade_project):
    suite,pid,timeline,grade=grade_project
    assert timeline.setMixBus('master','volume',.5)
    before=suite.get_project(pid);count=len(timeline.historyStack())
    assert grade.setField('contrast',20) and len(timeline.historyStack())==count+1
    assert timeline.undoLast()['ok']
    after=suite.get_project(pid)
    assert after['grade']==before['grade'] and after['submixes']==before['submixes']
    assert grade.grade['contrast']==0
    assert timeline.redoLast()['ok'] and suite.get_project(pid)['grade']['contrast']==1.2
    assert grade.grade['contrast']==20


def test_two_slider_moves_are_one_undo_and_separate_gestures_are_separate(grade_project):
    suite,pid,timeline,grade=grade_project;before=suite.get_project(pid)['grade']
    assert grade.beginGesture('contrast')
    assert grade.setField('contrast',10) and grade.setField('contrast',20)
    grade.endGesture();assert len(timeline.historyStack())==1
    assert grade.beginGesture('contrast') and grade.setField('contrast',30)
    grade.endGesture();assert len(timeline.historyStack())==2
    assert timeline.undoLast()['ok'] and suite.get_project(pid)['grade']['contrast']==1.2
    assert timeline.undoLast()['ok'] and suite.get_project(pid)['grade']==before
    assert timeline.redoLast()['ok'] and suite.get_project(pid)['grade']['contrast']==1.2


def test_undo_preserves_other_grade_fields_new_clips_and_project_name(grade_project):
    suite,pid,timeline,grade=grade_project
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],enabled=True));timeline.refresh()
    assert grade.setField('contrast',20)
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],saturation=.6))
    suite.patch_project(pid,ProjectPatch(expectedRevision=suite.get_project(pid)['revision'],name='PRESERVAR'))
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',text='Novo trabalho',timelineStart=0,duration=1))
    before=suite.get_project(pid)
    assert timeline.undoLast()['ok'];after=suite.get_project(pid)
    assert after['grade']['contrast']==1 and after['grade']['saturation']==.6 and after['grade']['enabled']
    assert after['clips']==before['clips'] and after['name']==before['name']
    assert timeline.redoLast()['ok'];after=suite.get_project(pid)
    assert after['grade']['contrast']==1.2 and after['grade']['saturation']==.6 and after['clips']==before['clips']


def test_conflicting_grade_refuses_without_losing_state_or_history(grade_project):
    suite,pid,timeline,grade=grade_project;assert grade.setField('contrast',20)
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],contrast=1.8))
    before=suite.get_project(pid);count=len(timeline.historyStack())
    assert not timeline.undoLast()
    assert suite.get_project(pid)==before and len(timeline.historyStack())==count
    suite.set_grade(pid,GradePatch(expectedRevision=before['revision'],contrast=1.2))
    assert timeline.undoLast()['ok']


def test_no_op_and_net_zero_gesture_create_no_phantom_action(grade_project):
    suite,pid,timeline,grade=grade_project
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],enabled=True));timeline.refresh()
    before=suite.get_project(pid)
    assert grade.setField('contrast',0) and suite.get_project(pid)==before and not timeline.historyStack()
    assert grade.beginGesture('contrast') and grade.setField('contrast',20) and grade.setField('contrast',0)
    grade.endGesture();assert not timeline.historyStack() and suite.get_project(pid)['grade']==before['grade']


def test_preset_enable_reset_all_use_shared_history(grade_project):
    suite,pid,timeline,grade=grade_project;before=suite.get_project(pid)['grade']
    preset=next(row['id'] for row in suite.grade_options()['presets'] if row['id']!='neutro')
    assert grade.applyPreset(preset);applied=suite.get_project(pid)['grade']
    assert timeline.undoLast()['ok'] and suite.get_project(pid)['grade']==before
    assert timeline.redoLast()['ok'] and suite.get_project(pid)['grade']==applied
    assert grade.setEnabled(False);disabled=suite.get_project(pid)['grade']
    assert not disabled['enabled'] and {k:v for k,v in disabled.items() if k!='enabled'}=={k:v for k,v in applied.items() if k!='enabled'}
    assert timeline.undoLast()['ok'] and suite.get_project(pid)['grade']==applied
    assert grade.reset() and timeline.undoLast()['ok'] and suite.get_project(pid)['grade']==applied


def test_stale_gesture_and_nonfinite_input_refuse_before_writing(grade_project):
    suite,pid,timeline,grade=grade_project
    assert grade.beginGesture('contrast')
    suite.patch_project(pid,ProjectPatch(expectedRevision=suite.get_project(pid)['revision'],name='Atualizado'))
    before=suite.get_project(pid);assert not grade.setField('contrast',20) and suite.get_project(pid)==before
    grade.endGesture();assert not grade.setField('contrast',float('nan')) and suite.get_project(pid)==before
    assert grade.setField('contrast',20)
