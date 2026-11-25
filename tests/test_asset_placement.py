"""The indication and commit agree, refuse invalid lanes and keep one undo entry."""
import json
import pytest
from tests.test_timeline_edicao import ctl as shared_ctl, _inject_asset
from editor_suite import ClipCreate, EditorSuiteError

ctl = shared_ctl


def asset(suite, pid, kind='video', name='media'):
    return _inject_asset(suite, pid, name, kind, 2.0)


def test_collision_preview_is_read_only_and_matches_commit_and_undo(ctl):
    suite, controller, pid = ctl
    aid = asset(suite, pid)
    assert controller.addClipFromAsset('video', aid, 1)
    controller.selectClip(suite.get_project(pid)['clips'][0]['clipId'])
    controller.setPlayhead(.5)
    before = suite._project_path(pid).read_bytes()
    plan = controller.previewAssetDrop('video', aid, 1.02)
    assert plan['valid'] and plan['timelineStart'] == 3 and plan['duration'] == 2
    assert suite._project_path(pid).read_bytes() == before
    selected = controller.selectedClipId
    assert controller.commitAssetDrop(plan)
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 2 and clips[-1]['timelineStart'] == 3 and clips[-1]['audioLinked']
    assert controller.selectedClipId == selected and controller.playhead == .5
    controller.undoLast()
    assert len(suite.get_project(pid)['clips']) == 1
    controller.redoLast()
    assert len(suite.get_project(pid)['clips']) == 2


@pytest.mark.parametrize('problem', ['locked', 'missing', 'kind'])
def test_core_and_preview_refuse_invalid_track_without_writes(ctl, problem):
    suite, controller, pid = ctl
    aid = asset(suite, pid)
    track = 'video'
    if problem == 'locked':
        p = suite._load_project(pid)
        next(t for t in p['tracks'] if t['trackId'] == 'video')['locked'] = True
        suite._save_project(p)
    elif problem == 'missing':
        track = 'no-such-lane'
    else:
        track = 'voice'
    before = suite._project_path(pid).read_bytes()
    assert not controller.previewAssetDrop(track, aid, 0)['valid']
    with pytest.raises(EditorSuiteError):
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
                       track='video', trackId=track, assetId=aid))
    assert suite._project_path(pid).read_bytes() == before


def test_stale_drop_and_different_project_cannot_commit(ctl):
    suite, controller, pid = ctl
    aid = asset(suite, pid)
    plan = controller.previewAssetDrop('video', aid, .5)
    assert controller.setDefaultImageDuration(2.5)
    before = suite._project_path(pid).read_bytes()
    assert not controller.commitAssetDrop(plan)
    assert suite._project_path(pid).read_bytes() == before
    plan['projectId'] = 'different-project'
    assert not controller.commitAssetDrop(plan)


def test_image_duration_is_persistent_editable_undoable_and_used_by_add(ctl):
    suite, controller, pid = ctl
    aid = asset(suite, pid, 'image', 'still')
    assert controller.defaultImageDuration == 4
    assert controller.setDefaultImageDuration(2.5)
    plan = controller.previewAssetDrop('video', aid, .51)
    assert plan['valid'] and plan['duration'] == 2.5
    assert controller.commitAssetDrop(plan)
    clip = suite.get_project(pid)['clips'][0]
    assert clip['duration'] == 2.5 and clip['timelineStart'] == pytest.approx(1/2, abs=.001)
    controller.undoLast(); controller.undoLast()
    assert controller.defaultImageDuration == 4 and not suite.get_project(pid)['clips']
    controller.redoLast(); controller.redoLast()
    assert controller.defaultImageDuration == 2.5
    assert json.loads(suite._project_path(pid).read_text(encoding='utf-8'))['settings']['stillImageDuration'] == 2.5
    controller.setProjectId(pid)
    assert controller.defaultImageDuration == 2.5


@pytest.mark.parametrize('duration', [0, float('nan'), float('inf'), 86401])
def test_invalid_image_duration_does_not_write(ctl, duration):
    suite, controller, pid = ctl
    before = suite._project_path(pid).read_bytes()
    assert not controller.setDefaultImageDuration(duration)
    assert suite._project_path(pid).read_bytes() == before
