"""Biblioteca QML real: botão, seletor, cancelamento e atualização dos painéis."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT/'backend', ROOT/'tests'):
    sys.path.insert(0, str(path))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QMetaObject, QObject, QPoint, Qt, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QFileDialog  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from editor_core.common import ClipCreate, ProjectCreate  # noqa: E402
from test_commands_desktop import stage as shared_stage, _visual_item  # noqa: E402
from test_media_relink import files as shared_files  # noqa: E402

stage, files = shared_stage, shared_files
pytestmark = pytest.mark.ffmpeg


def wait(predicate, seconds=15):
    deadline = time.monotonic()+seconds
    while time.monotonic()<deadline:
        if predicate():
            return
        QTest.qWait(20)
    assert predicate(), 'A condição da interface não chegou no prazo'


def setup(stage, files):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Religação QML',width=320,height=240,fps=10))['projectId']
    asset = suite.add_local_file(pid, files['original'])
    aid = asset['assetId']
    project = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=aid, sourceStart=1, sourceEnd=3, speed=1.25,volume=.4))
    assert stage['projectController'].openProject(pid)
    media = stage['mediaController']
    wait(lambda: not media._backfill_pending and bool(media.assets[0]['thumbUrl']))
    stage['timelineController'].refresh()
    stage['timelineController'].selectClip(project['clips'][0]['clipId'])
    stage['timelineController'].setPlayhead(.5)
    return pid, aid, suite._project_path(pid), suite._project_dir(pid)/asset['relativePath']


def click_relink(stage, aid):
    dialog = stage['win'].findChild(QObject,'mediaRelinkFileDialog')
    assert dialog is not None
    assert dialog.setProperty('options',QFileDialog.Option.DontUseNativeDialog.value)
    button = _visual_item(stage, 'mediaRelinkButton_'+aid)
    assert button is not None and button.isVisible() and button.isEnabled()
    assert button.height()>15 and button.width()>80
    button.forceActiveFocus()
    QTest.qWait(100)  # Polish the focused control and its containing scroll viewport.
    viewport=stage['win'].findChild(QObject,'mediaAssetList')
    start=button.mapToItem(viewport,QPoint(0,0))
    assert start.x()>=-1 and start.y()>=-1
    assert start.x()+button.width()<=viewport.width()+1 and start.y()+button.height()<=viewport.height()+1
    center = button.mapToScene(QPoint(int(button.width()/2),int(button.height()/2))).toPoint()
    assert 0 < center.y() < stage['win'].height()
    QTest.mouseClick(stage['win'],Qt.LeftButton,Qt.NoModifier,center)
    QTest.qWait(100)
    assert dialog is not None and dialog.property('visible')
    return dialog


def test_library_card_wraps_actions_and_reveals_focused_controls(stage,files):
    pid,aid,*_=setup(stage,files)
    viewport=stage['win'].findChild(QObject,'mediaAssetList')
    for prefix in ['mediaAddToTimeline_','mediaAssetPreviews_','mediaRelinkButton_','mediaFavorite_','mediaMoveBin_']:
        control=_visual_item(stage,prefix+aid);control.forceActiveFocus();QTest.qWait(80)
        point=control.mapToItem(viewport,QPoint(0,0))
        assert point.x()>=-1 and point.y()>=-1
        assert point.x()+control.width()<=viewport.width()+1
        assert point.y()+control.height()<=viewport.height()+1
    favorite=_visual_item(stage,'mediaFavorite_'+aid);favorite.forceActiveFocus();QTest.qWait(80)
    point=favorite.mapToScene(QPoint(int(favorite.width()/2),int(favorite.height()/2))).toPoint()
    QTest.mouseClick(stage['win'],Qt.LeftButton,Qt.NoModifier,point)
    wait(lambda:stage['suite']._asset(stage['suite'].get_project(pid),aid).get('favorite'))
    assert not stage['warnings'],stage['warnings']


def accept(dialog, path):
    assert dialog.setProperty('selectedFile',QUrl.fromLocalFile(str(path)))
    assert dialog.property('selectedFile')==QUrl.fromLocalFile(str(path))
    # O helper de picker offscreen não possui a seleção nativa. Exercite
    # o callback QML com uma seleção Qt real; o picker Windows é outro gate.
    assert QMetaObject.invokeMethod(dialog,'accepted',Qt.DirectConnection)
    dialog.setProperty('visible',False)
    QTest.qWait(40)


def test_library_button_and_picker_cancel_preserve_document_media_and_selection(stage, files):
    pid, aid, document, media_file = setup(stage,files)
    before_document = document.read_bytes()
    before_media = hashlib.sha256(media_file.read_bytes()).hexdigest()
    before_selection = stage['timelineController'].selectedClipIds
    dialog = click_relink(stage,aid)
    assert QMetaObject.invokeMethod(dialog,'reject',Qt.DirectConnection)
    QTest.qWait(50)
    assert not stage['mediaController'].relink.busy
    assert document.read_bytes()==before_document
    assert hashlib.sha256(media_file.read_bytes()).hexdigest()==before_media
    assert stage['timelineController'].selectedClipIds==before_selection
    assert stage['timelineController'].playhead==.5
    assert not stage['warnings'],stage['warnings']


def test_picker_accept_relinks_refreshes_timeline_metadata_and_preserves_editing(stage, files):
    pid, aid, document, media_file = setup(stage,files)
    suite = stage['suite']
    before = suite.get_project(pid)['clips']
    before_selection = stage['timelineController'].selectedClipIds
    dialog = click_relink(stage,aid)
    accept(dialog,files['replacement'])
    ctl = stage['mediaController']
    assert ctl.relink.busy or ctl.relink.message, (dialog.property('selectedFile'), dialog.property('visible'), stage['warnings'])
    wait(lambda: ctl.relink.progress==100 and not ctl.relink.busy)
    wait(lambda: not ctl._backfill_pending and bool(ctl.assets[0]['thumbUrl']))
    assert ctl.assets[0]['fps']==20 and not ctl.assets[0]['offline']
    assert suite.get_project(pid)['clips']==before
    assert stage['timelineController'].selectedClipIds==before_selection
    assert stage['timelineController'].playhead==.5
    wait(lambda: stage['timelineController'].revision==suite.get_project(pid)['revision'])
    assert media_file.is_file()
    assert not stage['warnings'],stage['warnings']
    ctl.relink.shutdown()


def test_picker_corrupt_file_shows_error_without_losing_library_or_timeline(stage, files):
    pid, aid, document, media_file = setup(stage,files)
    before_document = document.read_bytes()
    before_media = hashlib.sha256(media_file.read_bytes()).hexdigest()
    before_selection = stage['timelineController'].selectedClipIds
    dialog = click_relink(stage,aid)
    accept(dialog,files['corrupt'])
    ctl = stage['mediaController']
    assert ctl.relink.busy or ctl.relink.message, (dialog.property('selectedFile'), dialog.property('visible'), stage['warnings'])
    wait(lambda: 'INVALID_MEDIA' in ctl.relink.message)
    assert not ctl.relink.busy and len(ctl.assets)==1
    assert document.read_bytes()==before_document
    assert hashlib.sha256(media_file.read_bytes()).hexdigest()==before_media
    assert stage['timelineController'].selectedClipIds==before_selection
    assert stage['timelineController'].playhead==.5
    assert not stage['warnings'],stage['warnings']
    ctl.relink.shutdown()


def test_source_monitor_reload_keeps_paused_position_with_real_decoder(stage,files):
    player = PlayerController()
    try:
        assert player.reloadRelinkedFile(str(files['original']),1000,False)
        wait(lambda: player._pending is None and abs(player.position-1000)<100)
        assert not player.playing
        assert player.reloadRelinkedFile(str(files['replacement']),1000,False)
        wait(lambda: player._pending is None and abs(player.position-1000)<100)
        assert player.source==str(files['replacement']) and not player.playing
        assert player._player.source()==QUrl.fromLocalFile(str(files['replacement']))
    finally:
        player._player.stop()
        if player.preview is not None:
            player.preview.shutdown()


def test_library_marks_offline_asset_and_reconnects_with_same_identity(stage,files):
    pid,aid,document,media_file=setup(stage,files)
    media_file.unlink()
    ctl=stage['mediaController']
    ctl.refresh()
    assert ctl.assets[0]['offline']
    button=_visual_item(stage,'mediaRelinkButton_'+aid)
    assert 'ausente' in button.property('text').lower()
    accept(click_relink(stage,aid),files['replacement'])
    wait(lambda: ctl.relink.progress==100 and not ctl.relink.busy)
    assert ctl.assets[0]['assetId']==aid and not ctl.assets[0]['offline']
    ctl.relink.shutdown()
    wait(lambda: not ctl._backfill_pending)


def test_cancel_button_interrupts_real_worker_without_altering_project(stage,files,monkeypatch):
    pid,aid,document,media_file=setup(stage,files)
    suite,ctl=stage['suite'],stage['mediaController']
    before=document.read_bytes(),media_file.read_bytes()
    entered,release=threading.Event(),threading.Event()
    probe=suite._probe
    def blocked(path):
        entered.set()
        assert release.wait(8)
        return probe(path)
    monkeypatch.setattr(suite,'_probe',blocked)
    try:
        accept(click_relink(stage,aid),files['replacement'])
        wait(entered.is_set)
        button=_visual_item(stage,'mediaRelinkCancel')
        assert button.isVisible() and button.isEnabled()
        center=button.mapToScene(QPoint(int(button.width()/2),int(button.height()/2))).toPoint()
        QTest.mouseClick(stage['win'],Qt.LeftButton,Qt.NoModifier,center)
        QTest.qWait(40)
        assert ctl.relink._cancel_event.is_set()
        release.set()
        wait(lambda: not ctl.relink.busy)
        assert 'cancelada' in ctl.relink.message.lower()
        assert (document.read_bytes(),media_file.read_bytes())==before
        assert stage['timelineController'].playhead==.5
    finally:
        release.set()
        ctl.relink.shutdown()


def test_relink_updates_open_source_monitor_and_keeps_position_after_backfill(stage,files):
    pid,aid,document,media_file=setup(stage,files)
    player,ctl=stage['playerController'],stage['mediaController']
    assert player.reloadRelinkedFile(str(media_file),1000,False)
    wait(lambda: player._pending is None and abs(player.position-1000)<100)
    accept(click_relink(stage,aid),files['replacement'])
    wait(lambda: not ctl.relink.busy and ctl.relink.progress==100)
    asset=stage['suite']._asset(stage['suite'].get_project(pid),aid)
    expected=str(stage['suite']._project_dir(pid)/asset['relativePath'])
    wait(lambda: not ctl._backfill_pending and bool(ctl.assets[0]['thumbUrl']))
    wait(lambda: player._pending is None and player.mode=='file' and player.source==expected)
    assert abs(player.position-1000)<100 and not player.playing
    assert stage['timelineController'].playhead==.5
    assert not stage['warnings'],stage['warnings']
    ctl.relink.shutdown()
