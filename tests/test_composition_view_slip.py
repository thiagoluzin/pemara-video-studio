"""Slip from a visible fragment edits its captured member in source seconds."""
import copy

import pytest

from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.edit_commands import EditCommandManager,SlipCompositionViewCommand
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('mode',['forward','reverse','ramp','freeze','child-freeze'])
def test_view_slip_targets_clicked_member_without_parent_time_conversion(suite,mode):
    pid,timeline,cid=fixture(suite,mode)
    try:
        before=suite._load_project(pid);model=timeline.compositionMemberViews(cid);row=model['views'][-1]
        captured=timeline.beginCompositionSlipDialog(row['clipId'],row['viewId'],model['contextToken'])
        assert captured['ok']
        assert timeline.slipSelected(.123456,captured['targetId'],captured['token'])
        after=suite._load_project(pid)
        old=next(c for c in before['clips'] if c['clipId']==row['clipId'])
        new=next(c for c in after['clips'] if c['clipId']==row['clipId'])
        assert new['sourceStart']==round(old['sourceStart']+.123456,6)
        assert new['timelineStart']==old['timelineStart'] and new['duration']==old['duration']
        assert after['compositionGroups']==before['compositionGroups']
        assert [c for c in after['clips'] if c['clipId']!=row['clipId']]==[c for c in before['clips'] if c['clipId']!=row['clipId']]
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok');assert suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok');assert suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['parent-lock','selection','cancel','stale'])
def test_view_slip_refusals_do_not_write_or_create_history(suite,reason):
    pid,timeline,cid=fixture(suite)
    try:
        if reason=='parent-lock':
            p=suite._load_project(pid);p['compositionGroups'][0]['parent']['locked']=True;suite._save_project(p);timeline.refresh()
        model=timeline.compositionMemberViews(cid);row=next(v for v in model['views'] if v['clipId']==cid)
        captured=timeline.beginCompositionSlipDialog(cid,row['viewId'],model['contextToken'])
        if reason=='parent-lock':assert not captured['ok']
        else:
            assert captured['ok']
            if reason=='selection':timeline.selectClip(next(c['clipId'] for c in suite._load_project(pid)['clips'] if c['clipId']!=cid))
            if reason=='cancel':timeline.endSlipDialog(captured['token'])
            if reason=='stale':
                p=suite._load_project(pid);p['compositionGroups'][0]['parent']['volume']=.75;suite._save_project(p)
        before=suite._load_project(pid);storage=copy.deepcopy(suite.list_history(pid));history=copy.deepcopy(get_history(suite).states(pid))
        if reason!='parent-lock':assert not timeline.slipSelected(.2,captured['targetId'],captured['token'])
        assert suite._load_project(pid)==before and suite.list_history(pid)==storage
        assert get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


def test_core_slip_and_split_enforce_inherited_parent_lock(suite):
    pid,timeline,cid=fixture(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['locked']=True;suite._save_project(p);timeline.refresh()
        model=timeline.compositionMemberViews(cid);row=next(v for v in model['views'] if v['clipId']==cid)
        before=suite._load_project(pid);history=copy.deepcopy(get_history(suite).states(pid));storage=copy.deepcopy(suite.list_history(pid))
        with pytest.raises(Exception,match='travada'):
            EditCommandManager(suite,get_history(suite)).execute(pid,SlipCompositionViewCommand(
                group_id=model['groupId'],view_id=row['viewId'],context_token=model['contextToken'],delta=.2))
        assert not timeline.splitCompositionView(cid,row['viewId'],(row['timelineStart']+row['timelineEnd'])/2,model['contextToken'])
        assert suite._load_project(pid)==before and get_history(suite).states(pid)==history and suite.list_history(pid)==storage
    finally:timeline.deleteLater()


@pytest.mark.parametrize('delta',[float('nan'),float('inf'),0,86401])
def test_core_view_slip_refuses_invalid_source_delta_without_writing(suite,delta):
    pid,timeline,cid=fixture(suite)
    try:
        model=timeline.compositionMemberViews(cid);row=model['views'][0];before=suite._load_project(pid)
        with pytest.raises(Exception,match='deslocamento finito'):
            EditCommandManager(suite,get_history(suite)).execute(pid,SlipCompositionViewCommand(
                group_id=model['groupId'],view_id=row['viewId'],context_token=model['contextToken'],delta=delta))
        assert suite._load_project(pid)==before and get_history(suite).states(pid)['index']==0
    finally:timeline.deleteLater()


@pytest.mark.parametrize('owner_visible',[True,False])
def test_export_poll_refreshes_only_its_owner_before_notifying(suite,monkeypatch,owner_visible):
    from PySide6.QtCore import QCoreApplication
    from desktop.controllers.export_controller import ExportController
    from editor_suite import ProjectCreate
    app=QCoreApplication.instance() or QCoreApplication([])
    pid,timeline,cid=fixture(suite)
    export=ExportController(suite);export.bindTimeline(timeline);export.setProjectId(pid)
    try:
        if not owner_visible:
            other=suite.create_project(ProjectCreate(name='other visible'))['projectId'];timeline.setProjectId(other)
        original=(timeline.projectId,timeline.revision)
        p=suite._load_project(pid);p['name']='metadata revision advanced';suite._save_project(p)
        # Unit-only completed-job response; actual export is separately proved by QML media.
        monkeypatch.setattr(suite,'get_job',lambda _:dict(projectId=pid,status='completed',progress=100,
            result=dict(export=dict(absolutePath='unit-output.mp4'))))
        export._job_id='unit-job';seen=[]
        export.exportFinished.connect(lambda _path:seen.append((timeline.projectId,timeline.revision)))
        export._poll()
        if owner_visible:
            assert timeline.revision==suite._load_project(pid)['revision']
            assert timeline.compositionMemberViews(cid)['ok']
        else:assert (timeline.projectId,timeline.revision)==original
        assert seen==[(timeline.projectId,timeline.revision)]
        assert app is not None
    finally:export._poller.stop();export.deleteLater();timeline.deleteLater()
