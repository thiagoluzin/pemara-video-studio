"""Slip translates media coordinates without rebasing a fragment's sample clock."""
import copy

import pytest

from editor_suite import ProjectCreate, ClipCreate, ClipSplit, ClipSlip
from editor_core.video_sampling import ensure_sampling_window, sampling_window, shift_sampling_window
from editor_core.edit_commands import EditCommandManager, SlipClipCommand
from editor_core.render_graph import build_video_graph
from copilot.task_groups import get_history
from tests.test_sequences import suite as shared_suite, _inject_asset

suite = shared_suite


@pytest.mark.parametrize('reverse,delta,ramp', [
    (False, -.4, False), (False, -.413579, False),
    (True, .4, False), (False, -.4, True),
])
def test_slip_preserves_sample_grid_and_hidden_ramp(suite, reverse, delta, ramp):
    pid = suite.create_project(ProjectCreate(name='sampling slip'))['projectId']
    _inject_asset(suite, pid, 'samplemedia', 'video', 3)
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId='samplemedia', sourceStart=.2, sourceEnd=2.8, reverse=reverse,
        speedRamp=[{'t': 0, 'speed': 2}, {'t': .2, 'speed': 1}] if ramp else []))
    p = suite._load_project(pid)
    ensure_sampling_window(p['clips'][0]); suite._save_project(p)
    p = suite._load_project(pid); cid = p['clips'][0]['clipId']
    suite.split_clip(pid, cid, ClipSplit(expectedRevision=p['revision'], atSeconds=.816666))
    before = suite._load_project(pid)
    tail = next(c for c in before['clips'] if c['clipId'] != cid)
    old = sampling_window(tail)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, SlipClipCommand(clip_id=tail['clipId'], delta=delta))
    after = suite._load_project(pid)
    target = next(c for c in after['clips'] if c['clipId'] == tail['clipId'])
    new = sampling_window(target)
    assert new.frame_bounds(30) == old.frame_bounds(30)
    assert (new.start, new.end, new.rate, new.offset) == (old.start, old.end, old.rate, old.offset)
    assert new.timing.get('speedRamp') == old.timing.get('speedRamp')
    assert target['duration'] == tail['duration']
    assert target['timelineStart'] == tail['timelineStart']
    assert target['sourceStart'] == pytest.approx(tail['sourceStart']+delta)
    assert next(c for c in after['clips'] if c['clipId'] == cid) == before['clips'][0]
    graph, _, _ = build_video_graph([dict(target, input=0, sourceLimit=3)], 320, 240, 30)
    assert 'start_time=0' in ';'.join(graph)
    manager.undo(pid); assert suite._load_project(pid)['clips'] == before['clips']
    manager.redo(pid); assert suite._load_project(pid)['clips'] == after['clips']
    snapshot = copy.deepcopy(target)
    suite.slip_clip(pid, target['clipId'], ClipSlip(expectedRevision=suite.get_project(pid)['revision'], delta=-delta))
    back = next(c for c in suite._load_project(pid)['clips'] if c['clipId'] == tail['clipId'])
    assert sampling_window(back).frame_bounds(30) == old.frame_bounds(30)
    assert snapshot == target


def test_slip_sampling_accepts_an_implicit_original_source_end():
    clip = dict(track='video', sourceStart=.2, duration=2.6, speed=1)
    ensure_sampling_window(clip)
    shift_sampling_window(clip, .1)
    clip['sourceStart'] += .1
    window = sampling_window(clip)
    assert window.timing['sourceEnd'] == pytest.approx(2.9)
    assert window.frame_bounds(30) == (0, None, 0)
