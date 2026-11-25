"""Evidências usadas pelo monitor de decode do player Qt/FFmpeg."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QtMsgType
from PySide6.QtGui import QGuiApplication

from desktop.controllers.decoder_acceleration import DecoderAccelerationMonitor

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APP = None

def _monitor() -> DecoderAccelerationMonitor:
    global _APP
    app = QGuiApplication.instance()
    if app is None:
        # A suíte pode executar QtMultimedia/QML depois deste módulo no mesmo
        # worker. QCoreApplication não pode ser promovida a QGuiApplication.
        _APP = QGuiApplication([])
    return DecoderAccelerationMonitor()


def test_confirma_backend_somente_depois_do_formato_hardware_selecionado():
    monitor = _monitor()
    assert monitor.state == "unknown"
    monitor._consume('Found potential codec "h264" for hw accel 7 ; Checking the hw device...')
    monitor._consume("    Checking HW context: d3d11va")
    monitor._consume("HW device is OK")
    assert monitor.state == "unknown"  # contexto disponível não prova uso

    monitor._consume("Selected format 171 for hw 7")
    assert monitor.state == "hardware"
    assert monitor.backend == "d3d11va"
    assert monitor.label == "Decode: HW (D3D11VA)"
    assert "exportação é independente" in monitor.detail


def test_confirma_software_e_descarta_resultado_de_midia_anterior():
    monitor = _monitor()
    monitor._consume("No hw acceleration found for codec id 27")
    monitor._consume("Selected format with no conversion 0")
    assert monitor.state == "software"
    assert monitor.label == "Decode: software"

    old_epoch = monitor.epoch
    monitor.reset()
    monitor.consume_if_current(old_epoch, "Selected format 171 for hw 7")
    assert monitor.state == "unknown"
    assert monitor.label == "Decode: auto"


def test_monitor_ignora_logs_sem_decisao_de_formato():
    monitor = _monitor()
    monitor._consume("Check device types")
    monitor._consume("Found potential codec \"h264\" for hw accel 7")
    monitor._consume("Checking HW context: d3d11va")
    assert monitor.state == "unknown"


def test_logger_ignora_monitor_cpp_destruido_e_continua_notificando_o_vivo():
    from types import SimpleNamespace

    from shiboken6 import delete

    from desktop.controllers import decoder_acceleration as module

    dead, live = _monitor(), _monitor()
    delete(dead)
    assert dead not in module._MONITORS
    # Reproduz um snapshot/registro antigo mesmo após a remoção por destroyed.
    module._MONITORS.add(dead)
    module._message_handler(QtMsgType.QtDebugMsg,
                            SimpleNamespace(category=module._CATEGORY),
                            "Selected format with no conversion 0")
    QCoreApplication.processEvents()
    assert dead not in module._MONITORS
    assert live.state == "software"


def test_destruicao_entre_checagem_e_timer_nao_interrompe_logger(monkeypatch):
    from types import SimpleNamespace

    from shiboken6 import delete

    from desktop.controllers import decoder_acceleration as module

    monitor = _monitor()
    schedule = module.QTimer.singleShot

    def destroy_before_schedule(delay, target, callback):
        if target is monitor:
            delete(target)
        return schedule(delay, target, callback)

    monkeypatch.setattr(module.QTimer, "singleShot", destroy_before_schedule)
    module._message_handler(QtMsgType.QtDebugMsg,
                            SimpleNamespace(category=module._CATEGORY),
                            "Selected format with no conversion 0")
    assert monitor not in module._MONITORS


@pytest.mark.parametrize("stream_mode", ["windowed", "closed"])
def test_qt_sem_console_preserva_log_e_inicia_player(tmp_path, stream_mode):
    """Mensagens Qt reais no mesmo ambiente de streams do EXE windowed."""
    code = r'''
import logging
import sys
from pathlib import Path
from PySide6.QtCore import qWarning, qCritical
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QMediaPlayer
from app.logging_setup import setup_logging
from desktop.controllers.decoder_acceleration import DecoderAccelerationMonitor

root = Path(sys.argv[1])
setup_logging(root / "editor_suite")
app = QGuiApplication([])
monitor = DecoderAccelerationMonitor()
original_stderr = sys.stderr
if sys.argv[2] == "closed":
    stream = (root / "closed.txt").open("w")
    stream.close()
    sys.stderr = stream
else:
    sys.stderr = None
try:
    qWarning("windowed-warning-proof")
    qCritical("windowed-critical-proof")
    player = QMediaPlayer()
    app.processEvents()
finally:
    sys.stderr = original_stderr
logging.shutdown()
text = (root / "logs" / "pvs.log").read_text(encoding="utf-8")
assert "WARNING" in text and "windowed-warning-proof" in text
assert "ERROR" in text and "windowed-critical-proof" in text
print("PLAYER_READY")
'''
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path), stream_mode],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=45,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PLAYER_READY" in result.stdout
