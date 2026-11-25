"""Worker Qt de religação com núcleo, mídia e cache reais."""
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

from PySide6.QtCore import QThread, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from editor_core.common import ProjectCreate  # noqa: E402
from test_media_relink import case as shared_case, files as shared_files  # noqa: E402

case, files = shared_case, shared_files

pytestmark = pytest.mark.ffmpeg


@pytest.fixture(autouse=True)
def application():
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app


def wait(predicate, seconds=12):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        QTest.qWait(20)
    assert predicate(), 'A condição não foi atingida no prazo'


@pytest.fixture
def controller(case):
    suite, pid, *_ = case
    ctl = MediaController(suite)
    ctl.setProjectId(pid)
    wait(lambda: not ctl._backfill_pending)
    yield ctl
    relink = getattr(ctl, 'relink', None)
    if relink is not None:
        relink.shutdown()
    wait(lambda: not ctl._backfill_pending)


def test_success_publishes_on_gui_thread_refreshes_asset_and_regenerates_cache(case, controller):
    suite, pid, aid, document, media, sources = case
    old = hashlib.sha256(media.read_bytes()).hexdigest()
    finished, threads = [], []
    controller.relink.finished.connect(lambda *args: (finished.append(args), threads.append(QThread.currentThread())))
    assert controller.relink.start(aid, QUrl.fromLocalFile(str(sources['replacement'])).toString())
    assert controller.relink.busy
    wait(lambda: not controller.relink.busy)
    assert len(finished) == 1 and finished[0][0:2] == (pid, aid)
    assert threads == [controller.thread()]
    assert controller.relink.progress == 100
    wait(lambda: not controller._backfill_pending)
    wait(lambda: bool(controller.assets[0]['thumbUrl']))
    asset = next(a for a in controller.assets if a['assetId'] == aid)
    assert asset['fps'] == 20 and asset['offline'] is False and asset['thumbUrl']
    assert hashlib.sha256(media.read_bytes()).hexdigest() == old
    assert suite._asset(suite.get_project(pid), aid)['thumbPath'].startswith('cache/thumbnails/relink-')


def test_corrupt_file_reports_error_and_keeps_application_and_media_alive(case, controller):
    suite, pid, aid, document, media, sources = case
    before = document.read_bytes(), media.read_bytes()
    errors, finished = [], []
    controller.errorOccurred.connect(errors.append)
    controller.relink.finished.connect(lambda *args: finished.append(args))
    assert controller.relink.start(aid, str(sources['corrupt']))
    wait(lambda: not controller.relink.busy)
    assert errors and 'INVALID_MEDIA' in errors[-1]
    assert not finished
    assert (document.read_bytes(), media.read_bytes()) == before
    assert len(controller.assets) == 1 and not controller.assets[0]['offline']


def test_probe_does_not_block_qt_and_cancel_prevents_publication(case, controller, monkeypatch):
    suite, pid, aid, document, media, sources = case
    before = document.read_bytes(), media.read_bytes()
    probe = suite._probe
    entered, release = threading.Event(), threading.Event()
    ticks, finished = [], []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(True))
    def blocked(path,**kwargs):
        entered.set()
        assert release.wait(8)
        return probe(path,**kwargs)
    monkeypatch.setattr(suite, '_probe', blocked)
    controller.relink.finished.connect(lambda *args: finished.append(args))
    timer.start()
    try:
        assert controller.relink.start(aid, str(sources['replacement']))
        wait(entered.is_set)
        QTest.qWait(60)
        assert len(ticks) >= 3
        assert not controller.relink.start(aid, str(sources['replacement']))
        assert controller.relink.cancel()
        release.set()
        wait(lambda: not controller.relink.busy)
        assert not finished and 'cancelada' in controller.relink.message.lower()
        assert (document.read_bytes(), media.read_bytes()) == before
    finally:
        release.set()
        timer.stop()


def test_worker_result_after_project_switch_does_not_refresh_other_library(case, controller, monkeypatch):
    suite, pid, aid, document, media, sources = case
    other = suite.create_project(ProjectCreate(name='Outro projeto'))['projectId']
    probe = suite._probe
    entered, release = threading.Event(), threading.Event()
    finished = []
    def blocked(path,**kwargs):
        entered.set()
        assert release.wait(8)
        return probe(path,**kwargs)
    monkeypatch.setattr(suite, '_probe', blocked)
    controller.relink.finished.connect(lambda *args: finished.append(args))
    try:
        assert controller.relink.start(aid, str(sources['replacement']))
        wait(entered.is_set)
        controller.setProjectId(other)
        release.set()
        wait(lambda: not controller.relink.busy)
        assert controller.projectId == other and not controller.assets
        assert finished[0][0] == pid
        assert suite._asset(suite.get_project(pid), aid)['fps'] == 20
    finally:
        release.set()


def test_shutdown_cancels_worker_and_stops_further_start(case, controller, monkeypatch):
    suite, pid, aid, document, media, sources = case
    before = document.read_bytes(), media.read_bytes()
    probe = suite._probe
    entered, release = threading.Event(), threading.Event()
    def blocked(path,**kwargs):
        entered.set()
        assert release.wait(8)
        return probe(path,**kwargs)
    monkeypatch.setattr(suite, '_probe', blocked)
    assert controller.relink.start(aid, str(sources['replacement']))
    wait(entered.is_set)
    thread = controller.relink._thread
    release.set()
    controller.relink.shutdown()
    assert not thread.is_alive()
    assert (document.read_bytes(), media.read_bytes()) == before
    assert not controller.relink.start(aid, str(sources['replacement']))


def test_import_cannot_run_concurrently_with_relink(case, controller, monkeypatch):
    suite, pid, aid, document, media, sources = case
    probe = suite._probe
    entered, release = threading.Event(), threading.Event()
    errors, imports = [], []
    def blocked(path,**kwargs):
        entered.set()
        assert release.wait(8)
        return probe(path,**kwargs)
    monkeypatch.setattr(suite, '_probe', blocked)
    controller.errorOccurred.connect(errors.append)
    controller.importStarted.connect(imports.append)
    try:
        assert controller.relink.start(aid, str(sources['replacement']))
        wait(entered.is_set)
        controller.importFiles([QUrl.fromLocalFile(str(sources['replacement']))])
        assert not imports and errors and 'andamento' in errors[-1]
        assert controller.relink.cancel()
        release.set()
        wait(lambda: not controller.relink.busy)
        assert len(suite.get_project(pid)['assets']) == 1
    finally:
        release.set()


def test_existing_backfill_finishes_before_relink_revision_is_acquired(case, controller, monkeypatch):
    suite, pid, aid, document, media, sources = case
    generate = suite.ensure_asset_previews
    entered, release = threading.Event(), threading.Event()
    def blocked(project_id, asset_id,**kwargs):
        entered.set()
        assert release.wait(8)
        return generate(project_id, asset_id,**kwargs)
    monkeypatch.setattr(suite, 'ensure_asset_previews', blocked)
    with suite.lock:
        project = suite._load_project(pid)
        suite._asset(project, aid).update(thumbPath='', wavePath='')
        suite._save_project(project)
    with controller._backfill_guard:
        controller._backfill_attempted.discard((pid, aid))
    controller.refresh()
    wait(entered.is_set)
    try:
        assert controller.relink.start(aid,str(sources['replacement']))
        QTest.qWait(50)
        assert controller.relink.busy and controller.relink.progress==0
        release.set()
        wait(lambda: not controller.relink.busy)
        assert controller.relink.progress==100,controller.relink.message
        assert suite._asset(suite.get_project(pid),aid)['fps']==20
    finally:
        release.set()
