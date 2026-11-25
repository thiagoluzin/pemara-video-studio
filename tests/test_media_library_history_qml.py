"""Library actions share timeline history through actual QML gestures."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.test_media_library_qml import (
    click, files as shared_files, media_digests, setup, stage as shared_stage, text, choose, wait,
)

stage, files = shared_stage, shared_files

pytestmark = pytest.mark.ffmpeg


def test_favorite_keyboard_undo_redo_preserves_timeline_and_media(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    suite = stage['suite']
    aid = assets[0]['assetId']
    clips = suite.get_project(pid)['clips']
    selected = stage['timelineController'].selectedClipIds
    digests = media_digests(stage, pid, assets)
    click(stage, 'mediaFavorite_' + aid)
    assert suite.get_project(pid)['assets'][0].get('favorite') is True
    QTest.keyClick(stage['win'], Qt.Key_Z, Qt.ControlModifier)
    QTest.qWait(100)
    assert not suite.get_project(pid)['assets'][0].get('favorite', False)
    QTest.keyClick(stage['win'], Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    QTest.qWait(100)
    assert suite.get_project(pid)['assets'][0]['favorite'] is True
    assert suite.get_project(pid)['clips'] == clips
    assert stage['timelineController'].selectedClipIds == selected
    assert stage['timelineController'].playhead == .5
    assert media_digests(stage, pid, assets) == digests
    assert not stage['warnings'], stage['warnings']


def test_history_panel_jump_updates_library_and_preserves_source(stage, files, tmp_path):
    from tests.test_commands_desktop import evaluate
    pid, assets = setup(stage, files, tmp_path)
    path = stage['suite']._project_dir(pid) / assets[1]['relativePath']
    player, timeline = stage['playerController'], stage['timelineController']
    assert player.reloadRelinkedFile(str(path), 1000, False)
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    click(stage, 'mediaFavorite_' + assets[1]['assetId'])
    evaluate(stage, 'abaFerramentas = 7')
    QTest.qWait(300)
    assert timeline.canUndo()
    click_history_row(stage, 0)
    wait(lambda: timeline.historyIndex == 0)
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    assert not stage['mediaController'].assets[1]['favorite']
    assert timeline.canRedo()
    click_history_row(stage, 1)
    wait(lambda: timeline.historyIndex == 1)
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    assert stage['mediaController'].assets[1]['favorite']
    assert player.mode == 'file' and player.source == str(path) and not player.playing
    assert abs(player.position - 1000) < 100 and timeline.playhead == .5
    assert not stage['warnings'], stage['warnings']


def visual_items(item):
    for child in item.childItems():
        yield child
        yield from visual_items(child)


def click_history_row(stage, index):
    items = list(visual_items(stage['win'].contentItem()))
    rows = [item for item in items if item.objectName() == 'historicoItem'
            and str(item.property('text')).startswith(f'{index}. ')]
    assert len(rows) == 1
    row = rows[0]
    listing = next(item for item in items if item.objectName() == 'historicoLista')
    offset = row.mapToItem(listing, QPoint(int(row.width() / 2), int(row.height() / 2)))
    if offset.y() < 0 or offset.y() > listing.height():
        listing.setProperty('contentY', max(0, min(
            float(listing.property('contentHeight')) - listing.height(),
            float(listing.property('contentY')) + offset.y() - listing.height() / 2)))
        QTest.qWait(40)
    offset = row.mapToItem(listing, QPoint(int(row.width() / 2), int(row.height() / 2)))
    assert 0 <= offset.y() <= listing.height()
    assert row.isVisible() and row.isEnabled() and row.width() > 5 and row.height() > 5
    point = row.mapToScene(QPoint(int(row.width() / 2), int(row.height() / 2))).toPoint()
    assert 0 < point.x() < stage['win'].width() and 0 < point.y() < stage['win'].height()
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(80)


def history_key(stage, redo=False):
    modifiers = Qt.ControlModifier | Qt.ShiftModifier if redo else Qt.ControlModifier
    QTest.keyClick(stage['win'], Qt.Key_Z, modifiers)
    QTest.qWait(100)


def test_folder_keyboard_history_restores_folder_identity_members_and_names(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    suite = stage['suite']
    digests = media_digests(stage, pid, assets)
    click(stage, 'mediaNewBin')
    text(stage, 'mediaBinName', 'Entrevistas')
    click(stage, 'mediaBinConfirm')
    library = stage['mediaController'].library
    bid = library.bins[0]['binId']
    choose(stage, 'mediaMoveBin_' + assets[0]['assetId'], 1)
    choose(stage, 'mediaBinFilter', 2)
    click(stage, 'mediaRenameBin')
    text(stage, 'mediaBinName', 'Revisadas')
    click(stage, 'mediaBinConfirm')
    click(stage, 'mediaDeleteBin')
    click(stage, 'mediaBinConfirm')
    assert library.bins == [] and stage['timelineController'].historyIndex == 4
    history_key(stage)
    assert library.bins[0]['binId'] == bid and library.bins[0]['name'] == 'Revisadas'
    assert suite.get_project(pid)['assets'][0]['binId'] == bid
    history_key(stage)
    assert library.bins[0]['name'] == 'Entrevistas'
    history_key(stage)
    assert suite.get_project(pid)['assets'][0]['binId'] == ''
    history_key(stage)
    assert library.bins == [] and stage['timelineController'].historyIndex == 0
    for _ in range(4):
        history_key(stage, redo=True)
    assert library.bins == [] and stage['timelineController'].historyIndex == 4
    assert suite.get_project(pid)['assets'][0]['binId'] == ''
    assert stage['timelineController'].playhead == .5
    assert media_digests(stage, pid, assets) == digests
    assert not stage['warnings'], stage['warnings']


def test_library_undo_redo_preserves_paused_source_and_program_cursor(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    path = stage['suite']._project_dir(pid) / assets[1]['relativePath']
    player = stage['playerController']
    assert player.reloadRelinkedFile(str(path), 1000, False)
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    click(stage, 'mediaFavorite_' + assets[1]['assetId'])
    for redo in (False, True):
        history_key(stage, redo)
        wait(lambda: player._pending is None)
        assert player.mode == 'file' and player.source == str(path) and not player.playing
        assert abs(player.position - 1000) < 100
        assert stage['timelineController'].playhead == .5
    assert not stage['warnings'], stage['warnings']


def test_favorites_filter_updates_after_keyboard_undo_redo(stage, files, tmp_path):
    _, assets = setup(stage, files, tmp_path)
    aid = assets[0]['assetId']
    click(stage, 'mediaFavorite_' + aid)
    click(stage, 'mediaFavoritesOnly')
    library = stage['mediaController'].library
    assert [a['assetId'] for a in library.visibleAssets] == [aid]
    history_key(stage)
    assert library.visibleAssets == [] and library.favoritesOnly
    history_key(stage, redo=True)
    assert [a['assetId'] for a in library.visibleAssets] == [aid]
    assert not stage['warnings'], stage['warnings']
