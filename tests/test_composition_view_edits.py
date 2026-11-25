"""Corte no tempo visivel com um commit/historico contra o membro real."""
import copy
import pytest

from editor_suite import ClipPatch
from editor_core.group_composition import mapped_flatten_group
from desktop.controllers.timeline_controller import TimelineController
from copilot.task_groups import get_history
from tests.test_sequences import suite as shared_suite, _dois_clipes_aninhados

suite = shared_suite


def fixture(suite, mode='forward'):
    pid, p = _dois_clipes_aninhados(suite)
    cid = p['clips'][0]['clipId']
    fields = dict(sourceStart=.5, sourceEnd=3.5)
    if mode == 'reverse':fields['reverse'] = True
    if mode == 'ramp':fields['speedRamp'] = [{'t': 0, 'speed': 1}, {'t': .5, 'speed': 2}]
    if mode == 'freeze':fields['freeze'] = True
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'], **fields))
    raw = suite._load_project(pid);parent = raw['clips'][0]
    child = next(s for s in raw['sequences'] if s['sequenceId'] == parent['sequenceId'])
    if mode == 'child-freeze':child['clips'][0]['freeze'] = True
    group, members = mapped_flatten_group(child, parent)
    raw['clips'] = members;raw['compositionGroups'] = [group]
    suite._save_project(raw)
    timeline = TimelineController(suite);timeline.setProjectId(pid);timeline.selectClip(members[0]['clipId'])
    return pid, timeline, members[0]['clipId']


@pytest.mark.parametrize('mode,at,expected', [
    ('forward', .5, 1), ('reverse', 2, 1.5), ('ramp', .8, 1.6), ('child-freeze', .5, 1),
])
def test_split_visible_view_uses_member_time_and_shared_undo_redo(suite, mode, at, expected):
    pid, timeline, cid = fixture(suite, mode)
    try:
        before = suite._load_project(pid);model = timeline.compositionMemberViews(cid)
        row = next(v for v in model['views'] if v['clipId'] == cid and v['timelineStart'] < at < v['timelineEnd'])
        assert timeline.splitCompositionView(cid, row['viewId'], at, model['contextToken'])
        after = suite._load_project(pid)
        assert after['revision'] == before['revision']+1 and len(after['clips']) == 3
        assert after['compositionGroups'] == before['compositionGroups']
        assert get_history(suite).states(pid)['index'] == 1
        head = next(c for c in after['clips'] if c['clipId'] == cid)
        tail = next(c for c in after['clips'] if c['clipId'] not in {v['clipId'] for v in before['clips']})
        assert head['duration'] == pytest.approx(expected) and tail['timelineStart'] == pytest.approx(expected)
        assert tail['duration'] == pytest.approx(2-expected)
        assert head['compositionGroupIds'] == tail['compositionGroupIds'] == before['clips'][0]['compositionGroupIds']
        if mode == 'child-freeze':
            assert head['freeze'] and tail['freeze'] and head['sourceStart'] == tail['sourceStart'] == 0
        assert timeline.selectedClipId == tail['clipId']
        assert timeline.undoLast().get('ok')
        undone = suite._load_project(pid)
        assert undone['clips'] == before['clips'] and undone['compositionGroups'] == before['compositionGroups']
        assert timeline.selectedClipId == cid
        assert timeline.redoLast().get('ok')
        redone = suite._load_project(pid)
        assert redone['clips'] == after['clips'] and redone['compositionGroups'] == after['compositionGroups']
        assert timeline.selectedClipId == tail['clipId']
    finally:
        timeline.deleteLater()


@pytest.mark.parametrize('reason', ['freeze', 'locked', 'stale', 'boundary'])
def test_view_split_refusals_preserve_project_storage_and_action_history(suite, reason):
    pid, timeline, cid = fixture(suite, 'freeze' if reason == 'freeze' else 'forward')
    try:
        if reason == 'locked':
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=timeline.revision, locked=True));timeline.refresh()
        model = timeline.compositionMemberViews(cid);row = next(v for v in model['views'] if v['clipId'] == cid)
        if reason == 'stale':
            suite.patch_clip(pid, cid, ClipPatch(expectedRevision=timeline.revision, volume=.4));timeline.refresh()
        before = suite._load_project(pid);storage = copy.deepcopy(suite.list_history(pid))
        actions = copy.deepcopy(get_history(suite).states(pid));errors = [];timeline.errorOccurred.connect(errors.append)
        at = row['timelineStart'] if reason == 'boundary' else .5
        assert not timeline.splitCompositionView(cid, row['viewId'], at, model['contextToken'])
        assert suite._load_project(pid) == before and suite.list_history(pid) == storage
        assert get_history(suite).states(pid) == actions and errors
    finally:
        timeline.deleteLater()
