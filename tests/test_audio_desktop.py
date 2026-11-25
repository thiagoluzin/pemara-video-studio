"""FASE 18 (lento): motor de audio real (FFmpeg) + swap + router."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.tool_router import call  # noqa: E402
from desktop.controllers.audio_controller import AudioController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


@pytest.fixture()
def studio(tmp_path):
    _app()
    media = tmp_path / "origens"
    media.mkdir()
    # Voz com silencio de 1 s no meio (detectavel).
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1",
         "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
         "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1",
         str(media / "voz.wav")],
        check=True,
    )
    # Cama musical continua (p/ duck).
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "sine=frequency=220:duration=3",
         str(media / "musica.wav")],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    project = suite.create_project(ProjectCreate(name="AUD"))
    pid = project["projectId"]
    voice = suite.add_local_file(pid, media / "voz.wav")
    music = suite.add_local_file(pid, media / "musica.wav")
    yield suite, pid, voice["assetId"], music["assetId"]
    shutdown_suite(suite)


def _duration(path: Path) -> float:
    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(probe.stdout.strip())


def test_normalize_denoise_compress_limit(studio):
    suite, pid, voice_id, _music_id = studio
    for op in ("normalize", "denoise", "compress", "limit"):
        variant = suite.process_audio(pid, voice_id, [{"op": op}])
        assert variant["source"] == "audio-process"
        out = suite.asset_path(pid, variant["assetId"])[0]
        assert out.suffix == ".wav" and out.stat().st_size > 1000
        assert abs(_duration(out) - 3.0) < 0.3


def test_silence_detect_e_loudness(studio):
    suite, pid, voice_id, _music_id = studio
    analysis = suite.audio_analysis(pid, voice_id)
    silences = analysis["silences"]
    assert silences, "silencio de 1 s nao detectado"
    assert abs(silences[0]["start"] - 1.0) < 0.3
    assert abs(silences[0]["end"] - 2.0) < 0.3
    assert float(analysis["loudness"]["input_i"]) < 0


def test_duck_e_swap_no_clipe(studio):
    _app()
    suite, pid, voice_id, music_id = studio
    ducked = suite.process_audio(pid, music_id, [{"op": "duck"}], duck_asset_id=voice_id)
    assert ducked["source"] == "audio-process"
    ctl = AudioController(suite)
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    assert timeline.addClipFromAsset("music", ducked["assetId"], 0.0) is True
    clip_id = suite.get_project(pid)["clips"][0]["clipId"]
    # Variante da variante + troca preservando posicao.
    normed = suite.process_audio(pid, ducked["assetId"], [{"op": "normalize"}])
    assert ctl.swapClipSource(pid, clip_id, normed["assetId"]) is True
    clips = suite.get_project(pid)["clips"]
    assert len(clips) == 1 and clips[0]["assetId"] == normed["assetId"]
    assert clips[0]["timelineStart"] == 0.0


def test_router_audio(studio):
    suite, pid, voice_id, music_id = studio
    assert call(suite, pid, "audio.normalize", {"assetId": voice_id})["asset"]["kind"] == "audio"
    assert call(suite, pid, "audio.detect_silence", {"assetId": voice_id})["analysis"]["silences"]
    assert call(suite, pid, "audio.duck",
                 {"assetId": music_id, "voiceAssetId": voice_id})["asset"]["assetId"]


def test_apply_audio_role_marca_o_asset(studio):
    """Item 62/190: o papel de audio processa e fica gravado no asset."""
    suite, pid, _voice_id, music_id = studio
    novo = suite.apply_audio_role(pid, music_id, "music")
    assert novo["source"] == "audio-process"
    assert novo["audioRole"] == "music"
    via = call(suite, pid, "audio.apply_role", {"assetId": music_id, "role": "sfx"})
    assert via["asset"]["audioRole"] == "sfx"


def test_remix_encaixa_na_duracao(studio):
    """Item 66: encaixa a musica na duracao (loop se curta, corte se longa)."""
    suite, pid, _voice_id, music_id = studio
    maior = suite.remix_audio(pid, music_id, 5.0)
    assert maior["source"] == "audio-remix"
    caminho, _meta = suite.asset_path(pid, maior["assetId"])
    assert abs(_duration(caminho) - 5.0) < 0.4
    menor = suite.remix_audio(pid, music_id, 1.5)
    caminho2, _meta = suite.asset_path(pid, menor["assetId"])
    assert abs(_duration(caminho2) - 1.5) < 0.4
    # Pelo copiloto tambem.
    via = call(suite, pid, "audio.remix", {"assetId": music_id, "duration": 2.0})
    assert via["asset"]["source"] == "audio-remix"
