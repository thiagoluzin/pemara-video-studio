"""Real offscreen QML controls, selection, history and separate Source assembly."""
import subprocess
import json

import pytest
from PySide6.QtCore import QObject, Qt, QPoint
from PySide6.QtTest import QTest

from editor_core.common import ProjectCreate, SourceAVAssembly
from tests.test_commands_desktop import stage as shared_stage, evaluate, key, _visual_item, _reveal_timeline_item
from tests.test_media_library_qml import choose, click
from tests.test_media_remove_qml import wait

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def source(stage, tmp_path):
    suite = stage['suite']
    path = tmp_path / 'Dual Português.mkv'
    subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i',
        'color=c=red:s=320x240:r=10:d=2', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
        '-f', 'lavfi', '-i', 'sine=frequency=660:duration=2', '-map', '0:v', '-map', '1:a', '-map', '2:a',
        '-metadata:s:a:0', 'language=eng', '-metadata:s:a:1', 'language=por',
        '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(path)], check=True, capture_output=True, timeout=30)
    pid = suite.create_project(ProjectCreate(name='A/V QML', width=320, height=240, fps=10))['projectId']
    asset = suite.add_local_file(pid, path)
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    return suite, pid, asset


def linked(stage, tmp_path):
    suite, pid, asset = source(stage, tmp_path)
    p = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], audioStream=1, audioTrackId='voice', sourceStart=.3, sourceEnd=1.5))
    stage['timelineController'].refresh()
    QTest.qWait(150)
    return suite, pid, p


@pytest.mark.parametrize('damage', ['orphan', 'wrong_role'])
def test_damaged_relation_unlink_button_and_undo_redo_keys_preserve_media(stage, tmp_path, damage):
    suite, pid, before = linked(stage, tmp_path)
    raw = json.loads(suite._project_path(pid).read_bytes())
    if damage == 'orphan':
        raw['clips'][1]['avLinkId'] = 'e' * 32
    else:
        raw['clips'][1]['avLinkRole'] = 'video'
    suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    damaged = suite.get_project(pid)['clips']
    ctl = stage['timelineController']
    ctl.refresh()
    QTest.qWait(150)
    click(stage, 'clip_' + before['clips'][0]['clipId'])
    index = ctl.historyIndex
    click(stage, 'timelineAudioLink')
    repaired = suite.get_project(pid)['clips']
    assert len(repaired) == 2 and ctl.historyIndex == index + 1
    assert 'avLinkId' not in next(c for c in repaired if c['clipId'] == before['clips'][0]['clipId'])
    evaluate(stage, 'contentItem.forceActiveFocus()')
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert suite.get_project(pid)['clips'] == damaged and ctl.historyIndex == index
    key(stage, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert suite.get_project(pid)['clips'] == repaired and ctl.historyIndex == index + 1
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('member', [0, 1])
def test_pointer_selects_pair_with_clicked_primary_and_ctrl_removes_both(stage, tmp_path, member):
    _, _, p = linked(stage, tmp_path)
    ctl = stage['timelineController']
    cid = p['clips'][member]['clipId']
    _reveal_timeline_item(stage, _visual_item(stage, 'clip_' + cid))
    click(stage, 'clip_' + cid)
    assert set(ctl.selectedClipIds) == {c['clipId'] for c in p['clips']}
    assert ctl.selectedClipId == cid
    for c in p['clips']:
        item = _visual_item(stage, 'clip_' + c['clipId'])
        assert item.property('selected')
        label = _visual_item(stage, 'avRelationLabel_' + c['clipId'])
        assert label.property('text') == 'VÍDEO/ÁUDIO VINCULADOS'
    item = _visual_item(stage, 'clip_' + cid)
    _reveal_timeline_item(stage, item)  # Selection can settle the viewport geometry.
    center = item.mapToScene(QPoint(round(item.width()/2), round(item.height()/2))).toPoint()
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.ControlModifier, center)
    QTest.qWait(30)
    assert ctl.selectionCount == 0
    assert not stage['warnings'], stage['warnings']


def test_source_pair_copy_paste_shortcut_preserves_window_and_one_history_entry(stage, tmp_path):
    suite, pid, p = linked(stage, tmp_path)
    ctl = stage['timelineController']
    click(stage, 'clip_' + p['clips'][0]['clipId'])
    evaluate(stage, 'contentItem.forceActiveFocus()')
    key(stage, Qt.Key_C, Qt.ControlModifier)
    evaluate(stage, 'irParaTempo(.8)')
    history = ctl.historyIndex
    key(stage, Qt.Key_V, Qt.ControlModifier)
    after = suite.get_project(pid)['clips']
    assert len(after) == 4 and ctl.historyIndex == history + 1
    assert len({c['avLinkId'] for c in after}) == 2
    assert all(c['audioStream'] == 1 and c['sourceStart'] == .3 and c['sourceEnd'] == 1.5 for c in after)
    originals = {c['clipId'] for c in p['clips']}
    assert {c['timelineStart'] for c in after if c['clipId'] not in originals} == {.8}
    assert ctl.undoLast() and suite.get_project(pid)['clips'] == p['clips']
    assert ctl.redoLast() and suite.get_project(pid)['clips'] == after
    assert not stage['warnings'], stage['warnings']


