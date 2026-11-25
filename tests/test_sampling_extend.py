"""Extending inside the saved window restores hidden ramp segments."""
import copy

import pytest

from editor_suite import ProjectCreate, ClipCreate, ClipRateStretch
from editor_core.video_sampling import ensure_sampling_window, sampling_window
from editor_core.edit_commands import EditCommandManager, TemporalEditCommand
from editor_core.temporal_map import ClipTimeMap
from editor_core.common import EditorSuiteError
from copilot.task_groups import get_history
from tests.test_sequences import suite as shared_suite, _inject_asset

suite = shared_suite


def prepared(suite, reverse=False, right=False):
    pid = suite.create_project(ProjectCreate(name='restore hidden ramp'))['projectId']
    _inject_asset(suite, pid, 'samplemedia', 'video', 10)
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'], track='video',
        assetId='samplemedia', sourceStart=0, sourceEnd=10, reverse=reverse,
        speedRamp=[{'t':0,'speed':1},{'t':1,'speed':2}] if right else [{'t':0,'speed':16},{'t':.25,'speed':1}]))
    p = suite._load_project(pid); c = p['clips'][0]; ensure_sampling_window(c)
    original = ClipTimeMap.from_clip(c)
    suite._trim_source_window(c, .1 if right else .5, .8 if right else 1.5)
    c['timelineStart'] = .1 if right else .5
    normalized = suite._normalize_clip(p, c);c.clear();c.update(normalized)
    suite._save_project(p)
    return pid, c['clipId'], original


@pytest.mark.parametrize('reverse,right',[(False,False),(True,False),(False,True),(True,True)])
def test_extend_restores_original_hidden_rates_with_one_history(suite, reverse, right):
    pid, cid, original = prepared(suite, reverse, right)
    before = suite._load_project(pid)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, TemporalEditCommand(clip_id=cid, mode='extend', edge='end' if right else 'start',
                                             value=1.4 if right else .1))
    after = suite._load_project(pid); c = after['clips'][0]; w = sampling_window(c)
    assert w.start == pytest.approx(.1) and w.end == pytest.approx(1.4 if right else 1.5)
    assert c['speedRamp'][0]['speed'] == (1 if right else 16)
    assert c['speedRamp'][1]['speed'] == (2 if right else 1)
    assert c['speedRamp'][1]['t'] == pytest.approx(.9 if right else .15)
    assert c['sourceStart'] == pytest.approx(min(original.source_at(w.start),original.source_at(w.end)))
    assert c['sourceEnd'] == pytest.approx(max(original.source_at(w.start),original.source_at(w.end)))
    assert ClipTimeMap.from_clip(c).output_duration == pytest.approx(w.end-w.start)
    assert after['revision'] == before['revision']+1
    manager.undo(pid);assert suite._load_project(pid)['clips'] == before['clips']
    manager.redo(pid);assert suite._load_project(pid)['clips'] == after['clips']


def test_extend_refuses_to_reveal_hidden_rate_above_public_limit_without_writing(suite):
    pid, cid, _ = prepared(suite)
    p = suite._load_project(pid)
    suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=p['revision'],targetDuration=.5))
    before = suite._load_project(pid)
    with pytest.raises(EditorSuiteError,match='velocidade fora'):
        EditCommandManager(suite,get_history(suite)).execute(pid,TemporalEditCommand(
            clip_id=cid,mode='extend',edge='start',value=.3))
    assert suite._load_project(pid)==before


def test_repeated_trim_after_restore_keeps_the_original_sampling_clock(suite):
    pid, cid, _ = prepared(suite)
    p=suite._load_project(pid); c=p['clips'][0];original=copy.deepcopy(sampling_window(c).timing)
    suite._trim_source_window(c,-.4,1)
    suite._trim_source_window(c,.2,1)
    w=sampling_window(c)
    assert w.timing==original and w.start==pytest.approx(.3) and w.end==pytest.approx(1.1)
