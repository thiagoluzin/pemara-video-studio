"""The independent Source decoder follows asset identity and file generation."""
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QMediaPlayer
from editor_core.common import ProjectCreate

from tests.test_commands_desktop import evaluate
from tests.test_media_library_qml import click, choose
from tests.test_media_remove_qml import wait
from tests.test_source_assembly_qml import stage as shared_stage, files as shared_files, open_source

stage, files = shared_stage, shared_files
pytestmark = pytest.mark.ffmpeg


def test_relink_updates_source_uri_preserving_position_and_valid_marks(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    for pos, button in ((1, 'sourceMarkIn'), (2, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: mp.property('position') == pos * 1000)
        click(stage, button)
    evaluate(stage, 'sourceMonitor.irPara(1)')
    wait(lambda: mp.property('position') == 1000)
    ctl = stage['mediaController']
    aid = assets[0]['assetId']
    before = Path(QUrl(mp.property('source')).toLocalFile())
    assert ctl.relink.start(aid, QUrl.fromLocalFile(str(files['replacement'])).toString())
    wait(lambda: ctl.relink.progress == 100 and not ctl.relink.busy)
    expected = Path(ctl.playablePath(aid))
    assert expected != before
    wait(lambda: Path(QUrl(mp.property('source')).toLocalFile()) == expected
         and evaluate(stage, 'sourceMonitor.pendingReload === null') and mp.property('position') == 1000)
    assert (source.property('assetId'), source.property('sourceIn'), source.property('sourceOut')) == (aid, 1, 2)
    assert mp.property('playbackState') != QMediaPlayer.PlayingState
    assert source.property('lastError') == ''
    assert not stage['warnings'], stage['warnings']


def test_metadata_organization_does_not_reload_or_reset_source(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    evaluate(stage, 'sourceMonitor.irPara(1)')
    wait(lambda: mp.property('position') == 1000)
    uri = QUrl(mp.property('source'))
    ctl = stage['mediaController']
    assert ctl.library.setFavorite(assets[0]['assetId'], True)
    assert QUrl(mp.property('source')) == uri and mp.property('position') == 1000
    assert source.property('pendingReload') is None
    assert stage['timelineController'].undoLast()
    assert QUrl(mp.property('source')) == uri and mp.property('position') == 1000
    assert not stage['warnings'], stage['warnings']


def test_proxy_attach_toggle_and_detach_preserve_source_context(stage, files, tmp_path):
    pid, assets, _, source, mp = open_source(stage, files, tmp_path)
    ctl = stage['mediaController']
    aid = assets[0]['assetId']
    original = Path(ctl.playablePath(aid))
    clips = stage['suite'].get_project(pid)['clips']
    for pos, button in ((1, 'sourceMarkIn'), (2, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: mp.property('position') == pos * 1000)
        click(stage, button)
    evaluate(stage, 'sourceMonitor.irPara(1)')
    wait(lambda: mp.property('position') == 1000)
    assert ctl.attachProxyFile(aid, QUrl.fromLocalFile(str(files['replacement'])).toString())
    proxy = Path(ctl.playablePath(aid))
    assert proxy != original and proxy.exists()
    operations = [(lambda: None, proxy), (lambda: ctl.setProxyEnabled(False), original),
                  (lambda: ctl.setProxyEnabled(True), proxy), (lambda: ctl.detachProxy(aid), original)]
    for action, path in operations:
        assert action() is not False
        wait(lambda path=path: Path(QUrl(mp.property('source')).toLocalFile()) == path
             and evaluate(stage, 'sourceMonitor.pendingReload === null') and mp.property('position') == 1000)
        assert source.property('assetId') == aid
        assert (source.property('sourceIn'), source.property('sourceOut')) == (1, 2)
        assert mp.property('playbackState') != QMediaPlayer.PlayingState
    assert stage['suite'].get_project(pid)['clips'] == clips
    assert original.exists() and files['replacement'].exists()
    assert not stage['warnings'], stage['warnings']


def test_relink_shorter_unused_source_clears_invalid_marks_and_clamps_position(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    choose(stage, 'sourceAssetChooser', 1)
    wait(lambda: source.property('canMark') and mp.property('duration') == 4000)
    for pos, button in ((2, 'sourceMarkIn'), (3, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: mp.property('position') == pos * 1000)
        click(stage, button)
    ctl = stage['mediaController']
    assert ctl.relink.start(assets[1]['assetId'], QUrl.fromLocalFile(str(files['short'])).toString())
    wait(lambda: ctl.relink.progress == 100 and not ctl.relink.busy)
    wait(lambda: mp.property('duration') == 1000 and evaluate(stage, 'sourceMonitor.pendingReload === null'))
    assert (source.property('sourceIn'), source.property('sourceOut')) == (-1, -1)
    assert mp.property('position') == 1000
    assert 'Revise os pontos In/Out' in source.property('lastError')
    assert mp.property('playbackState') != QMediaPlayer.PlayingState
    assert not stage['warnings'], stage['warnings']


def test_removing_open_unused_asset_clears_source_and_undo_keeps_decoder_closed(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    choose(stage, 'sourceAssetChooser', 1)
    wait(lambda: source.property('canMark'))
    ctl = stage['mediaController']
    path = Path(ctl.playablePath(assets[1]['assetId']))
    assert ctl.removeAsset(assets[1]['assetId'])
    wait(lambda: source.property('assetId') == '' and QUrl(mp.property('source')).isEmpty())
    assert source.property('pendingReload') is None
    assert (source.property('sourceIn'), source.property('sourceOut')) == (-1, -1)
    assert path.exists() and files['replacement'].exists()
    assert stage['timelineController'].undoLast()
    assert any(a['assetId'] == assets[1]['assetId'] for a in ctl.assets)
    assert source.property('assetId') == '' and QUrl(mp.property('source')).isEmpty()
    assert not stage['warnings'], stage['warnings']


def test_failed_relink_keeps_the_existing_source_decoder_and_position(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    evaluate(stage, 'sourceMonitor.irPara(1)')
    wait(lambda: mp.property('position') == 1000)
    uri = QUrl(mp.property('source'))
    ctl = stage['mediaController']
    assert ctl.relink.start(assets[0]['assetId'], QUrl.fromLocalFile(str(files['corrupt'])).toString())
    wait(lambda: not ctl.relink.busy)
    assert ctl.relink.progress != 100
    assert QUrl(mp.property('source')) == uri and mp.property('position') == 1000
    assert source.property('assetId') == assets[0]['assetId'] and source.property('pendingReload') is None
    assert not stage['warnings'], stage['warnings']


def test_new_project_cancels_pending_source_reload(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    ctl = stage['mediaController']
    other = stage['suite'].create_project(ProjectCreate(name='Troca durante carregamento'))['projectId']
    assert ctl.attachProxyFile(assets[0]['assetId'], QUrl.fromLocalFile(str(files['replacement'])).toString())
    assert stage['projectController'].openProject(other)
    wait(lambda: source.property('assetId') == '' and QUrl(mp.property('source')).isEmpty())
    assert source.property('pendingReload') is None
    assert (source.property('sourceIn'), source.property('sourceOut')) == (-1, -1)
    assert not stage['warnings'], stage['warnings']


def test_missing_selected_file_keeps_decoder_closed_then_recovers_by_relink(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    ctl = stage['mediaController']
    path = Path(ctl.playablePath(assets[1]['assetId']))
    # Windows locks decoded files: move an unused private fixture before selection.
    path.rename(path.with_suffix('.private-missing'))
    choose(stage, 'sourceAssetChooser', 1)
    wait(lambda: QUrl(mp.property('source')).isEmpty())
    assert source.property('assetId') == assets[1]['assetId']
    assert source.property('pendingReload') is None and not source.property('canMark')
    assert 'indisponível' in source.property('lastError')
    assert ctl.relink.start(assets[1]['assetId'], QUrl.fromLocalFile(str(files['replacement'])).toString())
    wait(lambda: ctl.relink.progress == 100 and not ctl.relink.busy)
    wait(lambda: source.property('canMark') and evaluate(stage, 'sourceMonitor.pendingReload === null'))
    assert source.property('lastError') == ''
    assert not stage['warnings'], stage['warnings']
