"""Regional preview clocks and request isolation, without physical devices."""
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QGuiApplication

from app.bootstrap import create_suite, shutdown_suite
from desktop.controllers.player_controller import PlayerController
from desktop.controllers.preview_controller import PreviewController
from editor_core.preview_cache import eligible
from editor_suite import EditorSuiteError, PreviewCreate, ProjectCreate


def test_missing_marks_refuse_before_creating_work(tmp_path):
    suite = create_suite(tmp_path / 'suite')
    try:
        p = suite.create_project(ProjectCreate(name='Região'))
        assert not PreviewCreate(expectedRevision=p['revision']).regionOnly
        with pytest.raises(EditorSuiteError) as caught:
            suite.start_preview(p['projectId'], PreviewCreate(expectedRevision=p['revision'], regionOnly=True))
        assert caught.value.code == 'REGION_EMPTY'
        assert not suite._preview_jobs
        assert suite.get_project(p['projectId']) == p
    finally:
        shutdown_suite(suite)


def test_region_does_not_populate_full_sequence_segments():
    metadata = dict(fps=30, duration=120)
    assert eligible(metadata, dict(segmentCache=True))
    assert not eligible(metadata, dict(segmentCache=True, regionOnly=True))


def test_controller_separates_marks_mode_and_full_preview():
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    controller = PreviewController(SimpleNamespace())
    p = dict(projectId='region', revision=1, assets=[], region={'in':2, 'out':4})
    try:
        full = controller._fingerprint(p)
        controller.setRegionOnly(True)
        a = controller._fingerprint(p)
        p['region']['in'] = 2.5
        b = controller._fingerprint(p)
        assert len({full, a, b}) == 3
        controller.setRegionOnly(False)
        assert controller._fingerprint(p) == full
    finally:
        controller.shutdown()


def test_regional_decoder_clock_stays_in_global_crossfade_time():
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    player = PlayerController()
    try:
        player._seq = SimpleNamespace(clamp=lambda t:max(0, min(12, t)), duration=12)
        player._composed_meta = dict(regionOnly=True, outputStart=5, outputEnd=7,
            timeMap=[[0,0], [4,3]], fps=30, duration=2,
            frameClock=dict(rate='30',timeBase='1/15360',frames=60))
        # Timeline 6 s maps to global output 5 s, local file zero.
        assert player._preview_bounds() == (6, 8)
        assert player._timeline_time(.5) == 6.5
        assert player._paused_preview_target(6.5)[1] == 500000
        assert not player._preview_contains(5.99)
        assert not player._preview_contains(8.01)
        assert player._preview_contains(6) and player._preview_contains(8)
        assert player._paused_preview_target(8)[1] == 1966667
    finally:
        player._seq = None
        player._player.setSource(__import__('PySide6.QtCore',fromlist=['QUrl']).QUrl())
