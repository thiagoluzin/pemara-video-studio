"""FASE 17 (lento): Whisper de verdade com fala sintetizada na hora.

Gera WAV via System.Speech (Windows, offline); pula se indisponivel.
Nenhum binario commitado: a fala e sintetizada a cada execucao.
"""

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
QtCore = pytest.importorskip("PySide6.QtCore")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.tool_router import call  # noqa: E402
from desktop.controllers.caption_controller import CaptionController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

SPEECH_TEXT = "Hello world. This is a transcription test. One two three."


def _make_speech(path: Path) -> bool:
    """TTS offline do Windows; False se indisponivel (teste pula)."""
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = -2; "
        f"$s.SetOutputToWaveFile('{path}'); "
        f"$s.Speak('{SPEECH_TEXT}'); "
        "$s.Dispose()"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError):
        return False
    return path.is_file() and path.stat().st_size > 10000


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def _wait_for(predicate, timeout_ms=120000):
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setInterval(500)
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timer.start()
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return predicate()


@pytest.fixture()
def speech(tmp_path):
    wav = tmp_path / "fala.wav"
    if not _make_speech(wav):
        pytest.skip("TTS offline indisponivel")
    return wav


def test_whisper_transcreve_fala(speech, tmp_path):
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="LEG"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, speech)
        ctl = CaptionController(suite)
        ctl.setProjectId(pid)
        assert ctl.whisperStatus()["ready"] is True
        assert ctl.startTranscription(asset["assetId"]) is True
        assert _wait_for(lambda: ctl.property("state") in ("done", "failed"), 420000)
        assert ctl.property("state") == "done"
        transcript = ctl.property("transcript")
        assert transcript, "Whisper nao extraiu nada da fala"
        full = " ".join(s["text"] for s in transcript).lower()
        assert "hello world" in full
        matches = ctl.searchPhrase("world")
        assert matches and matches[0]["start"] >= 0
    finally:
        shutdown_suite(suite)


