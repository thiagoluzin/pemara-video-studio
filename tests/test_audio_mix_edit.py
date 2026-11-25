"""Scoped mix history, graph refusal, inactive sequence routes and gestures."""
import copy
import pytest
from app.bootstrap import create_suite, shutdown_suite
from editor_core.common import EditorSuiteError, ProjectCreate, SequenceCreate, SequenceOpen, SubmixPatch, TrackPatch, ClipCreate
from editor_core.audio_mix_edit import AudioMixCommand
from editor_core.edit_commands import EditCommandManager
from copilot.task_groups import TaskHistory


@pytest.fixture
def mix(tmp_path):
    suite=create_suite(tmp_path/'data');pid=suite.create_project(ProjectCreate(name='Mix'))['projectId']
    manager=EditCommandManager(suite,TaskHistory())
    try:yield suite,pid,manager
    finally:shutdown_suite(suite)


def test_bus_parameter_gesture_undo_preserves_later_clip_track_gain_and_other_bus(mix):
    suite,pid,manager=mix
    for value in (.4,.2):
        manager.execute(pid,AudioMixCommand(target='dialogue',changes={'volume':value},coalesce_key='bus-gain',gesture_token='drag'))
    assert len(manager.describe_stack(pid))==1
    suite.patch_track(pid,'voice',TrackPatch(expectedRevision=suite.get_project(pid)['revision'],volume=.7))
    suite.patch_submix(pid,'music',SubmixPatch(expectedRevision=suite.get_project(pid)['revision'],pan=.3))
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',text='Preserve',duration=1))
    def state():return suite.get_project(pid)
    clips=copy.deepcopy(state()['clips'])
    manager.undo(pid)
    assert next(b for b in state()['submixes'] if b['id']=='dialogue')['volume']==1
    assert next(b for b in state()['submixes'] if b['id']=='music')['pan']==.3
    assert next(t for t in state()['tracks'] if t['trackId']=='voice')['volume']==.7
    assert state()['clips']==clips
    manager.redo(pid);assert next(b for b in state()['submixes'] if b['id']=='dialogue')['volume']==.2


@pytest.mark.parametrize('target,changes', [('dialogue',{'output':'dialogue'}),('dialogue',{'output':'missing'}),('master',{'output':'dialogue'})])
def test_invalid_outputs_refuse_before_writing_or_creating_history(mix,target,changes):
    suite,pid,manager=mix;before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError):manager.execute(pid,AudioMixCommand(target=target,changes=changes))
    assert suite.get_project(pid)==before and not manager.can_undo(pid)


def test_cycle_between_real_buses_refuses_and_preserves_first_valid_route(mix):
    suite,pid,manager=mix
    manager.execute(pid,AudioMixCommand(target='dialogue',changes={'output':'music'}))
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError,match='ciclo'):manager.execute(pid,AudioMixCommand(target='music',changes={'output':'dialogue'}))
    assert suite.get_project(pid)==before and len(manager.describe_stack(pid))==1


def test_delete_undo_redo_restores_routes_in_active_and_inactive_sequence(mix):
    suite,pid,manager=mix
    manager.execute(pid,AudioMixCommand(operation='create',target='speech',changes={'name':'Speech','kind':'voice'}))
    manager.execute(pid,AudioMixCommand(operation='route',target='voice',changes={'submixId':'speech'}))
    original=suite.get_project(pid)['activeSequenceId']
    project=suite.create_sequence(pid,SequenceCreate(expectedRevision=suite.get_project(pid)['revision'],name='Other'))
    other=next(s['sequenceId'] for s in project['sequences'] if s['sequenceId']!=original)
    suite.open_sequence(pid,SequenceOpen(expectedRevision=project['revision'],sequenceId=other))
    manager.execute(pid,AudioMixCommand(operation='remove',target='speech'))
    def routes():
        p=suite.get_edit_state(pid)
        return [next(t for t in s['tracks'] if t['trackId']=='voice')['submixId'] for s in p['sequenceState']['sequences']]
    assert routes()==['dialogue','dialogue']
    manager.undo(pid);assert routes()==['speech','speech']
    assert suite.get_project(pid)['activeSequenceId']==other
    manager.redo(pid);assert routes()==['dialogue','dialogue']


