"""Cancelamento explícito persiste diante de despacho/resultado e metadados tardios."""
import json
import subprocess
import time

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from desktop.controllers.preview_controller import PreviewController
from editor_suite import ClipCreate, ProjectCreate


@pytest.fixture
def preview(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    source = tmp_path / 'blue.mkv'
    subprocess.run([resolve_ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i',
                    'color=c=blue:s=320x240:r=20:d=0.4', '-c:v', 'ffv1', str(source)],
                   check=True, capture_output=True, timeout=30)
    suite = create_suite(tmp_path / 'suite')
    controller = PreviewController(suite)
    try:
        pid = suite.create_project(ProjectCreate(name='Cancel', width=320, height=240, fps=20))['projectId']
        asset = suite.add_local_file(pid, source)['assetId']
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
                                      track='video', assetId=asset, sourceStart=0, sourceEnd=.4))
        controller.setProjectId(pid)
        controller._timer.stop()
        controller._debounce.stop()
        yield suite, pid, controller
        assert app is not None
    finally:
        controller.shutdown()
        shutdown_suite(suite)


def commit_metadata(suite, pid):
    with suite.lock:
        project = suite._load_project(pid)
        project['assets'][0]['thumbPath'] = 'cache/thumbnails/late.jpg'
        suite._save_project(project)


def wait_ready(controller):
    deadline = time.monotonic() + 30
    while controller.state not in ('ready', 'error') and time.monotonic() < deadline:
        controller.refresh()
        QTest.qWait(20)
    assert controller.state == 'ready', controller.message
    streams = json.loads(subprocess.run([resolve_ffprobe(), '-v', 'error', '-show_streams',
                         '-of', 'json', controller._path], check=True,
                         capture_output=True, timeout=30).stdout)['streams']
    assert streams[0]['width'] == 320 // controller.divisor
    assert streams[0]['height'] == 240 // controller.divisor


def test_queued_dispatch_does_not_restart_explicitly_canceled_preview(preview):
    _, _, controller = preview
    controller.cancel()
    controller._start()  # Já entregue pelo timer antes de stop(), sem novo pedido.
    assert controller.state == 'canceled', controller.message
    assert not controller._job
    assert not controller._debounce.isActive()


def test_metadata_commit_updates_context_without_restarting_canceled_preview(preview):
    suite, pid, controller = preview
    controller.cancel()
    commit_metadata(suite, pid)
    controller.refresh()
    assert controller._revision == suite.get_project(pid)['revision']
    assert controller.managed
    assert controller.state == 'canceled', controller.message
    assert not controller._job and not controller._debounce.isActive()


@pytest.mark.parametrize('late_status', ['failed', 'completed'])
def test_job_result_delivered_after_cancel_cannot_publish_or_overwrite_state(preview, monkeypatch, late_status):
    suite, _, controller = preview
    controller._job = 'delivery-in-flight'
    published = []
    controller.ready.connect(lambda *args: published.append(args))

    def delivered_after_cancel(job_id):
        assert job_id == 'delivery-in-flight'
        controller.cancel()
        return {'status': late_status, 'message': 'Resultado anterior', 'result': {}}

    monkeypatch.setattr(suite, 'get_job', delivered_after_cancel)
    controller._poll()
    assert controller.state == 'canceled', controller.message
    assert not controller._job and not published


@pytest.mark.parametrize('request_kind', ['retry', 'quality'])
def test_explicit_request_after_cancel_uses_current_revision_and_renders_real_media(preview, request_kind):
    suite, pid, controller = preview
    controller.cancel()
    commit_metadata(suite, pid)
    controller.refresh()
    if request_kind == 'retry':
        controller.retry()
    else:
        controller.setDivisor(2)
    controller._debounce.stop()
    controller._start()
    wait_ready(controller)
    assert controller._revision == suite.get_project(pid)['revision']


def test_project_switch_after_cancel_updates_managed_state_and_resumes_new_project(preview):
    suite, pid, controller = preview
    controller.cancel()
    empty = suite.create_project(ProjectCreate(name='Empty'))['projectId']
    controller.setProjectId(empty)
    assert controller.state == 'idle' and not controller.managed
    controller.setProjectId(pid)
    controller._timer.stop()
    controller._debounce.stop()
    controller._start()
    wait_ready(controller)