def test_whisper_cria_legendas_na_timeline(speech, tmp_path):
    _app()
    suite = create_suite(tmp_path / "suite2")
    try:
        project = suite.create_project(ProjectCreate(name="LEG2"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, speech)
        ctl = CaptionController(suite)
        ctl.setProjectId(pid)
        erros: list = []
        ctl.errorOccurred.connect(erros.append)
        assert ctl.createCaptions(asset["assetId"]) is True
        assert _wait_for(lambda: ctl.property("state") in ("done", "failed"), 420000)
        assert ctl.property("state") == "done", erros
        text_clips = [c for c in suite.get_project(pid)["clips"] if c.get("track") == "caption"]
        assert text_clips and "hello" in text_clips[0].get("text", "").lower()
    finally:
        shutdown_suite(suite)


def test_router_caption_tools(speech, tmp_path):
    _app()
    suite = create_suite(tmp_path / "suite3")
    try:
        project = suite.create_project(ProjectCreate(name="LEG3"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, speech)
        job = call(suite, pid, "caption.transcribe", {"assetId": asset["assetId"]})
        assert job["job"]["jobId"]
        found_before = call(suite, pid, "caption.find_phrase", {"phrase": "hello"})
        assert found_before["matches"] == []  # nada legendado ainda
        job2 = call(suite, pid, "caption.create", {"assetId": asset["assetId"]})
        assert job2["job"]["jobId"]
    finally:
        shutdown_suite(suite)


def test_whisper_grava_palavras_e_persiste_no_asset(speech, tmp_path):
    """Item 23 de verdade: palavras com tempo, locutor, confianca — e a
    transcricao fica GRAVADA no asset (reload nao perde)."""
    _app()
    suite = create_suite(tmp_path / "suite4")
    try:
        project = suite.create_project(ProjectCreate(name="PALAVRAS"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, speech)
        ctl = CaptionController(suite)
        ctl.setProjectId(pid)
        assert ctl.startTranscription(asset["assetId"]) is True
        assert _wait_for(lambda: ctl.property("state") in ("done", "failed"), 420000)
        assert ctl.property("state") == "done"
        transcript = ctl.property("transcript")
        assert transcript, "Whisper nao extraiu nada da fala"
        palavras = [w for s in transcript for w in (s.get("words") or [])]
        assert palavras, "sem timestamps de palavra (word_timestamps?)"
        texto_palavras = " ".join(w["text"] for w in palavras).lower()
        assert "hello" in texto_palavras and "world" in texto_palavras
        assert all(w["end"] >= w["start"] for w in palavras)
        assert all(s.get("speaker") for s in transcript)
        assert all(s.get("confidence", 0) > 0 for s in transcript)
        # Persistiu no asset: ler de novo sem transcrever.
        gravada = suite.get_transcript(pid, asset["assetId"])
        assert len(gravada["segments"]) == len(transcript)
        ctl2 = CaptionController(suite)
        ctl2.setProjectId(pid)
        assert ctl2.loadTranscript(asset["assetId"]) is True
        assert len(ctl2.property("transcript")) == len(transcript)
        assert ctl2.loadTranscript("asset_que_nunca_existiu_123") is False
    finally:
        shutdown_suite(suite)


def test_traducao_en_pt_via_llm_local(speech, tmp_path):
    """Item 29 de verdade: LLM local traduz a transcricao gravada.

    Usa o Ollama com qwen (fora da configuracao do app): o que se prova e
    o maquinario (prompt -> parse -> gravacao), nao o modelo configurado
    pelo usuario (que pode ser qualquer um, bom ou ruim de formato).
    """
    import json as _json
    import urllib.request as _url

    _app()
    try:
        with _url.urlopen("http://localhost:11434/api/tags", timeout=10) as resp:
            modelos = _json.loads(resp.read().decode("utf-8", "replace"))
        nomes = [str(m.get("name") or "") for m in (modelos.get("models") or [])]
    except Exception:
        pytest.skip("Ollama indisponivel")
    if not any("qwen" in n.lower() for n in nomes):
        pytest.skip("Ollama sem qwen")
    from providers import build_provider

    from backend.config import AiSettings

    qwen = build_provider(
        AiSettings(provider="ollama", model="qwen3.5:9b-q4_K_M",
                   max_tokens=512, temperature=0.0)
    )
    # Warm-up: Ollama sobe o modelo sob demanda e as primeiras respostas
    # podem vir vazias. Sem modelo quente, o teste seria loteria.
    quente = False
    for _tentativa in range(4):
        try:
            if qwen.chat([{"role": "user", "content": "Responda so: OK"}], timeout=120).strip():
                quente = True
                break
        except Exception:
            pass
        import time as _time

        _time.sleep(20)
    if not quente:
        pytest.skip("Ollama nao aqueceu o modelo")
    suite = create_suite(tmp_path / "suite6")
    suite._provider = lambda: qwen
    try:
        project = suite.create_project(ProjectCreate(name="TRAD"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, speech)
        # Transcricao PT gravada direto (a deteccao de idioma do Whisper num
        # ditado curto em ingles e instavel; o que se prova aqui e a
        # traducao PT->EN, a direcao principal do plano).
        revisao = int(suite.get_project(pid).get("revision") or 0)
        suite.save_transcript(
            pid, asset["assetId"], revisao,
            {"language": "pt",
             "segments": [
                 {"start": 0.0, "end": 1.5, "text": "olá mundo, tudo bem?",
                  "words": [], "confidence": 0.9, "speaker": "Speaker 1"},
                 {"start": 1.5, "end": 3.0, "text": "vamos editar este vídeo",
                  "words": [], "confidence": 0.85, "speaker": "Speaker 1"},
             ]},
        )
        ctl = CaptionController(suite)
        ctl.setProjectId(pid)
        erros: list = []
        ctl.errorOccurred.connect(erros.append)
        assert ctl.loadTranscript(asset["assetId"]) is True
        assert ctl.translateTranscript(asset["assetId"], "en") is True
        assert _wait_for(lambda: not ctl.property("translationBusy"), 300000), erros
        traduzida = ctl.property("translation")
        assert len(traduzida) == 2, erros
        assert [s["start"] for s in traduzida] == [0.0, 1.5]
        assert all("olá" not in t["text"].lower() for t in traduzida), traduzida
        assert ctl.property("translationLanguage") == "en"
        # Persiste no asset.
        gravada = suite.get_project(pid)["assets"][0].get("translations") or {}
        assert "en" in gravada and len(gravada["en"]["segments"]) == 2
    finally:
        shutdown_suite(suite)


def _make_speech_with_pause(path: Path) -> None:
    """1s fala + 1.2s silencio + 1s fala (ffmpeg puro, sem TTS)."""
    import shutil as _sh

    ffmpeg = _sh.which("ffmpeg") or "ffmpeg"
    subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1.2",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=1",
            "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1",
            str(path),
        ],
        check=True,
    )


def test_silencio_detecta_pausa_e_remove_da_timeline(tmp_path):
    """Item 27 de verdade: pausa real no audio -> detecta -> extrai."""
    import shutil as _sh

    _app()
    assert _sh.which("ffmpeg") and _sh.which("ffprobe")
    pausa = tmp_path / "pausa.wav"
    _make_speech_with_pause(pausa)
    suite = create_suite(tmp_path / "suite5")
    try:
        project = suite.create_project(ProjectCreate(name="PAUSA"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, pausa)
        resultado = suite.detect_asset_silences(pid, asset["assetId"], 0.8)
        assert resultado["count"] >= 1
        meio = [s for s in resultado["silences"] if s["start"] >= 0.7]
        assert meio, resultado["silences"]
        assert meio[0]["end"] - meio[0]["start"] >= 0.8

        from desktop.controllers.timeline_controller import TimelineController

        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        assert timeline.addClipFromAsset("voice", asset["assetId"], 0.0) is True
        assert timeline.removeSilences(
            asset["assetId"], resultado["silences"], 0.1, 0.1
        ) is True
        clips = [
            c for t in timeline.property("tracks")
            if t["trackId"] == "voice" for c in t["clips"]
        ]
        total = sum(c["timelineEnd"] - c["timelineStart"] for c in clips)
        assert total < 3.2 - 0.8  # a pausa saiu (com folga de medida)
    finally:
        shutdown_suite(suite)
