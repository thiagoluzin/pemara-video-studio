"""FASE 5 (lento): transporte mpv out-of-process via JSON IPC.

Mesmo contrato do `MpvBridge`, sem codigo nativo no processo: crash no
decoder nao derruba a suite nem o editor. Pula se `mpv.exe` ausente.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engines.player.mpv_ipc import MpvIpcBridge, MpvIpcError, find_mpv_binary  # noqa: E402

pytestmark = pytest.mark.skipif(not find_mpv_binary(), reason="mpv.exe ausente")

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    target = tmp_path_factory.mktemp("ipc") / "v.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=4:size=160x120:rate=30",
            str(target),
        ],
        check=True,
    )
    return target


@pytest.fixture(scope="module")
def engine():
    """UMA instancia por modulo: igual ao app (um player engine)."""
    bridge = MpvIpcBridge()
    yield bridge
    bridge.terminate()


def test_encontra_binario():
    assert find_mpv_binary().lower().endswith("mpv.exe")


def test_play_pause_seek(engine, clip):
    bridge = engine
    bridge.play_file(str(clip))
    assert bridge.wait_position(0.5) >= 0.5
    bridge.pause()
    frozen = bridge.snapshot()
    assert frozen["paused"] is True
    time.sleep(0.6)
    assert abs(bridge.snapshot()["position"] - frozen["position"]) < 0.15
    bridge.play()
    bridge.seek(3.0)
    assert bridge.wait_position(3.0) >= 3.0
    bridge.stop()


def test_frame_step_loop_eof(engine, clip):
    bridge = engine
    bridge.play_file(str(clip))
    bridge.wait_position(1.0)
    bridge.pause()
    time.sleep(0.3)
    positions = []
    for _ in range(3):
        bridge.frame_step()
        time.sleep(0.3)
        positions.append(bridge.snapshot()["position"])
    assert all(b >= a for a, b in zip(positions, positions[1:], strict=False))
    assert positions[-1] > positions[0]
    bridge.seek(3.9)  # sem loop: fim do arquivo vira eof-reached
    bridge.play()  # seek com pause nao anda sozinho
    deadline = time.time() + 10
    while not bridge.snapshot()["eof"] and time.time() < deadline:
        time.sleep(0.2)
    assert bridge.snapshot()["eof"] is True
    bridge.set_loop(True)  # sem crash; troca de modo apos EOF
    bridge.set_volume(50.0)
    bridge.set_loop(False)
    bridge.stop()


def test_arquivo_inexistente(engine):
    with pytest.raises(FileNotFoundError):
        engine.play_file("nao-existe.mp4")


def test_binario_ausente_e_erro():
    with pytest.raises(MpvIpcError):
        MpvIpcBridge(mpv_binary="nao-existe-mpv.exe")
