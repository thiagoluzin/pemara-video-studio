"""Preview quality is a real render/cache input, never an export preference."""
from types import SimpleNamespace

from editor_suite import PreviewCreate
from editor_core.render import RenderMixin
from editor_core.preview_cache import segment_plan
from desktop.controllers.preview_controller import PreviewController
from tests.test_preview_dependencies import setup_plan as shared_plan

setup_plan = shared_plan


def test_preview_quality_is_explicit_and_preserves_legacy_default():
    assert PreviewCreate(expectedRevision=1).highQualityPlayback is True
    assert PreviewCreate(expectedRevision=1,highQualityPlayback=False).highQualityPlayback is False


def test_preview_draft_changes_video_pipeline_without_changing_audio_or_export():
    high = RenderMixin._encoder_settings('preview', {'resolutionDivisor':2,'highQualityPlayback':True})
    draft = RenderMixin._encoder_settings('preview', {'resolutionDivisor':2,'highQualityPlayback':False})
    assert high['crf'] < draft['crf'] and high['preset'] != draft['preset']
    assert high['audioKbps'] == draft['audioKbps'] == 192
    assert RenderMixin._encoder_settings('quality', {'highQualityPlayback':False}) == RenderMixin._encoder_settings('quality', {})


def test_quality_changes_identity_but_not_the_independent_resolution_choices():
    controller = PreviewController(SimpleNamespace())
    project = {'projectId':'preview-quality','revision':1,'assets':[]}
    high = controller._fingerprint(project)
    controller.setHighQualityPlayback(False)
    assert not controller.highQualityPlayback and controller._fingerprint(project) != high
    assert controller.playbackDivisor == controller.pausedDivisor == 1
    controller.setHighQualityPlayback(True)
    assert controller._fingerprint(project) == high
    controller.shutdown()


def test_segment_cache_cannot_mix_high_quality_and_draft(setup_plan):
    suite, project, metadata = setup_plan
    high = segment_plan(suite,project,{'resolutionDivisor':1,'highQualityPlayback':True},metadata)
    draft = segment_plan(suite,project,{'resolutionDivisor':1,'highQualityPlayback':False},metadata)
    default = segment_plan(suite,project,{'resolutionDivisor':1},metadata)
    assert high == default
    assert all(a['key'] != b['key'] for a,b in zip(high,draft,strict=True))


def test_explicit_rebuild_survives_revision_change_before_dispatch():
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    project={'projectId':'preview-quality','revision':1,'assets':[],'clips':[{'track':'video'}]}
    def forbidden(**kwargs):
        raise AssertionError('Explicit rebuild attempted to load an old cached preview')
    suite=SimpleNamespace(get_project=lambda _pid:project,preview_state=lambda *args,**kwargs:forbidden(**kwargs))
    controller=PreviewController(suite)
    controller._project_id=project['projectId'];controller._managed=True
    controller._identity=controller._fingerprint(project)
    controller.retry()
    project['revision']=2
    try:
        controller.refresh()
        assert controller.state=='waiting',controller.message
        assert controller._rebuild_cache and controller._debounce.isActive()
        suite.preview_state=lambda *args,**kwargs:None
        controller.setHighQualityPlayback(False)
        assert not controller._rebuild_cache
    finally:
        controller.shutdown()


def test_composed_seek_keeps_pending_until_the_current_media_is_loaded():
    from PySide6.QtMultimedia import QMediaPlayer
    from desktop.controllers.player_controller import PlayerController
    calls=[]
    status=[QMediaPlayer.MediaStatus.LoadingMedia]
    decoder=SimpleNamespace(mediaStatus=lambda:status[0],pause=lambda:calls.append('pause'),
        setPosition=lambda value:calls.append(value))
    controller=SimpleNamespace(_pending=(2401,False),_mode='sequence',_managed_preview=lambda:True,
        _player=decoder,_source_cue=None,_preroll=True)
    PlayerController._apply_pending(controller)
    assert controller._pending==(2401,False) and calls==[]
    status[0]=QMediaPlayer.MediaStatus.LoadedMedia
    PlayerController._apply_pending(controller)
    assert controller._pending is None and calls==['pause',2401]