def test_undo_create_refuses_new_unrelated_reference_and_keeps_history(mix):
    suite,pid,manager=mix
    manager.execute(pid,AudioMixCommand(operation='create',target='speech',changes={'name':'Speech','kind':'voice'}))
    suite.patch_submix(pid,'music',SubmixPatch(expectedRevision=suite.get_project(pid)['revision'],output='speech'))
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError):manager.undo(pid)
    assert suite.get_project(pid)==before and manager.can_undo(pid)


def test_undo_conflict_refuses_without_losing_action_and_noncontinuous_edits_do_not_merge(mix):
    suite,pid,manager=mix
    manager.execute(pid,AudioMixCommand(target='dialogue',changes={'volume':.4},coalesce_key='gain'))
    suite.patch_submix(pid,'dialogue',SubmixPatch(expectedRevision=suite.get_project(pid)['revision'],volume=.9))
    manager.execute(pid,AudioMixCommand(target='dialogue',changes={'volume':.2},coalesce_key='gain'))
    assert len(manager.describe_stack(pid))==2
    manager.undo(pid);assert next(b for b in suite.get_project(pid)['submixes'] if b['id']=='dialogue')['volume']==.9
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError,match='mudou'):manager.undo(pid)
    assert suite.get_project(pid)==before and manager.can_undo(pid)


def test_effect_chain_normalizes_registry_values_and_rejects_unknown_atomically(mix):
    suite,pid,manager=mix
    manager.execute(pid,AudioMixCommand(target='dialogue',changes={'effects':[{'type':'low_pass','params':{'frequencia':900,'polo':1.9}}]}))
    effects=next(b for b in suite.get_project(pid)['submixes'] if b['id']=='dialogue')['effects']
    assert effects[0]['id'] and effects[0]['params']['polo']==1
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError,match='desconhecido'):
        manager.execute(pid,AudioMixCommand(target='dialogue',changes={'effects':[{'type':'future'}]}))
    assert suite.get_project(pid)==before
    manager.undo(pid);manager.redo(pid)
    assert next(b for b in suite.get_project(pid)['submixes'] if b['id']=='dialogue')['effects']==effects


def test_master_delete_and_unknown_route_refuse(mix):
    suite,pid,manager=mix;before=suite.get_project(pid)
    for command in (AudioMixCommand(operation='remove',target='master'),AudioMixCommand(operation='route',target='voice',changes={'submixId':'missing'})):
        with pytest.raises(EditorSuiteError):manager.execute(pid,command)
    assert suite.get_project(pid)==before and not manager.can_undo(pid)


def test_solo_keeps_descendants_and_output_path_without_enabling_siblings_and_master_mute_works():
    from editor_core.submix import normalize_submixes,buses_audiveis
    rows=normalize_submixes([{'id':'child','output':'dialogue'}, {'id':'sibling','output':'dialogue'},
        {'id':'dialogue','output':'group'}, {'id':'group'}, {'id':'music'}, {'id':'master'}])
    next(b for b in rows if b['id']=='child')['solo']=True
    assert buses_audiveis(rows)=={'child','dialogue','group','master'}
    next(b for b in rows if b['id']=='child')['solo']=False
    next(b for b in rows if b['id']=='dialogue')['solo']=True
    assert buses_audiveis(rows)=={'child','sibling','dialogue','group','master'}
    next(b for b in rows if b['id']=='child')['muted']=True
    assert 'child' not in buses_audiveis(rows)
    next(b for b in rows if b['id']=='master')['muted']=True
    assert 'master' not in buses_audiveis(rows)


@pytest.mark.ffmpeg
def test_solo_child_carries_through_parent_without_leaking_parents_direct_input():
    import subprocess,shutil
    import numpy as np
    from editor_core.render_graph import build_submix_graph
    filters,label=build_submix_graph([('child_input','child'),('parent_input','parent')],
        [{'id':'child','output':'parent','solo':True},{'id':'parent'},{'id':'master'}])
    graph='[0:a]anull[child_input];[1:a]anull[parent_input];'+';'.join(filters)
    result=subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','lavfi','-i','sine=frequency=440:duration=1:sample_rate=48000',
        '-f','lavfi','-i','sine=frequency=1000:duration=1:sample_rate=48000','-filter_complex',graph,'-map','['+label+']','-f','f32le','-ac','1','-'],capture_output=True,timeout=15)
    assert result.returncode==0,result.stderr
    values=np.frombuffer(result.stdout,dtype='<f4')[4800:43200].astype(float)
    def amplitude(hz):return abs(np.mean(values*np.exp(-2j*np.pi*hz*np.arange(len(values))/48000)))*2
    assert amplitude(440)>.12 and amplitude(1000)<.00001
