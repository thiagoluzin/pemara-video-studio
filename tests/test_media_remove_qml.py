"""Pointer clicks on the real library dialog, with the real suite and media."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / 'backend', ROOT / 'tests'):
    sys.path.insert(0, str(directory))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QObject, QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from editor_core.common import (  # noqa: E402
    ClipCreate, ClipPatch, ProjectCreate, SequenceCreate, SequenceOpen,
)
from test_commands_desktop import stage as shared_stage, _visual_item, evaluate  # noqa: E402
from test_media_relink import files as shared_files  # noqa: E402

stage, files = shared_stage, shared_files
pytestmark = pytest.mark.ffmpeg


def wait(predicate, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        QTest.qWait(20)
    assert predicate(), 'A interface não chegou ao estado esperado'


def setup(stage, files, inactive=False):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Remoção QML', width=320, height=240, fps=10))['projectId']
    used = suite.add_local_file(pid, files['original'])
    unused = suite.add_local_file(pid, files['replacement'])
    p = suite.get_project(pid)
    main = p['activeSequenceId']
    child = None
    if inactive:
        p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p['revision'], name='Sequência dependente'))
        child = next(seq['sequenceId'] for seq in p['sequences'] if seq['sequenceId'] != main)
        p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video',
        assetId=used['assetId'], sourceStart=1, sourceEnd=3))
    clip_id = p['clips'][0]['clipId']
    if inactive:
        p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=main))
    assert stage['projectController'].openProject(pid)
    ctl = stage['mediaController']
    wait(lambda: not ctl._backfill_pending and all(asset['thumbUrl'] for asset in ctl.assets))
    stage['timelineController'].refresh()
    if not inactive:
        stage['timelineController'].selectClip(clip_id)
        stage['timelineController'].setPlayhead(.5)
    return pid, used, unused, clip_id, child


def click(stage, name):
    button = _visual_item(stage, name)
    ancestor = button.parentItem()
    while ancestor is not None:
        if ancestor.inherits('QQuickListView'):
            offset = button.mapToItem(ancestor, QPoint(int(button.width() / 2), int(button.height() / 2))).y()
            if offset < 0 or offset > ancestor.height():
                ancestor.setProperty('contentY', max(0, min(
                    float(ancestor.property('contentHeight')) - ancestor.height(),
                    float(ancestor.property('contentY')) + offset - ancestor.height() / 2)))
                QTest.qWait(40)
                button = _visual_item(stage, name)
            break
        ancestor = ancestor.parentItem()
    assert button.isVisible() and button.isEnabled()
    assert button.width() > 5 and button.height() > 5
    point = button.mapToScene(QPoint(int(button.width() / 2), int(button.height() / 2))).toPoint()
    assert 0 < point.x() < stage['win'].width() and 0 < point.y() < stage['win'].height()
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(60)


def open_dialog(stage, aid):
    # A virtual ListView need not instantiate an offscreen asset. Scroll to
    # its current sorted/filtered index before locating the actual button.
    rows = stage['mediaController'].library.visibleAssets
    index = next(i for i, asset in enumerate(rows) if asset['assetId'] == aid)
    listing = _visual_item(stage, 'mediaAssetList')
    stage['engine'].rootContext().setContextProperty('__removalList', listing)
    evaluate(stage, f'__removalList.positionViewAtIndex({index}, ListView.Contain); __removalList.forceLayout()')
    QTest.qWait(40)
    click(stage, 'mediaRemoveButton_' + aid)
    dialog = stage['win'].findChild(QObject, 'mediaRemoveDialog')
    assert dialog is not None and dialog.property('visible')
    return dialog


def test_unused_removal_cancel_preserves_media_document_selection_and_cursor(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    suite = stage['suite']
    document = suite._project_path(pid)
    media = suite._project_dir(pid) / unused['relativePath']
    before, digest = document.read_bytes(), hashlib.sha256(media.read_bytes()).hexdigest()
    dialog = open_dialog(stage, unused['assetId'])
    assert dialog.property('title') == 'Remover da biblioteca?'
    click(stage, 'mediaRemoveCancel')
    assert not dialog.property('visible')
    assert document.read_bytes() == before and hashlib.sha256(media.read_bytes()).hexdigest() == digest
    assert stage['timelineController'].selectedClipIds == [cid]
    assert stage['timelineController'].playhead == .5
    assert not stage['warnings'], stage['warnings']


def test_confirm_removes_library_entry_and_refreshes_timeline_without_losing_edit_state(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    suite = stage['suite']
    before_clips = suite.get_project(pid)['clips']
    dialog = open_dialog(stage, unused['assetId'])
    click(stage, 'mediaRemoveConfirm')
    assert not dialog.property('visible')
    assert [asset['assetId'] for asset in stage['mediaController'].assets] == [used['assetId']]
    assert suite.get_project(pid)['clips'] == before_clips
    assert unused['assetId'] not in stage['timelineController']._assets
    assert stage['timelineController'].revision == suite.get_project(pid)['revision']
    assert stage['timelineController'].selectedClipIds == [cid]
    assert stage['timelineController'].playhead == .5
    assert (suite._project_dir(pid) / unused['relativePath']).is_file()
    assert not stage['warnings'], stage['warnings']


def test_inactive_dependency_is_shown_and_button_opens_the_sequence(stage, files):
    pid, used, unused, cid, child = setup(stage, files, inactive=True)
    suite = stage['suite']
    before = suite._project_path(pid).read_bytes()
    dialog = open_dialog(stage, used['assetId'])
    assert dialog.property('title') == 'Mídia em uso'
    assert not _visual_item(stage, 'mediaRemoveConfirm').isVisible()
    assert suite._project_path(pid).read_bytes() == before
    click(stage, 'mediaUsageSequence_' + child)
    assert not dialog.property('visible')
    assert suite.get_project(pid)['activeSequenceId'] == child
    assert stage['timelineController']._project_id == pid
    assert len(suite.get_project(pid)['assets']) == 2
    assert suite.get_project(pid)['clips'][0]['clipId'] == cid
    assert not stage['warnings'], stage['warnings']


def test_stale_confirmation_cannot_remove_media_after_another_edit(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    suite = stage['suite']
    dialog = open_dialog(stage, unused['assetId'])
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], volume=.25))
    before = suite._project_path(pid).read_bytes()
    click(stage, 'mediaRemoveConfirm')
    assert dialog.property('visible')
    assert suite._project_path(pid).read_bytes() == before and len(suite.get_project(pid)['assets']) == 2
    assert 'O projeto mudou' in stage['win'].findChild(QObject, 'libraryPane').property('lastError')
    click(stage, 'mediaRemoveCancel')
    assert not stage['warnings'], stage['warnings']


def test_confirmation_after_switching_project_preserves_both_libraries(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    suite = stage['suite']
    other = suite.create_project(ProjectCreate(name='Outro projeto privado'))['projectId']
    other_asset = suite.add_local_file(other, files['replacement'])
    dialog = open_dialog(stage, unused['assetId'])
    assert stage['projectController'].openProject(other)
    ctl = stage['mediaController']
    wait(lambda: not ctl._backfill_pending and bool(ctl.assets[0]['thumbUrl']))
    before = {current: suite._project_path(current).read_bytes() for current in (pid, other)}
    click(stage, 'mediaRemoveConfirm')
    assert not dialog.property('visible')
    assert all(suite._project_path(current).read_bytes() == data for current, data in before.items())
    assert ctl.assets[0]['assetId'] == other_asset['assetId']
    assert not stage['warnings'], stage['warnings']


def test_removing_media_open_in_source_preserves_paused_position_and_timeline_cursor(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    path = stage['suite']._project_dir(pid) / unused['relativePath']
    player = stage['playerController']
    assert player.reloadRelinkedFile(str(path), 1000, False)
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    open_dialog(stage, unused['assetId'])
    click(stage, 'mediaRemoveConfirm')
    wait(lambda: player._pending is None and abs(player.position - 1000) < 100)
    assert player.mode == 'file' and player.source == str(path) and not player.playing
    assert stage['timelineController'].selectedClipIds == [cid]
    assert stage['timelineController'].playhead == .5
    assert path.is_file()
    assert not stage['warnings'], stage['warnings']


def test_removal_button_and_controller_refuse_during_real_relink(stage, files, monkeypatch):
    pid, used, unused, cid, _ = setup(stage, files)
    ctl = stage['mediaController']
    entered, release = threading.Event(), threading.Event()
    original_probe = stage['suite']._probe
    def probe(path):
        entered.set()
        assert release.wait(15)
        return original_probe(path)
    monkeypatch.setattr(stage['suite'], '_probe', probe)
    try:
        assert ctl.relink.start(unused['assetId'], str(files['replacement']))
        wait(entered.is_set)
        assert not _visual_item(stage, 'mediaRemoveButton_' + used['assetId']).isEnabled()
        assert not ctl.removeAsset(used['assetId'])
        assert len(stage['suite'].get_project(pid)['assets']) == 2
        release.set()
        wait(lambda: not ctl.relink.busy and ctl.relink.progress == 100)
        wait(lambda: not ctl._backfill_pending and all(asset['thumbUrl'] for asset in ctl.assets))
        assert _visual_item(stage, 'mediaRemoveButton_' + used['assetId']).isEnabled()
        assert not stage['warnings'], stage['warnings']
    finally:
        release.set()
        ctl.relink.shutdown()


def test_library_removal_undo_redo_updates_real_library_and_timeline(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    suite = stage['suite']
    tl = stage['timelineController']
    open_dialog(stage, unused['assetId'])
    click(stage, 'mediaRemoveConfirm')
    assert tl.canUndo() and len(stage['mediaController'].assets) == 1
    assert tl.undoLast().get('ok')
    wait(lambda: len(stage['mediaController'].assets) == 2)
    assert unused['assetId'] in tl._assets and suite.get_project(pid)['clips'][0]['clipId'] == cid
    assert tl.redoLast().get('ok')
    assert len(stage['mediaController'].assets) == 1 and unused['assetId'] not in tl._assets
    assert (suite._project_dir(pid) / unused['relativePath']).is_file()
    assert not stage['warnings'], stage['warnings']


def test_library_undo_preserves_sequence_created_and_opened_after_removal(stage, files):
    pid, used, unused, cid, _ = setup(stage, files)
    tl = stage['timelineController']
    projects = stage['projectController']
    open_dialog(stage, unused['assetId'])
    click(stage, 'mediaRemoveConfirm')
    assert projects.createSequence('Sequência posterior QML')
    child = next(seq['sequenceId'] for seq in stage['suite'].get_project(pid)['sequences']
                 if seq['name'] == 'Sequência posterior QML')
    assert projects.openSequence(child)
    before = stage['suite'].get_edit_state(pid)['sequenceState']
    assert tl.undoLast().get('ok')
    wait(lambda: len(stage['mediaController'].assets) == 2)
    after = stage['suite'].get_edit_state(pid)
    assert after['activeSequenceId'] == child and after['sequenceState'] == before
    assert tl.redoLast().get('ok')
    assert stage['suite'].get_edit_state(pid)['sequenceState'] == before
    assert not stage['warnings'], stage['warnings']
