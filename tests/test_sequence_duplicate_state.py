"""A duplicated sequence retains its explicit local render/mix state."""
import copy
import pytest

from editor_suite import SequenceDuplicate, SequenceOpen
from tests.test_sequences import suite as shared_suite, _dois_clipes_aninhados

suite=shared_suite


def duplicate_fixture(suite, *, opened=False, empty=False):
    pid,p=_dois_clipes_aninhados(suite)
    sid=p['clips'][0]['sequenceId']
    raw=suite._load_project(pid)
    source=next(s for s in raw['sequences'] if s['sequenceId']==sid)
    state=dict(grade={'enabled':True,'brightness':.12},
        captionStyle={'font':'Arial','fontSize':.07,'background':True},
        timecode={'enabled':True,'startSeconds':12},
        submixes=[{'id':'master','name':'Master','volume':.4,'pan':-.2,'effects':[]}],
        editorNotes={'tag':'preserve local metadata','nested':[{'value':3}]})
    source.update({k:[] if k=='submixes' else {} for k in state} if empty else state)
    suite._save_project(raw)
    if opened:
        p=suite.open_sequence(pid,SequenceOpen(expectedRevision=suite.get_project(pid)['revision'],sequenceId=sid))
    return pid,sid


@pytest.mark.parametrize('opened',[False,True],ids=['closed','active'])
def test_duplicate_keeps_complete_local_state_and_independent_owned_ids(suite,opened):
    pid,sid=duplicate_fixture(suite,opened=opened)
    raw=suite._load_project(pid);before=copy.deepcopy(next(s for s in raw['sequences'] if s['sequenceId']==sid))
    p=suite.duplicate_sequence(pid,SequenceDuplicate(expectedRevision=raw['revision'],sequenceId=sid))
    after=suite._load_project(pid)
    new=next(s for s in after['sequences'] if s['sequenceId'] not in {v['sequenceId'] for v in raw['sequences']})
    assert next(s for s in after['sequences'] if s['sequenceId']==sid)==before
    assert {k:v for k,v in new.items() if k not in ('sequenceId','name','clips')}=={k:v for k,v in before.items() if k not in ('sequenceId','name','clips')}
    assert new['sequenceId']!=sid and new['name']==(before['name']+' (copia)')[:60]
    assert {c['clipId'] for c in new['clips']}.isdisjoint(c['clipId'] for c in before['clips'])
    assert [{k:v for k,v in c.items() if k!='clipId'} for c in new['clips']]==[{k:v for k,v in c.items() if k!='clipId'} for c in before['clips']]
    assert after['activeSequenceId']==raw['activeSequenceId'] and p['revision']==raw['revision']+1


def test_duplicate_preserves_explicit_empty_local_overrides(suite):
    pid,sid=duplicate_fixture(suite,empty=True)
    raw=suite._load_project(pid)
    suite.duplicate_sequence(pid,SequenceDuplicate(expectedRevision=raw['revision'],sequenceId=sid,name='Empty copy'))
    copied=next(s for s in suite._load_project(pid)['sequences'] if s['name']=='Empty copy')
    for key in ('grade','captionStyle','timecode','submixes','editorNotes'):
        assert key in copied
        assert copied[key]==([] if key=='submixes' else {})


def test_qml_one_argument_duplicate_reaches_the_real_operation(suite):
    from PySide6.QtQml import QQmlEngine,QQmlExpression
    from desktop.controllers.project_controller import ProjectController
    pid,sid=duplicate_fixture(suite,opened=True)
    controller=ProjectController(suite)
    controller._current_project_id=pid
    controller.refreshSequences()
    before=suite._load_project(pid)
    engine=QQmlEngine();engine.rootContext().setContextProperty('controller',controller)
    expression=QQmlExpression(engine.rootContext(),None,'controller.duplicateSequence(controller.activeSequenceId)')
    value=expression.evaluate()
    assert not expression.hasError(),expression.error().toString()
    assert (value[0] if isinstance(value,tuple) else value) is True
    after=suite._load_project(pid)
    assert after['revision']==before['revision']+1 and len(after['sequences'])==len(before['sequences'])+1
    copied=next(s for s in after['sequences'] if s['sequenceId'] not in {old['sequenceId'] for old in before['sequences']})
    assert copied['grade']==next(s for s in before['sequences'] if s['sequenceId']==sid)['grade']
    controller.shutdown()


