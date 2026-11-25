"""Library organization through real QML controls and durable project data."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / 'backend', ROOT / 'tests'):
    sys.path.insert(0, str(directory))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QKeyEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from editor_core.common import AssetMetadataPatch, ClipCreate, ProjectCreate, ProjectPatch  # noqa: E402
from test_commands_desktop import stage as shared_stage, _visual_item, evaluate  # noqa: E402
from test_media_relink import files as shared_files  # noqa: E402
from test_media_remove_qml import click as shared_click, wait  # noqa: E402

stage, files = shared_stage, shared_files
pytestmark = pytest.mark.ffmpeg


def setup(stage, files, tmp_path):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Biblioteca organizada', width=320, height=240, fps=10))['projectId']
    result = []
    for source, name in ((files['original'], 'Zebra.mkv'), (files['replacement'], 'Árvore azul.mkv')):
        target = tmp_path / name
        shutil.copy2(source, target)
        result.append(suite.add_local_file(pid, target))
    target = tmp_path / 'Foto de produto.png'
    image = QImage(80, 60, QImage.Format_RGB32)
    image.fill(QColor('green'))
    assert image.save(str(target))
    result.append(suite.add_local_file(pid, target))
    asset = result[1]
    suite.set_asset_metadata(pid, asset['assetId'], AssetMetadataPatch(
        expectedRevision=suite.get_project(pid)['revision'], tags=['Entrevista'], description='Cena externa'))
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=result[0]['assetId'], sourceStart=0, sourceEnd=2))
    assert stage['projectController'].openProject(pid)
    ctl = stage['mediaController']
    wait(lambda: not ctl._backfill_pending and len(ctl.assets) == 3)
    stage['timelineController'].selectClip(suite.get_project(pid)['clips'][0]['clipId'])
    QTest.qWait(180)  # SplitView resolves the newly visible timeline before coordinates are read.
    evaluate(stage, 'irParaTempo(0.5)')
    QTest.qWait(80)
    assert stage['timelineController'].playhead == .5
    if os.environ.get('PVS_LIBRARY_DIAGNOSTIC'):
        output = ROOT.parents[2] / 'docs/reports'
        prefix = 'MIDIA-BIBLIOTECA-' + os.environ['PVS_LIBRARY_DIAGNOSTIC'] + '-' + tmp_path.name
        listing = stage['win'].findChild(QObject, 'mediaAssetList')
        panel = stage['win'].findChild(QObject, 'libraryPane')
        (output / (prefix + '.json')).write_text(json.dumps({
            'list_width': listing.width(), 'list_height': listing.height(),
            'panel_width': panel.width(), 'panel_height': panel.height(),
            'list_scene': str(listing.mapToScene(listing.position())),
        }), encoding='utf-8')
        stage['win'].grabWindow().save(str(output / (prefix + '.png')))
    return pid, result


def text(stage, object_name, value):
    item = stage['win'].findChild(QObject, object_name)
    assert item is not None, object_name
    item.forceActiveFocus()
    QTest.qWait(40)
    assert item.property('activeFocus'), object_name
    QTest.keyClick(stage['win'], Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(stage['win'], Qt.Key_Backspace)
    for char in value:
        keycode = int(Qt.Key(ord(char.upper())))
        modifiers = Qt.ShiftModifier if char.isupper() else Qt.NoModifier
        # QTest's QWindow overload synthesizes lowercase text even with Shift;
        # deliver a normal key event with its actual character to the focused field.
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):
            QCoreApplication.sendEvent(stage['win'], QKeyEvent(kind, keycode, modifiers, char))
    QTest.qWait(40)


def visible(stage):
    return [item['assetId'] for item in stage['mediaController'].library.visibleAssets]


def click(stage, name):
    shared_click(stage, name)
    QTest.qWait(160)  # Finish the real Popup transition before typing or finding its visual children.


def choose(stage, name, index):
    click(stage, name)
    QTest.keyClick(stage['win'], Qt.Key_Home)
    for _ in range(index):
        QTest.keyClick(stage['win'], Qt.Key_Down)
    QTest.keyClick(stage['win'], Qt.Key_Return)
    QTest.qWait(50)
    assert _visual_item(stage, name).property('currentIndex') == index


def media_digests(stage, pid, assets):
    folder = stage['suite']._project_dir(pid)
    return [hashlib.sha256((folder / asset['relativePath']).read_bytes()).hexdigest() for asset in assets]


def test_library_controls_are_available_in_real_window(stage, files, tmp_path):
    setup(stage, files, tmp_path)
    for name in ('mediaSearch', 'mediaSort', 'mediaBinFilter', 'mediaFavoritesOnly', 'mediaNewBin'):
        item = stage['win'].findChild(QObject, name)
        assert item is not None and item.property('visible'), name
    assert not stage['warnings'], stage['warnings']


def test_search_and_sort_filter_real_cards_without_writing_project(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    path = stage['suite']._project_path(pid)
    before = path.read_bytes()
    before_media = media_digests(stage, pid, assets)
    text(stage, 'mediaSearch', 'arvore')
    assert visible(stage) == [assets[1]['assetId']]
    assert stage['win'].findChild(QObject, 'mediaAssetList').property('count') == 1
    text(stage, 'mediaSearch', 'entrevista')
    assert visible(stage) == [assets[1]['assetId']]
    text(stage, 'mediaSearch', 'externa')
    assert visible(stage) == [assets[1]['assetId']]
    text(stage, 'mediaSearch', 'sem resultado algum')
    assert visible(stage) == []
    assert stage['win'].findChild(QObject, 'mediaNoResults').property('visible')
    text(stage, 'mediaSearch', '')
    choose(stage, 'mediaSort', 1)
    assert visible(stage) == [assets[i]['assetId'] for i in (1, 2, 0)]
    choose(stage, 'mediaSort', 0)
    assert visible(stage) == [asset['assetId'] for asset in assets]
    assert path.read_bytes() == before and media_digests(stage, pid, assets) == before_media
    assert stage['timelineController'].playhead == .5
    assert not stage['warnings'], stage['warnings']


def test_favorite_persists_and_filter_never_changes_timeline_selection_or_cursor(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    timeline = stage['timelineController']
    selected = timeline.selectedClipIds
    clip_state = stage['suite'].get_project(pid)['clips']
    click(stage, 'mediaFavorite_' + assets[0]['assetId'])
    fresh = stage['suite'].get_project(pid)
    button = _visual_item(stage, 'mediaFavorite_' + assets[0]['assetId'])
    assert fresh['assets'][0].get('favorite') is True, (
        button.property('text'), button.x(), button.y(), button.width(), button.height(),
        button.mapToScene(button.position()), stage['warnings'], stage['win'].property('lastError'))
    assert timeline.revision == fresh['revision']
    click(stage, 'mediaFavoritesOnly')
    assert visible(stage) == [assets[0]['assetId']]
    assert timeline.playhead == .5 and timeline.selectedClipIds == selected
    assert stage['suite'].get_project(pid)['clips'] == clip_state
    # A subsequent timeline command must not fail from an old revision.
    assert timeline.splitSelectedAtPlayhead()
    other = stage['suite'].create_project(ProjectCreate(name='Outro projeto'))['projectId']
    assert stage['projectController'].openProject(other)
    library = stage['mediaController'].library
    assert not library.favoritesOnly and library.query == '' and library.currentBin == '*'
    assert stage['projectController'].openProject(pid)
    wait(lambda: len(stage['mediaController'].assets) == 3)
    assert stage['mediaController'].assets[0]['favorite'] is True
    click(stage, 'mediaFavoritesOnly')
    click(stage, 'mediaFavorite_' + assets[0]['assetId'])
    assert visible(stage) == []
    assert stage['suite'].get_project(pid)['assets'][0]['favorite'] is False
    assert not stage['warnings'], stage['warnings']


def test_virtual_folder_create_move_rename_reopen_delete_keeps_real_media_and_clips(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    before_media = media_digests(stage, pid, assets)
    clips = stage['suite'].get_project(pid)['clips']
    click(stage, 'mediaNewBin')
    text(stage, 'mediaBinName', 'Entrevistas')
    click(stage, 'mediaBinConfirm')
    library = stage['mediaController'].library
    assert len(library.bins) == 1
    bid = library.bins[0]['binId']
    choose(stage, 'mediaMoveBin_' + assets[0]['assetId'], 1)
    assert stage['suite'].get_project(pid)['assets'][0]['binId'] == bid
    choose(stage, 'mediaBinFilter', 2)
    assert visible(stage) == [assets[0]['assetId']]
    click(stage, 'mediaRenameBin')
    text(stage, 'mediaBinName', 'Material revisado')
    click(stage, 'mediaBinConfirm')
    assert library.bins[0]['name'] == 'Material revisado'
    original = stage['suite']._project_path(pid).read_bytes()
    click(stage, 'mediaDeleteBin')
    click(stage, 'mediaBinCancel')
    assert stage['suite']._project_path(pid).read_bytes() == original
    # Reopening through the project controller reloads durable folder metadata.
    other = stage['suite'].create_project(ProjectCreate(name='Reabertura'))['projectId']
    assert stage['projectController'].openProject(other)
    assert stage['projectController'].openProject(pid)
    assert library.bins[0]['binId'] == bid and library.bins[0]['name'] == 'Material revisado'
    choose(stage, 'mediaBinFilter', 2)
    click(stage, 'mediaDeleteBin')
    click(stage, 'mediaBinConfirm')
    assert library.bins == [] and library.currentBin == '*'
    assert len(visible(stage)) == 3
    assert stage['suite'].get_project(pid)['assets'][0]['binId'] == ''
    assert stage['suite'].get_project(pid)['clips'] == clips
    assert media_digests(stage, pid, assets) == before_media
    assert not stage['warnings'], stage['warnings']


def test_stale_folder_confirmation_explains_conflict_and_never_writes(stage, files, tmp_path):
    pid, _ = setup(stage, files, tmp_path)
    click(stage, 'mediaNewBin')
    text(stage, 'mediaBinName', 'Nao publicar')
    suite = stage['suite']
    suite.patch_project(pid, ProjectPatch(expectedRevision=suite.get_project(pid)['revision'], name='Edicao posterior'))
    before = suite._project_path(pid).read_bytes()
    click(stage, 'mediaBinConfirm')
    assert suite._project_path(pid).read_bytes() == before
    assert suite.list_bins(pid)['bins'] == []
    assert stage['win'].findChild(QObject, 'mediaBinDialog').property('visible')
    assert 'REVISION_CONFLICT' in stage['win'].findChild(QObject, 'mediaBinError').property('text')
    click(stage, 'mediaBinCancel')
    assert not stage['warnings'], stage['warnings']


def test_library_metadata_edit_preserves_paused_source_and_program_cursor(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    path = stage['suite']._project_dir(pid) / assets[1]['relativePath']
    player = stage['playerController']
    assert player.reloadRelinkedFile(str(path), 1000, False)
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    selected = stage['timelineController'].selectedClipIds
    click(stage, 'mediaFavorite_' + assets[1]['assetId'])
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    assert player.mode == 'file' and player.source == str(path) and not player.playing
    assert stage['timelineController'].playhead == .5
    assert stage['timelineController'].selectedClipIds == selected
    assert not stage['warnings'], stage['warnings']


def test_sorted_filtered_card_adds_its_own_asset_not_an_original_index(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    text(stage, 'mediaSearch', 'arvore')
    choose(stage, 'mediaSort', 1)
    click(stage, 'mediaAddToTimeline_' + assets[1]['assetId'])
    clips = stage['suite'].get_project(pid)['clips']
    assert any(clip.get('assetId') == assets[1]['assetId'] for clip in clips)
    assert len([clip for clip in clips if clip.get('assetId') == assets[0]['assetId']]) == 1
    assert not stage['warnings'], stage['warnings']


def test_changed_project_cannot_receive_an_old_folder_dialog(stage, files, tmp_path):
    pid, _ = setup(stage, files, tmp_path)
    click(stage, 'mediaNewBin')
    text(stage, 'mediaBinName', 'Pasta antiga')
    suite = stage['suite']
    other = suite.create_project(ProjectCreate(name='Projeto novo'))['projectId']
    assert stage['projectController'].openProject(other)
    before = {ident: suite._project_path(ident).read_bytes() for ident in (pid, other)}
    click(stage, 'mediaBinConfirm')
    assert all(suite._project_path(ident).read_bytes() == content for ident, content in before.items())
    assert 'projeto mudou' in stage['win'].findChild(QObject, 'mediaBinError').property('text').lower()
    click(stage, 'mediaBinCancel')
    assert not stage['warnings'], stage['warnings']


def test_undo_folder_delete_media_remove_and_move_restores_consistent_membership(stage, files, tmp_path):
    pid, assets = setup(stage, files, tmp_path)
    before_media = media_digests(stage, pid, assets)
    click(stage, 'mediaNewBin')
    text(stage, 'mediaBinName', 'Material retirado')
    click(stage, 'mediaBinConfirm')
    bid = stage['mediaController'].library.bins[0]['binId']
    choose(stage, 'mediaMoveBin_' + assets[1]['assetId'], 1)
    choose(stage, 'mediaBinFilter', 2)
    click(stage, 'mediaRemoveButton_' + assets[1]['assetId'])
    click(stage, 'mediaRemoveConfirm')
    assert visible(stage) == []
    click(stage, 'mediaDeleteBin')
    click(stage, 'mediaBinConfirm')
    assert stage['mediaController'].library.bins == []
    evaluate(stage, 'executeCommand("edit.undo")')
    assert stage['mediaController'].library.bins[0]['binId'] == bid
    assert len(stage['mediaController'].assets) == 2
    assert stage['suite'].get_project(pid)['retiredAssets'][0]['binId'] == bid
    evaluate(stage, 'executeCommand("edit.undo")')
    wait(lambda: len(stage['mediaController'].assets) == 3)
    restored = next(asset for asset in stage['suite'].get_project(pid)['assets']
                    if asset['assetId'] == assets[1]['assetId'])
    assert restored.get('binId', '') == bid
    evaluate(stage, 'executeCommand("edit.undo")')
    restored = next(asset for asset in stage['suite'].get_project(pid)['assets']
                    if asset['assetId'] == assets[1]['assetId'])
    assert restored.get('binId', '') == ''
    evaluate(stage, 'executeCommand("edit.undo")')
    assert stage['mediaController'].library.bins == []
    choose(stage, 'mediaBinFilter', 1)
    assert len(visible(stage)) == 3
    assert media_digests(stage, pid, assets) == before_media
    assert not stage['warnings'], stage['warnings']


def test_minimum_window_keeps_library_list_and_organization_controls_accessible(stage, files, tmp_path):
    setup(stage, files, tmp_path)
    stage['win'].resize(1000, 720)
    QTest.qWait(180)
    panel = _visual_item(stage, 'libraryPane')
    listing = _visual_item(stage, 'mediaAssetList')
    assert listing.height() >= 80 and listing.width() > 100
    for name in ('mediaSearch', 'mediaSort', 'mediaBinFilter', 'mediaNewBin', 'mediaDeleteBin'):
        item = _visual_item(stage, name)
        point = item.mapToItem(panel, QPoint(0, 0))
        assert 0 <= point.x() and point.x() + item.width() <= panel.width()
        assert 0 <= point.y() and point.y() + item.height() <= panel.height()
    click(stage, 'mediaFavorite_' + stage['mediaController'].assets[0]['assetId'])
    assert stage['mediaController'].assets[0]['favorite']
    assert not stage['warnings'], stage['warnings']


def test_proxy_dialog_persists_settings_and_the_next_timeline_edit_has_current_revision(stage, files, tmp_path):
    pid, _ = setup(stage, files, tmp_path)
    click(stage, 'mediaProxySettings')
    dialog = stage['win'].findChild(QObject, 'mediaProxySettingsDialog')
    assert dialog.property('visible') and stage['win'].property('dialogoAberto')
    choose(stage, 'mediaProxyPreset', 0)
    choose(stage, 'mediaAutoProxy', 1)
    click(stage, 'mediaProxyToggle')
    settings = stage['suite'].get_proxy_settings(pid)
    assert settings['proxyPreset'] == '540p' and settings['autoProxy'] == '720p+'
    assert settings['proxyEnabled'] is False
    QTest.keyClick(stage['win'], Qt.Key_Escape)
    QTest.qWait(180)
    assert not dialog.property('visible')
    assert stage['timelineController'].playhead == .5
    assert stage['timelineController'].splitSelectedAtPlayhead(), stage['win'].property('lastError')
    assert not stage['warnings'], stage['warnings']
