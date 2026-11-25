"""Source montage must honor a named track and protect other lanes."""
from __future__ import annotations

import pytest
from PySide6.QtGui import QGuiApplication

from desktop.controllers.timeline_controller import TimelineController
from editor_core.common import TrackCreate, TrackPatch
from tests.test_media_remove import case as shared_case, files as shared_files

case, files = shared_case, shared_files
pytestmark = pytest.mark.ffmpeg


@pytest.fixture(autouse=True)
def application():
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app


@pytest.mark.parametrize('method', ['insertAssetRange', 'overwriteAssetRange'])
def test_named_video_target_receives_source_range_without_touching_default_lane(case, method):
    suite, pid, aid, *_ = case
    project = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'],
                                             kind='video', name='Plano de cima'))
    tid = next(t['trackId'] for t in project['tracks'] if t['name'] == 'Plano de cima')
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    assert getattr(timeline, method)(aid, tid, .5, 1, 2)
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 1
    assert clips[0]['trackId'] == tid
    assert clips[0]['sourceStart'] == 1 and clips[0]['sourceEnd'] == 2
    assert clips[0]['timelineStart'] == .5


@pytest.mark.parametrize('method', ['insertAssetRange', 'overwriteAssetRange'])
def test_locked_named_target_never_falls_back_to_default_lane(case, method):
    suite, pid, aid, *_ = case
    project = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'],
                                             kind='video', name='Protegida'))
    tid = next(t['trackId'] for t in project['tracks'] if t['name'] == 'Protegida')
    suite.patch_track(pid, tid, TrackPatch(expectedRevision=project['revision'], locked=True))
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    before = suite._project_path(pid).read_bytes()
    assert not getattr(timeline, method)(aid, tid, .5, 1, 2)
    assert suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('method', ['insertAsset', 'overwriteAsset', 'insertAssetRange', 'overwriteAssetRange'])
def test_missing_target_never_writes_to_default_lane(case, method):
    suite, pid, aid, *_ = case
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    before = suite._project_path(pid).read_bytes()
    args = (aid, 'video:removed', .5)
    if method.endswith('Range'):
        args += (1, 2)
    assert not getattr(timeline, method)(*args)
    assert suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize('method', ['insertAsset', 'overwriteAsset'])
def test_whole_asset_respects_named_target_and_undo(case, method):
    suite, pid, aid, *_ = case
    project = suite.add_track(pid, TrackCreate(expectedRevision=suite.get_project(pid)['revision'],
                                             kind='video', name='Destino inteiro'))
    tid = next(t['trackId'] for t in project['tracks'] if t['name'] == 'Destino inteiro')
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    assert getattr(timeline, method)(aid, tid, .5)
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 1 and clips[0]['trackId'] == tid
    assert clips[0]['sourceStart'] == 0 and clips[0]['sourceEnd'] == 4
    assert timeline.undoLast() and suite.get_project(pid)['clips'] == []
    assert timeline.redoLast() and suite.get_project(pid)['clips'] == clips
