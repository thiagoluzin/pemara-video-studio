"""Real offscreen QML tests for P410 context menus, catalog rules, locks, undo/redo, and FFmpeg export."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / 'backend', ROOT / 'tests'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from desktop.controllers.export_controller import ExportController  # noqa: E402
from editor_core.common import ProjectCreate, SourceAVAssembly  # noqa: E402
from tests.test_commands_desktop import (  # noqa: E402
    _reveal_timeline_item,
    _visual_item,
    evaluate,
    key,
    stage as shared_stage,
)

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def wait(predicate, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        QTest.qWait(20)
    assert predicate(), 'A interface não chegou ao estado esperado'


def _make_linked_pair(stage, tmp_path: Path):
    suite = stage['suite']
    path = tmp_path / 'Dual Português.mkv'
    subprocess.run(
        [
            suite.ffmpeg, '-v', 'error', '-y',
            '-f', 'lavfi', '-i', 'color=c=red:s=320x240:r=10:d=2',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
            '-f', 'lavfi', '-i', 'sine=frequency=660:duration=2',
            '-map', '0:v', '-map', '1:a', '-map', '2:a',
            '-metadata:s:a:0', 'language=eng', '-metadata:s:a:1', 'language=por',
            '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(path),
        ],
        check=True, capture_output=True, timeout=30,
    )
    pid = suite.create_project(ProjectCreate(name='A/V QML', width=320, height=240, fps=10))['projectId']
    asset = suite.add_local_file(pid, path)
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    p = suite.assemble_source_av(
        pid,
        SourceAVAssembly(
            expectedRevision=suite.get_project(pid)['revision'],
            assetId=asset['assetId'], audioStream=1, audioTrackId='voice',
            sourceStart=0.3, sourceEnd=1.5,
        ),
    )
    stage['timelineController'].refresh()
    QTest.qWait(150)
    return suite, pid, p


def _prepare_stage(stage):
    stage['win'].resize(1400, 960)
    try:
        stage['playerController']._audio.setMuted(True)
    except Exception:
        pass
    QTest.qWait(50)


def _right_click_item(stage, item_or_name, rel_point: QPoint | None = None):
    if isinstance(item_or_name, str):
        item = _visual_item(stage, item_or_name)
        if item_or_name.startswith('assetCard_'):
            asset_list = stage['win'].findChild(QObject, 'mediaAssetList')
            if asset_list is not None:
                max_y = max(0.0, float(asset_list.property('contentHeight')) - float(asset_list.property('height')))
                target_y = max(0.0, min(max_y, float(item.property('y'))))
                asset_list.setProperty('contentY', target_y)
                QTest.qWait(20)
        elif item_or_name.startswith('clip_'):
            _reveal_timeline_item(stage, item)
        elif item_or_name.startswith('trackHeader_'):
            _reveal_timeline_item(stage, item)
        elif item_or_name.startswith('trackLane_'):
            track_id = item_or_name.split('trackLane_', 1)[1]
            _reveal_timeline_item(stage, _visual_item(stage, 'trackHeader_' + track_id))
        item = _visual_item(stage, item_or_name)
    else:
        item = item_or_name
    if rel_point is None:
        rel_point = QPoint(max(8, round(item.width() / 2)), max(4, round(item.height() / 2)))
    scene_pt = item.mapToScene(QPointF(rel_point)).toPoint()
    QTest.mouseClick(stage['win'], Qt.RightButton, Qt.NoModifier, scene_pt)
    QTest.qWait(30)


def _left_click_item(stage, item_or_name, rel_point: QPoint | None = None):
    item = _visual_item(stage, item_or_name) if isinstance(item_or_name, str) else item_or_name
    if rel_point is None:
        rel_point = QPoint(max(8, round(item.width() / 2)), max(4, round(item.height() / 2)))
    scene_pt = item.mapToScene(QPointF(rel_point)).toPoint()
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier, scene_pt)
    QTest.qWait(30)


def _open_menu_on_item(stage, menu_name: str, item_or_name, rel_point: QPoint | None = None) -> QObject:
    _right_click_item(stage, item_or_name, rel_point)
    menu = stage['win'].findChild(QObject, menu_name)
    assert menu is not None, f'Menu {menu_name} não encontrado'
    wait(lambda: bool(menu.property('opened')))
    return menu


def _close_menu_escape(stage, menu: QObject):
    key(stage, Qt.Key_Escape)
    wait(lambda: not bool(menu.property('opened')))
    QTest.qWait(20)


def _trigger_menu_item(menu: QObject, item_name: str) -> QObject:
    item = menu.findChild(QObject, item_name)
    assert item is not None, f'Item de menu {item_name} não encontrado'
    assert bool(item.property('enabled')), f'{item_name} desabilitado: {item.property("reason")}'
    assert QMetaObject.invokeMethod(item, 'triggered')
    if bool(menu.property('opened')):
        QMetaObject.invokeMethod(menu, 'close')
    wait(lambda: not bool(menu.property('opened')))
    QTest.qWait(40)
    return item


def _make_media_pair(ffmpeg: str, tmp_path: Path) -> tuple[Path, Path]:
    img = tmp_path / 'quadro.png'
    vid = tmp_path / 'clipe.mkv'
    subprocess.run(
        [
            ffmpeg, '-v', 'error', '-y', '-f', 'lavfi',
            '-i', 'color=c=blue:s=64x64:d=0.1', '-frames:v', '1', str(img),
        ],
        check=True, capture_output=True, timeout=30,
    )
    subprocess.run(
        [
            ffmpeg, '-v', 'error', '-y',
            '-f', 'lavfi', '-i', 'color=c=red:s=320x240:r=10:d=2',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
            '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(vid),
        ],
        check=True, capture_output=True, timeout=30,
    )
    return img, vid


def _track_row(ctl, track_id: str) -> dict:
    return next(t for t in ctl.tracks if t['trackId'] == track_id)


def test_asset_context_menu_actions_modal_guard_and_dependencies(stage, tmp_path):
    _prepare_stage(stage)
    suite = stage['suite']
    img, vid = _make_media_pair(suite.ffmpeg, tmp_path)
    pid = suite.create_project(ProjectCreate(name='P410 Asset Menu', width=320, height=240, fps=10))['projectId']
    image_asset = suite.add_local_file(pid, img)
    video_asset = suite.add_local_file(pid, vid)
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    QTest.qWait(60)

    ctl = stage['timelineController']
    evaluate(stage, 'contentItem.forceActiveFocus()')
    QTest.qWait(20)

    image_card_name = 'assetCard_' + image_asset['assetId']
    video_card_name = 'assetCard_' + video_asset['assetId']
    menu = _open_menu_on_item(stage, 'assetContextMenu', image_card_name, QPoint(24, 18))
    assert evaluate(stage, 'dialogoAberto') is True

    # While menu is modal, timeline hotkeys must not act and Escape restores focus.
    clips_before_space = len(suite.get_project(pid)['clips'])
    key(stage, Qt.Key_Space)
    key(stage, Qt.Key_Delete)
    assert len(suite.get_project(pid)['clips']) == clips_before_space
    assert bool(menu.property('opened'))

    _close_menu_escape(stage, menu)
    assert evaluate(stage, 'dialogoAberto') is False
    assert evaluate(stage, 'activeFocusItem !== null') is True

    # Image preview disabled with explicit reason; favorite shares undo/redo; open source sets monitor.
    menu = _open_menu_on_item(stage, 'assetContextMenu', image_card_name, QPoint(24, 18))
    preview_item = menu.findChild(QObject, 'assetContext_preview')
    assert preview_item is not None and not bool(preview_item.property('enabled'))
    assert str(preview_item.property('reason') or '').strip()

    _trigger_menu_item(menu, 'assetContext_favorite')
    assert next(a for a in suite.get_project(pid)['assets'] if a['assetId'] == image_asset['assetId'])['favorite'] is True
    assert ctl.undoLast()['ok']
    assert next(a for a in suite.get_project(pid)['assets'] if a['assetId'] == image_asset['assetId'])['favorite'] is False
    assert ctl.redoLast()['ok']
    assert next(a for a in suite.get_project(pid)['assets'] if a['assetId'] == image_asset['assetId'])['favorite'] is True

    menu = _open_menu_on_item(stage, 'assetContextMenu', image_card_name, QPoint(24, 18))
    _trigger_menu_item(menu, 'assetContext_openSource')
    wait(lambda: evaluate(stage, 'abaMonitor') == 1)
    assert evaluate(stage, 'abaMonitor') == 1

    # Add video to timeline via context menu, then inspect remove dialog dependency guard.
    menu = _open_menu_on_item(stage, 'assetContextMenu', video_card_name, QPoint(24, 18))
    _trigger_menu_item(menu, 'assetContext_addTimeline')
    assert any(c['assetId'] == video_asset['assetId'] for c in suite.get_project(pid)['clips'])

    menu = _open_menu_on_item(stage, 'assetContextMenu', video_card_name, QPoint(24, 18))
    _trigger_menu_item(menu, 'assetContext_remove')
    remove_dialog = stage['win'].findChild(QObject, 'mediaRemoveDialog')
    assert remove_dialog is not None
    wait(lambda: bool(remove_dialog.property('opened')))
    assert remove_dialog.property('title') == 'Mídia em uso'
    explanation = stage['win'].findChild(QObject, 'mediaRemoveExplanation')
    assert explanation is not None and str(explanation.property('text') or '').strip()
    cancel_btn = _visual_item(stage, 'mediaRemoveCancel')
    assert cancel_btn.property('text') == 'Fechar'
    _left_click_item(stage, cancel_btn)
    wait(lambda: not bool(remove_dialog.property('opened')))

    project = suite.get_project(pid)
    assert any(a['assetId'] == video_asset['assetId'] for a in project['assets'])
    assert any(c['assetId'] == video_asset['assetId'] for c in project['clips'])
    assert not stage['warnings'], stage['warnings']


def test_clip_context_menu_selection_catalog_lock_and_av_unlink(stage, tmp_path):
    _prepare_stage(stage)
    suite, pid, p = _make_linked_pair(stage, tmp_path)
    ctl = stage['timelineController']
    commands = stage['projectController'].commands
    assert ctl.addTextClip('Outro', 2.0, 1.0)
    QTest.qWait(80)

    video_clip = next(c for c in p['clips'] if c['trackId'] == 'video')
    text_clip = next(c for c in suite.get_project(pid)['clips'] if c.get('text') == 'Outro')
    video_id = video_clip['clipId']
    text_id = text_clip['clipId']
    video_name = 'clip_' + video_id
    original_pos = video_clip['timelineStart']

    # Right-click selects the A/V pair with clicked clip primary, without dragging or revealing composition.
    ctl.clearSelection()
    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    assert evaluate(stage, 'dialogoAberto') is True
    assert ctl.selectedClipId == video_id
    assert set(ctl.selectedClipIds) == {c['clipId'] for c in p['clips']}
    _close_menu_escape(stage, menu)
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == video_id)['timelineStart'] == original_pos

    # Toggle clip lock: mutating actions disabled across context + main menu with reason; copy stays enabled.
    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    _trigger_menu_item(menu, 'clipContext_toggleLock')
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == video_id)['locked'] is True

    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    for blocked in (
        'clipContext_timeline.delete',
        'clipContext_timeline.split_selected',
        'clipContext_unlinkAV',
    ):
        mi = menu.findChild(QObject, blocked)
        assert mi is not None and not bool(mi.property('enabled')), blocked
        assert str(mi.property('reason') or '').strip(), blocked
    main_delete = stage['win'].findChild(QObject, 'commandMenuItem_timeline.delete')
    assert main_delete is not None and not bool(main_delete.property('enabled'))
    assert str(main_delete.property('reason') or '').strip()
    copy_item = menu.findChild(QObject, 'clipContext_timeline.copy')
    assert copy_item is not None and bool(copy_item.property('enabled'))
    _close_menu_escape(stage, menu)

    # Unlock clip via context menu so A/V unlink and group/edit tests run cleanly.
    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    _trigger_menu_item(menu, 'clipContext_toggleLock')
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == video_id)['locked'] is False

    # A/V unlink via clip context menu + shared undo/redo.
    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    _trigger_menu_item(menu, 'clipContext_unlinkAV')
    unlinked_clips = suite.get_project(pid)['clips']
    assert not next(c for c in unlinked_clips if c['clipId'] == video_id).get('avLinkId')
    assert ctl.undoLast()['ok']
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == video_id).get('avLinkId')
    assert ctl.redoLast()['ok']
    assert not next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == video_id).get('avLinkId')

    # Multi-selection preserved on right-click; group & ungroup; dynamic shortcut label.
    ctl.selectClip(video_id)
    ctl.toggleClipSelection(text_id)
    assert set(ctl.selectedClipIds) == {video_id, text_id}
    assert commands.saveShortcut('timeline.copy', 'Ctrl+Alt+C')
    QTest.qWait(40)

    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    assert set(ctl.selectedClipIds) == {video_id, text_id}
    copy_item = menu.findChild(QObject, 'clipContext_timeline.copy')
    assert copy_item is not None and 'Ctrl+Alt+C' in str(copy_item.property('text') or '')
    _trigger_menu_item(menu, 'clipContext_timeline.group')
    grouped = {c['clipId']: c for c in suite.get_project(pid)['clips']}
    assert grouped[video_id].get('groupId')
    assert grouped[video_id]['groupId'] == grouped[text_id].get('groupId')

    menu = _open_menu_on_item(stage, 'clipContextMenu', video_name)
    _trigger_menu_item(menu, 'clipContext_timeline.ungroup')
    ungrouped = {c['clipId']: c for c in suite.get_project(pid)['clips']}
    assert not ungrouped[video_id].get('groupId')
    assert not ungrouped[text_id].get('groupId')

    # Split selected, copy, and delete with undo/redo on the text clip.
    text_track_id = text_clip['trackId']
    ctl.selectClip(text_id)
    ctl.setPlayhead(2.5)
    menu = _open_menu_on_item(stage, 'clipContextMenu', 'clip_' + text_id)
    _trigger_menu_item(menu, 'clipContext_timeline.split_selected')
    split_clips = [c for c in suite.get_project(pid)['clips'] if c.get('trackId') == text_track_id]
    assert len(split_clips) == 2

    first_half = min(split_clips, key=lambda c: c['timelineStart'])
    second_half = max(split_clips, key=lambda c: c['timelineStart'])
    menu = _open_menu_on_item(stage, 'clipContextMenu', 'clip_' + first_half['clipId'])
    _trigger_menu_item(menu, 'clipContext_timeline.copy')
    assert ctl.hasClipboard is True

    menu = _open_menu_on_item(stage, 'clipContextMenu', 'clip_' + second_half['clipId'])
    _trigger_menu_item(menu, 'clipContext_timeline.delete')
    assert len([c for c in suite.get_project(pid)['clips'] if c.get('trackId') == text_track_id]) == 1
    assert ctl.undoLast()['ok']
    assert len([c for c in suite.get_project(pid)['clips'] if c.get('trackId') == text_track_id]) == 2
    assert ctl.redoLast()['ok']
    assert len([c for c in suite.get_project(pid)['clips'] if c.get('trackId') == text_track_id]) == 1
    assert not stage['warnings'], stage['warnings']


def test_track_context_menu_lock_sync_mute_solo_select_and_gap(stage, tmp_path):
    _prepare_stage(stage)
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='P410 Track Menu', width=320, height=240, fps=10))['projectId']
    assert stage['projectController'].openProject(pid)
    ctl = stage['timelineController']
    assert ctl.addTextClip('Um', 0.0, 1.0)
    assert ctl.addTextClip('Dois', 2.0, 1.0)
    QTest.qWait(80)

    track_id = suite.get_project(pid)['clips'][0]['trackId']
    track_header = 'trackHeader_' + track_id
    menu = _open_menu_on_item(stage, 'trackContextMenu', track_header, QPoint(20, 12))
    _trigger_menu_item(menu, 'trackContext_toggleLock')
    assert _track_row(ctl, track_id)['locked'] is True
    badge = _visual_item(stage, 'trackLockedBadge_' + track_id)
    assert any(ch.property('text') == 'Travada' for ch in badge.childItems())

    # While track is locked, deleting a clip on it is blocked with an explicit reason.
    first_clip_id = suite.get_project(pid)['clips'][0]['clipId']
    ctl.selectClip(first_clip_id)
    assert str(evaluate(stage, 'commandReason("timeline.delete")') or '').strip()

    # Undo/redo preserves lock state, then unlock via context menu.
    assert ctl.undoLast()['ok']
    assert _track_row(ctl, track_id)['locked'] is False
    assert ctl.redoLast()['ok']
    assert _track_row(ctl, track_id)['locked'] is True
    menu = _open_menu_on_item(stage, 'trackContextMenu', track_header, QPoint(20, 12))
    _trigger_menu_item(menu, 'trackContext_toggleLock')
    assert _track_row(ctl, track_id)['locked'] is False

    # Sync lock toggle on populated track.
    before_sync = bool(_track_row(ctl, track_id)['syncLock'])
    menu = _open_menu_on_item(stage, 'trackContextMenu', track_header, QPoint(20, 12))
    _trigger_menu_item(menu, 'trackContext_toggleSyncLock')
    assert bool(_track_row(ctl, track_id)['syncLock']) != before_sync

    # Empty music track: selectClips disabled with reason; mute/solo toggles work.
    menu = _open_menu_on_item(stage, 'trackContextMenu', 'trackHeader_music', QPoint(20, 12))
    select_music = menu.findChild(QObject, 'trackContext_selectClips')
    assert select_music is not None and not bool(select_music.property('enabled'))
    assert str(select_music.property('reason') or '').strip()
    _trigger_menu_item(menu, 'trackContext_toggleMuted')
    assert _track_row(ctl, 'music')['muted'] is True

    menu = _open_menu_on_item(stage, 'trackContextMenu', 'trackHeader_music', QPoint(20, 12))
    _trigger_menu_item(menu, 'trackContext_toggleSolo')
    assert _track_row(ctl, 'music')['solo'] is True

    # Select all clips & close first gap on populated track, with undo/redo.
    ctl.clearSelection()
    menu = _open_menu_on_item(stage, 'trackContextMenu', track_header, QPoint(20, 12))
    _trigger_menu_item(menu, 'trackContext_selectClips')
    assert len(ctl.selectedClipIds) == 2

    ctl.setPlayhead(1.5)
    menu = _open_menu_on_item(stage, 'trackContextMenu', track_header, QPoint(20, 12))
    _trigger_menu_item(menu, 'trackContext_closeGap')
    assert sorted(c['timelineStart'] for c in suite.get_project(pid)['clips']) == [0.0, 1.0]
    assert ctl.undoLast()['ok']
    assert sorted(c['timelineStart'] for c in suite.get_project(pid)['clips']) == [0.0, 2.0]
    assert not stage['warnings'], stage['warnings']


def test_empty_area_context_menu_preserves_selection_and_handles_gap_paste(stage, tmp_path):
    _prepare_stage(stage)
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='P410 Empty Menu', width=320, height=240, fps=10))['projectId']
    assert stage['projectController'].openProject(pid)
    ctl = stage['timelineController']
    assert ctl.addTextClip('Alpha', 0.0, 2.0)
    assert ctl.addTextClip('Beta', 4.0, 2.0)
    QTest.qWait(80)

    clips = sorted(suite.get_project(pid)['clips'], key=lambda c: c['timelineStart'])
    clip_a, clip_b = clips[0], clips[1]
    track_id = clip_a['trackId']
    lane_name = 'trackLane_' + track_id
    ctl.selectClip(clip_a['clipId'])
    ctl.setPlayhead(0.5)
    QTest.qWait(40)

    tl = stage['win'].findChild(QObject, 'timeline')
    px_per_sec = float(tl.property('pxPerSecond'))
    lane = _visual_item(stage, lane_name)
    lane_h = round(lane.height() / 2)

    # Right-click gap at t=3.0s preserves existing selection & playhead; paste disabled before copy.
    gap_pt = QPoint(round(3.0 * px_per_sec), lane_h)
    menu = _open_menu_on_item(stage, 'emptyAreaContextMenu', lane_name, gap_pt)
    assert ctl.selectedClipIds == [clip_a['clipId']]
    assert ctl.playhead == pytest.approx(0.5)

    paste_here = menu.findChild(QObject, 'emptyContext_pasteHere')
    paste_std = menu.findChild(QObject, 'emptyContext_timeline.paste')
    assert paste_here is not None and not bool(paste_here.property('enabled'))
    assert str(paste_here.property('reason') or '').strip()
    assert paste_std is not None and not bool(paste_std.property('enabled'))

    history_before = ctl.historyIndex
    _trigger_menu_item(menu, 'emptyContext_closeGapHere')
    assert ctl.historyIndex == history_before + 1
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == clip_b['clipId'])['timelineStart'] == pytest.approx(2.0)
    assert ctl.undoLast()['ok']
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == clip_b['clipId'])['timelineStart'] == pytest.approx(4.0)
    assert ctl.redoLast()['ok']
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == clip_b['clipId'])['timelineStart'] == pytest.approx(2.0)
    assert ctl.undoLast()['ok']

    # Past timeline end (t=8.0s): closeGapHere is disabled with reason.
    past_pt = QPoint(round(8.0 * px_per_sec), lane_h)
    menu = _open_menu_on_item(stage, 'emptyAreaContextMenu', lane_name, past_pt)
    close_gap_here = menu.findChild(QObject, 'emptyContext_closeGapHere')
    assert close_gap_here is not None and not bool(close_gap_here.property('enabled'))
    assert str(close_gap_here.property('reason') or '').strip()
    _close_menu_escape(stage, menu)

    # Locked track: closeGapHere is disabled with explicit reason.
    assert ctl.toggleTrackLocked(track_id)
    menu = _open_menu_on_item(stage, 'emptyAreaContextMenu', lane_name, gap_pt)
    close_gap_locked = menu.findChild(QObject, 'emptyContext_closeGapHere')
    assert close_gap_locked is not None and not bool(close_gap_locked.property('enabled'))
    assert str(close_gap_locked.property('reason') or '').strip()
    _close_menu_escape(stage, menu)
    assert ctl.toggleTrackLocked(track_id)

    # Copy clip_a, then paste here at t=7.0s via emptyAreaContextMenu; verify undo/redo.
    ctl.selectClip(clip_a['clipId'])
    assert evaluate(stage, 'executeCommand("timeline.copy")') is True
    assert ctl.hasClipboard is True
    paste_pt = QPoint(round(7.0 * px_per_sec), lane_h)
    menu = _open_menu_on_item(stage, 'emptyAreaContextMenu', lane_name, paste_pt)
    paste_here = menu.findChild(QObject, 'emptyContext_pasteHere')
    assert paste_here is not None and bool(paste_here.property('enabled'))
    assert 'Colar aqui' in str(paste_here.property('text') or '')
    _trigger_menu_item(menu, 'emptyContext_pasteHere')
    pasted = [c for c in suite.get_project(pid)['clips'] if c['clipId'] not in {clip_a['clipId'], clip_b['clipId']}]
    assert len(pasted) == 1 and pasted[0]['timelineStart'] == pytest.approx(7.0)
    assert ctl.undoLast()['ok']
    assert len(suite.get_project(pid)['clips']) == 2
    assert ctl.redoLast()['ok']
    assert len(suite.get_project(pid)['clips']) == 3

    # Add text & marker via shared catalog inside emptyAreaContextMenu.
    ctl.setPlayhead(10.0)
    menu = _open_menu_on_item(stage, 'emptyAreaContextMenu', lane_name, QPoint(round(9.5 * px_per_sec), lane_h))
    _trigger_menu_item(menu, 'emptyContext_timeline.add_text')
    assert len(suite.get_project(pid)['clips']) == 4

    markers_before = len(suite.get_project(pid).get('markers') or [])
    menu = _open_menu_on_item(stage, 'emptyAreaContextMenu', lane_name, QPoint(round(12.0 * px_per_sec), lane_h))
    _trigger_menu_item(menu, 'emptyContext_timeline.marker')
    assert len(suite.get_project(pid).get('markers') or []) == markers_before + 1
    assert not stage['warnings'], stage['warnings']


def test_context_menus_real_media_export_ffprobe_decode_and_undo_redo(stage, tmp_path):
    _prepare_stage(stage)
    suite = stage['suite']
    _, vid = _make_media_pair(suite.ffmpeg, tmp_path)
    pid = suite.create_project(ProjectCreate(name='P410 Real Export', width=320, height=240, fps=10))['projectId']
    asset = suite.add_local_file(pid, vid)
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    QTest.qWait(60)

    ctl = stage['timelineController']

    # Add clip from MediaBin context menu, split at 1.0s and delete second half via clipContextMenu.
    menu = _open_menu_on_item(stage, 'assetContextMenu', 'assetCard_' + asset['assetId'], QPoint(24, 18))
    _trigger_menu_item(menu, 'assetContext_addTimeline')
    initial_clips = suite.get_project(pid)['clips']
    assert len(initial_clips) == 1
    first_clip_id = initial_clips[0]['clipId']

    ctl.setPlayhead(1.0)
    menu = _open_menu_on_item(stage, 'clipContextMenu', 'clip_' + first_clip_id)
    _trigger_menu_item(menu, 'clipContext_timeline.split_selected')
    split_clips = sorted(suite.get_project(pid)['clips'], key=lambda c: c['timelineStart'])
    assert len(split_clips) == 2

    menu = _open_menu_on_item(stage, 'clipContextMenu', 'clip_' + split_clips[1]['clipId'])
    _trigger_menu_item(menu, 'clipContext_timeline.delete')
    deleted_clips = suite.get_project(pid)['clips']
    assert len(deleted_clips) == 1
    assert deleted_clips[0]['timelineStart'] == pytest.approx(0.0)
    assert (deleted_clips[0]['sourceEnd'] - deleted_clips[0]['sourceStart']) == pytest.approx(1.0)

    # Export real H.264/AAC CPU MP4 and verify with ffprobe + full decode.
    exporter = ExportController(suite)
    exporter.setProjectId(pid)
    out_dir = tmp_path / 'export_out'
    assert exporter.startExport('source', 'mp4', 'cpu', 10, str(out_dir))
    wait(lambda: exporter.state != 'working', seconds=60)
    assert exporter.state == 'done', exporter.message
    output = exporter.outputPath

    probe = json.loads(
        subprocess.run(
            [
                suite.ffprobe, '-v', 'error', '-count_frames',
                '-show_streams', '-show_format', '-of', 'json', output,
            ],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout
    )
    video_stream = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    audio_stream = next(s for s in probe['streams'] if s['codec_type'] == 'audio')
    assert video_stream['codec_name'] == 'h264'
    assert audio_stream['codec_name'] == 'aac'
    assert int(video_stream['nb_read_frames']) == 10
    assert abs(float(probe['format']['duration']) - 1.0) < 0.15

    decode_res = subprocess.run(
        [suite.ffmpeg, '-v', 'error', '-xerror', '-i', output, '-f', 'null', '-'],
        capture_output=True, text=True, timeout=30,
    )
    assert decode_res.returncode == 0 and not decode_res.stderr.strip(), decode_res.stderr

    # Verify 2x undo and 2x redo restore exact timeline clips.
    assert ctl.undoLast()['ok']
    assert suite.get_project(pid)['clips'] == split_clips
    assert ctl.undoLast()['ok']
    assert suite.get_project(pid)['clips'] == initial_clips
    assert ctl.redoLast()['ok']
    assert suite.get_project(pid)['clips'] == split_clips
    assert ctl.redoLast()['ok']
    assert suite.get_project(pid)['clips'] == deleted_clips
    assert not stage['warnings'], stage['warnings']
