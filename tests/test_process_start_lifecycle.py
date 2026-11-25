"""Deterministic creation/shutdown interleavings, with real private children."""
import subprocess
import sys
import threading

import pytest

from backend.editor_core.common import EditorSuiteError
from backend.editor_core.job_service import JobService


def start(service, jid, factory):
    # Exercise the historical create-then-register path before the repair.
    if hasattr(service, 'start_process'):
        return service.start_process(jid, factory)
    child = factory()
    service.register_process(jid, child)
    return child


def test_shutdown_waits_for_creation_and_collects_child():
    service = JobService()
    jid = service.create('', 'test', 'private child')['jobId']
    created, release, closed = threading.Event(), threading.Event(), threading.Event()
    children, errors = [], []

    def factory():
        child = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'],
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        children.append(child)
        created.set()
        assert release.wait(5)
        return child

    def spawn():
        try:
            start(service, jid, factory)
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=spawn)
    closer = threading.Thread(target=lambda: (service.shutdown(), closed.set()))
    worker.start()
    try:
        assert created.wait(5)
        closer.start()
        assert not closed.wait(.15), 'shutdown missed a child during creation'
        release.set()
        worker.join(5)
        closer.join(5)
        assert closed.is_set() and not errors
        assert children[0].poll() is not None
        assert not service.processes
        assert service.get(jid)['status'] == 'interrupted'
    finally:
        release.set()
        worker.join(5)
        if closer.ident:
            closer.join(5)
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)


@pytest.mark.parametrize('state', ['closing', 'canceled', 'completed', 'failed'])
def test_no_child_after_terminal_or_close(state):
    service = JobService()
    jid = service.create('', 'test', 'private child')['jobId']
    if state == 'closing':
        service.shutdown()
    elif state == 'canceled':
        service.cancel(jid)
    else:
        service.update(jid, status=state)
    called = []
    with pytest.raises(EditorSuiteError):
        start(service, jid, lambda: called.append(True))
    assert not called and not service.processes


def test_failed_factory_does_not_register_or_hold_lock():
    service = JobService()
    jid = service.create('', 'test', 'private child')['jobId']

    def fail():
        raise PermissionError('injected private launch failure')

    with pytest.raises(PermissionError):
        start(service, jid, fail)
    assert not service.processes
    service.shutdown()


def test_cancel_during_creation_terminates_child():
    service = JobService()
    jid = service.create('', 'test', 'private child')['jobId']

    def factory():
        child = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'],
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        service.cancel(jid)
        return child

    child = start(service, jid, factory)
    try:
        child.wait(timeout=5)
        assert service.is_canceled(jid)
    finally:
        service.shutdown()


def test_registration_error_collects_created_child(monkeypatch):
    service = JobService()
    jid = service.create('', 'test', 'private child')['jobId']
    children = []

    def factory():
        child = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'],
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        children.append(child)
        return child

    def fail(*args):
        raise OSError('injected job storage failure')

    monkeypatch.setattr(service, 'register_process', fail)
    try:
        with pytest.raises(OSError, match='injected'):
            start(service, jid, factory)
        assert children[0].poll() is not None and not service.processes
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)


def test_second_live_process_cannot_replace_owned_child():
    service = JobService()
    jid = service.create('', 'test', 'private child')['jobId']
    child = start(service, jid, lambda: subprocess.Popen(
        [sys.executable, '-c', 'import time;time.sleep(60)'],
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
    called = []
    try:
        with pytest.raises(EditorSuiteError, match='ativo'):
            start(service, jid, lambda: called.append(True))
        assert not called and service.processes[jid] is child
    finally:
        service.shutdown()


def test_voice_adapter_keeps_factory_flags_and_events():
    from backend.editor_core.jobs import JobsMixin
    from backend.editor_core.voice_conversion import VoiceConversionMixin

    class PrivateSuite(JobsMixin, VoiceConversionMixin):
        pass

    suite = PrivateSuite()
    suite.job_service = JobService()
    jid = suite._create_job('', 'test', 'private worker')['jobId']
    try:
        result = suite._voice_conversion_process(jid, [sys.executable, '-c',
            'print(\'{"stage":"completed","ok":true,"samples":17}\')'],
            timeout=5, events=True)
        assert result['ok'] and result['samples'] == 17
        assert not suite.job_service.processes
    finally:
        suite.shutdown()
