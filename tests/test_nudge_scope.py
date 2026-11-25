"""Nudge is an atomic edit, including source namespaces and locked targets."""
import pytest
from tests.test_source_action_scope import suite as shared_suite,seed
from editor_core.common import ClipNudge,EditorSuiteError
from editor_core.composition_views import project_composition_members,composition_member_root_time
suite=shared_suite


@pytest.mark.parametrize('reason',['clip','parent','source-track','unknown'])
def test_nudge_refusal_preserves_bytes_and_revision(suite,reason):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid)
        if reason=='clip':p['clips'][0]['locked']=True
        if reason=='parent':p['compositionGroups'][0]['parent']['locked']=True
        if reason=='source-track':next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['locked']=True
        suite._save_project(p);before=suite._project_path(pid).read_bytes();selected=ids+['not-present'] if reason=='unknown' else ids
        with pytest.raises(EditorSuiteError):suite.nudge_clips(pid,ClipNudge(expectedRevision=suite.get_project(pid)['revision'],clipIds=selected,delta=.2))
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_nudge_reverse_source_uses_root_delta(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['reverse']=True;suite._save_project(p);p=suite._load_project(pid)
        cid=max(p['clips'],key=lambda c:c['timelineStart'])['clipId'];projection=project_composition_members(p,p['compositionGroups'][0]['groupId']);view=next(v for v in projection.views if v.member_id==cid)
        root=(view.output_start+view.output_end)/2;local=view.member_time_at(root)
        q=suite.nudge_clips(pid,ClipNudge(expectedRevision=p['revision'],clipIds=[cid],delta=.2))['project'];raw=suite._load_project(pid)
        assert composition_member_root_time(raw,view,local,timeline_hint=root+.2)==pytest.approx(root+.2,abs=1e-7)
        assert raw['compositionGroups']==p['compositionGroups'] and q['revision']==p['revision']+1
        untouched=next(c for c in p['clips'] if c['clipId']!=cid);assert next(c for c in raw['clips'] if c['clipId']==untouched['clipId'])==untouched
    finally:t.deleteLater()


def test_nudge_expands_selection_group_and_preserves_offsets_at_zero(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid)
        for i,c in enumerate(p['clips']):c.pop('compositionGroupIds');c.update(timelineStart=.5+i,groupId='together')
        p['compositionGroups']=[];suite._save_project(p);before=suite._load_project(pid)
        suite.nudge_clips(pid,ClipNudge(expectedRevision=before['revision'],clipIds=[ids[0]],delta=-5))
        after=suite._load_project(pid);assert [c['timelineStart'] for c in after['clips']]==[0,1]
    finally:t.deleteLater()


def test_zero_nudge_does_not_save(suite):
    pid,t,ids=seed(suite)
    try:
        before=suite._project_path(pid).read_bytes();suite.nudge_clips(pid,ClipNudge(expectedRevision=suite.get_project(pid)['revision'],clipIds=ids,delta=0))
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_desktop_source_nudge_has_one_undo_and_refuses_stale_revision(suite):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['reverse']=True;suite._save_project(p);t.refresh()
        cid=max(p['clips'],key=lambda c:c['timelineStart'])['clipId'];t.selectClip(cid);before=suite._load_project(pid)
        assert not t.nudgeUnavailableReason() and t.nudgeSelectedFrames(6)
        after=suite._load_project(pid);assert after['revision']==before['revision']+1
        assert t.undoLast()['ok'] and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast()['ok'] and suite._load_project(pid)['clips']==after['clips']
        p=suite._load_project(pid);p['name']='external';suite._save_project(p);disk=suite._project_path(pid).read_bytes()
        assert not t.nudgeSelectedFrames(1) and suite._project_path(pid).read_bytes()==disk
    finally:t.deleteLater()


from tests.test_commands_desktop import stage as desktop_stage,evaluate,project
stage=desktop_stage


def test_nudge_menu_shortcut_palette_and_text_focus_share_commands(stage):
    from PySide6.QtCore import QMetaObject,QObject,Qt
    from tests.test_commands_desktop import key
    ctl=project(stage);suite=stage['suite'];pid=ctl.projectId;cid=ctl.selectedClipId
    names=['timeline.nudge_left','timeline.nudge_right','timeline.nudge_left_ten','timeline.nudge_right_ten']
    rows=[r for r in stage['win'].property('commands').actions if r['action'] in names]
    assert len(rows)==4 and not any(r['conflict'] for r in rows)
    before=suite._load_project(pid);menu=stage['win'].findChild(QObject,'commandMenuItem_timeline.nudge_right')
    assert menu is not None and QMetaObject.invokeMethod(menu,'triggered')
    assert next(c for c in suite._load_project(pid)['clips'] if c['clipId']==cid)['timelineStart']==1/30
    assert ctl.undoLast()['ok'] and suite._load_project(pid)['clips']==before['clips']
    evaluate(stage,'contentItem.forceActiveFocus()');key(stage,Qt.Key_Right,Qt.AltModifier)
    assert next(c for c in suite._load_project(pid)['clips'] if c['clipId']==cid)['timelineStart']==1/30
    assert ctl.undoLast()['ok']
    evaluate(stage,'executeCommand("view.command_palette")')
    stage['win'].findChild(QObject,'commandSearch').setProperty('text','dez quadros à direita');key(stage,Qt.Key_Return)
    assert next(c for c in suite._load_project(pid)['clips'] if c['clipId']==cid)['timelineStart']==10/30
    editor=stage['win'].findChild(QObject,'clipTextEditor');assert editor is not None;editor.forceActiveFocus()
    before=suite._load_project(pid)['clips'];key(stage,Qt.Key_Right,Qt.AltModifier);assert suite._load_project(pid)['clips']==before
    ctl.clearSelection();assert evaluate(stage,'commandReason("timeline.nudge_right")')
    assert not stage['warnings']
