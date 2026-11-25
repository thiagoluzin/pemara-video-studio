"""Ferramentas ausentes, executável errado e sondas reais sem bloquear o Qt."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QProcess
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from desktop.controllers.media_dependencies import MediaDependencies


@pytest.fixture()
def monitor():
    app = QGuiApplication.instance() or QGuiApplication([])
    ctl = MediaDependencies(timeout_ms=150)
    yield ctl
    ctl.shutdown()
    assert app is not None


def wait_checked(ctl):
    for _ in range(250):
        if ctl.state['checked'] and not ctl.state['checking']:
            return ctl.state
        QTest.qWait(10)
    raise AssertionError(ctl.state)


def test_missing_tools_report_both_without_touching_files(monitor, tmp_path):
    original = tmp_path / 'project.json'
    original.write_bytes(b'{"preserved":true}')
    assert monitor.refresh({name:str(tmp_path / (name + '.exe')) for name in ('ffmpeg','ffprobe')})
    state = wait_checked(monitor)
    assert not state['ready']
    assert [row['id'] for row in state['items'] if not row['available']] == ['ffmpeg','ffprobe']
    assert 'FFmpeg' in state['message'] and 'FFprobe' in state['message']
    assert original.read_bytes() == b'{"preserved":true}'


def test_wrong_executable_is_not_reported_as_available(monitor, tmp_path):
    monitor._timeout_ms = 3000
    monitor.refresh({'ffmpeg':sys.executable,'ffprobe':str(tmp_path / 'missing.exe')})
    state = wait_checked(monitor)
    row = state['items'][0]
    assert not row['available'] and row['status'] == 'invalid'
    assert not state['ready']


def test_real_tools_version_and_retry_after_missing(monitor, tmp_path):
    monitor.refresh({name:str(tmp_path / name) for name in ('ffmpeg','ffprobe')})
    assert not wait_checked(monitor)['ready']
    commands = {name:shutil.which(name) for name in ('ffmpeg','ffprobe')}
    assert all(commands.values()), 'Este teste exige as ferramentas reais do ambiente do projeto'
    monitor._timeout_ms = 3000
    assert monitor.refresh(commands)
    state = wait_checked(monitor)
    assert state['ready']
    assert all(row['available'] and row['version'].startswith(row['id'] + ' version') for row in state['items'])


def test_timeout_does_not_block_event_loop_and_kills_child(monitor, monkeypatch, tmp_path):
    original_start = QProcess.start
    def sleeping_start(process):
        process.setArguments(['-c','import time; time.sleep(10)'])
        original_start(process)
    monkeypatch.setattr(QProcess, 'start', sleeping_start)
    monitor.refresh({'ffmpeg':sys.executable,'ffprobe':str(tmp_path / 'missing')})
    assert not monitor.refresh({'ffmpeg':sys.executable,'ffprobe':sys.executable})
    state = wait_checked(monitor)
    assert state['items'][0]['status'] == 'timeout'
    for _ in range(50):
        if all(p.state() == QProcess.NotRunning for p in monitor._processes.values()):
            break
        QTest.qWait(10)
    assert all(p.state() == QProcess.NotRunning for p in monitor._processes.values())


def test_shutdown_stops_pending_probes(monitor, monkeypatch, tmp_path):
    original_start = QProcess.start
    def sleeping_start(process):
        process.setArguments(['-c','import time; time.sleep(10)'])
        original_start(process)
    monkeypatch.setattr(QProcess, 'start', sleeping_start)
    monitor.refresh({'ffmpeg':sys.executable,'ffprobe':str(tmp_path / 'missing')})
    QTest.qWait(20)
    monitor.shutdown()
    assert all(p.state() == QProcess.NotRunning for p in monitor._processes.values())
