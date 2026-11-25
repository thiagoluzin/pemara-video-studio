"""The selected cut edits every eligible target, or none when one is locked."""
import pytest
from tests.test_timeline_edicao import ctl as shared_ctl, _video
from editor_suite import TrackCreate, ClipPatch, TrackPatch

ctl = shared_ctl


def populate(ctl):
    suite, controller, pid = ctl
    aid = _video(suite, pid, 'selectedcut', 4)
    assert controller.addClipFromAsset('video', aid, 0)
    project = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'], kind='video', name='V2'))
    target = next(t['trackId'] for t in project['tracks'] if t['kind'] == 'video' and t['trackId'] != 'video')
    controller.refresh()
    assert controller.addClipFromAsset(target, aid, 0)
    ids = [c['clipId'] for c in suite.get_project(pid)['clips']]
    controller.selectClip(ids[1]); controller.addToSelection(ids[0]); controller.setPlayhead(1)
    return suite, controller, pid, ids, target


def test_selected_cut_edits_both_lanes_once_and_restores_selection(ctl):
    suite, controller, pid, ids, _ = populate(ctl)
    before = suite.get_project(pid); index = controller.historyIndex
    selected = controller.selectedClipIds
    assert controller.splitSelectedAtPlayhead()
    after = suite.get_project(pid)
    assert len(after['clips']) == 4 and controller.historyIndex == index+1
    assert after['revision'] == before['revision']+1
    assert not controller.selectedClipIds
    assert controller.undoLast()['ok']
    assert suite.get_project(pid)['clips'] == before['clips'] and controller.selectedClipIds == selected
    assert controller.redoLast()['ok'] and suite.get_project(pid)['clips'] == after['clips']


@pytest.mark.parametrize('lock', ['clip', 'track'])
def test_locked_secondary_target_refuses_whole_selected_cut(ctl, lock):
    suite, controller, pid, ids, track = populate(ctl)
    revision = suite.get_project(pid)['revision']
    if lock == 'clip': suite.patch_clip(pid, ids[1], ClipPatch(expectedRevision=revision, locked=True))
    else: suite.patch_track(pid, track, TrackPatch(expectedRevision=revision, locked=True))
    controller.refresh()
    before = suite._project_path(pid).read_bytes(); index = controller.historyIndex
    assert not controller.splitSelectedAtPlayhead()
    assert suite._project_path(pid).read_bytes() == before and controller.historyIndex == index
    assert set(controller.selectedClipIds) == set(ids)


def test_non_crossing_primary_does_not_hide_another_selected_cut(ctl):
    suite, controller, pid, ids, _ = populate(ctl)
    assert controller.moveClip(ids[1], 4)
    controller.makePrimary(ids[1])
    assert controller.splitSelectedAtPlayhead()
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 3
    assert next(c for c in clips if c['clipId'] == ids[1])['timelineStart'] == 4


def test_too_short_split_refuses_all_targets_and_boundary_is_noop(ctl):
    suite, controller, pid, _, _ = populate(ctl)
    before = suite._project_path(pid).read_bytes(); index = controller.historyIndex
    for at in [0, .05, 4]:
        controller.setPlayhead(at)
        assert not controller.splitSelectedAtPlayhead()
        assert suite._project_path(pid).read_bytes() == before and controller.historyIndex == index