def test_sequence_switch_commits_old_trim_refreshes_view_and_keeps_clipboard(suite):
    from desktop.controllers.project_controller import ProjectController
    from desktop.controllers.timeline_controller import TimelineController
    pid,p=_dois_clipes_aninhados(suite);root=p['activeSequenceId'];parent=p['clips'][0];child=parent['sequenceId']
    timeline=TimelineController(suite);timeline.setProjectId(pid);timeline.selectClip(parent['clipId'])
    assert timeline.copySelected()
    clipboard=copy.deepcopy(timeline._clipboard)
    timeline._trim_monitor={'active':True,'clipId':parent['clipId']}
    timeline._dynamic_trim={'active':True,'edge':'end','pending':3.0}
    projects=ProjectController(suite);projects._current_project_id=pid;projects.refreshSequences()
    projects.bindSequenceSwitchHandler(timeline.prepareSequenceSwitch)
    projects.currentProjectChanged.connect(lambda:timeline.setProjectId(pid))
    try:
        assert projects.openSequence(child)
        raw=suite._load_project(pid)
        previous=next(s for s in raw['sequences'] if s['sequenceId']==root)
        assert previous['clips'][0]['sourceEnd']==3 and raw['activeSequenceId']==child
        assert timeline._active_sequence_id==child
        assert {c['clipId'] for c in timeline._clips_do_projeto()}=={c['clipId'] for c in raw['clips']}
        assert timeline._clipboard==clipboard and not timeline.selectedClipIds and timeline.playhead==0
        assert not timeline.trimMonitorActive and timeline._dynamic_trim['pending'] is None
    finally:
        timeline.sourceFrames.shutdown();timeline.autoReframe.cancel();timeline.motion.cancel();timeline.maskTracking.cancel();projects.shutdown()


@pytest.mark.parametrize('kind',['trim','automation'])
def test_failed_pending_commit_keeps_sequence_and_draft(suite,monkeypatch,kind):
    from desktop.controllers.project_controller import ProjectController
    from desktop.controllers.timeline_controller import TimelineController
    pid,p=_dois_clipes_aninhados(suite);root=p['activeSequenceId'];parent=p['clips'][0];child=parent['sequenceId']
    timeline=TimelineController(suite);timeline.setProjectId(pid)
    if kind=='trim':
        timeline._trim_monitor={'active':True,'clipId':parent['clipId']}
        timeline._dynamic_trim={'active':True,'edge':'end','pending':3.0}
        def fail():timeline._dynamic_trim['pending']=None;return False
        monkeypatch.setattr(timeline,'endDynamicTrim',fail)
    else:
        timeline._automation_recording=True;timeline._automation_samples=[{'t':.5,'v':.3}]
        timeline._automation_context=('owned draft',root)
        def fail():timeline._automation_recording=False;timeline._automation_samples=[];return False
        monkeypatch.setattr(timeline,'stopAutomation',fail)
    projects=ProjectController(suite);projects._current_project_id=pid;projects.refreshSequences()
    projects.bindSequenceSwitchHandler(timeline.prepareSequenceSwitch)
    before=suite._project_path(pid).read_bytes()
    try:
        assert not projects.openSequence(child)
        assert suite._project_path(pid).read_bytes()==before and suite.get_project(pid)['activeSequenceId']==root
        if kind=='trim':assert timeline._dynamic_trim['pending']==3.0
        else:assert timeline._automation_recording and timeline._automation_samples==[{'t':.5,'v':.3}]
    finally:
        timeline.sourceFrames.shutdown();timeline.autoReframe.cancel();timeline.motion.cancel();timeline.maskTracking.cancel();projects.shutdown()