def test_split_all_deduplicates_pair_and_creates_one_history_entry(stage, tmp_path):
    suite, pid, _ = linked(stage, tmp_path)
    ctl = stage['timelineController']
    ctl.setPlayhead(.6)
    history = ctl.historyIndex
    assert ctl.splitAllAtPlayhead()
    assert len(suite.get_project(pid)['clips']) == 4 and ctl.historyIndex == history + 1
    assert not stage['warnings'], stage['warnings']


def test_unlinked_selection_uses_loaded_model_without_reopening_project(stage, tmp_path, monkeypatch):
    suite, pid, p = linked(stage, tmp_path)
    suite.unlink_source_av(pid, p['clips'][0]['clipId'], p['revision'])
    ctl = stage['timelineController']
    ctl.refresh()
    def refuse_disk_read(*args, **kwargs):
        raise AssertionError('Seleção legada não deve reabrir o arquivo do projeto')
    monkeypatch.setattr(suite, 'get_project', refuse_disk_read)
    ctl.selectClip(p['clips'][0]['clipId'])
    assert ctl.selectionCount == 1 and ctl.selectedClipId == p['clips'][0]['clipId']


def test_delete_key_removes_pair_once_and_undo_redo_restore_both(stage, tmp_path):
    suite, pid, p = linked(stage, tmp_path)
    ctl = stage['timelineController']
    click(stage, 'clip_' + p['clips'][0]['clipId'])
    history = ctl.historyIndex
    evaluate(stage, 'contentItem.forceActiveFocus()')
    key(stage, Qt.Key_Delete)
    assert suite.get_project(pid)['clips'] == [] and ctl.historyIndex == history + 1
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert suite.get_project(pid)['clips'] == p['clips']
    key(stage, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert suite.get_project(pid)['clips'] == []
    assert not stage['warnings'], stage['warnings']


def test_unlink_button_keeps_audio_and_visual_and_is_undoable(stage, tmp_path):
    suite, pid, p = linked(stage, tmp_path)
    ctl = stage['timelineController']
    click(stage, 'clip_' + p['clips'][0]['clipId'])
    button = stage['win'].findChild(QObject, 'timelineAudioLink')
    assert button.property('text') == 'Desvincular A/V'
    click(stage, 'timelineAudioLink')
    after = suite.get_project(pid)['clips']
    assert len(after) == 2 and all(not c.get('avLinkId') for c in after)
    assert not after[0]['audioLinked'] and after[1]['mediaComponent'] == 'audio'
    assert ctl.undoLast() and suite.get_project(pid)['clips'] == p['clips']
    assert ctl.redoLast() and suite.get_project(pid)['clips'] == after
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('mode', [1, 2])
@pytest.mark.parametrize('overwrite', [False, True])
def test_source_controls_assemble_portuguese_pair_or_audio_only_and_history(stage, tmp_path, mode, overwrite):
    suite, pid, asset = source(stage, tmp_path)
    stage['win'].resize(1000, 720)
    evaluate(stage, 'abaMonitor = 1')
    choose(stage, 'sourceAssetChooser', 0)
    wait(lambda: evaluate(stage, 'sourceMonitor.canMark'))
    choose(stage, 'sourceAudioTrack', 1)
    choose(stage, 'sourceAssemblyMode', mode)
    if mode == 1:
        choices = evaluate(stage, 'sourceMonitor.audioDestinationTracks.map(t => t.trackId)').toVariant()
        choose(stage, 'sourceAudioDestination', choices.index('music'))
    else:
        choices = evaluate(stage, 'sourceMonitor.destinationTracks.map(t => t.trackId)').toVariant()
        choose(stage, 'sourceTargetTrack', choices.index('music'))
    mp = stage['win'].findChild(QObject, 'sourceMediaPlayer')
    for pos, button in ((.3, 'sourceMarkIn'), (1.5, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: mp.property('position') == round(pos * 1000))
        click(stage, button)
    click(stage, 'sourceOverwrite' if overwrite else 'sourceInsert')
    p = suite.get_project(pid)
    assert len(p['clips']) == (2 if mode == 1 else 1)
    audio = next(c for c in p['clips'] if c['track'] == 'music')
    assert (audio['assetId'], audio['audioStream'], audio['sourceStart'], audio['sourceEnd']) == (asset['assetId'], 1, .3, 1.5)
    assert audio['mediaComponent'] == 'audio'
    if mode == 1:
        video = next(c for c in p['clips'] if c['track'] == 'video')
        assert video['avLinkId'] == audio['avLinkId'] and not video['audioLinked']
    ctl = stage['timelineController']
    assert ctl.undoLast() and suite.get_project(pid)['clips'] == []
    assert ctl.redoLast() and suite.get_project(pid)['clips'] == p['clips']
    assert evaluate(stage, 'sourceMonitor.lastError') == ''
    assert not stage['warnings'], stage['warnings']
