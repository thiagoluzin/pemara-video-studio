"""FASE 18 (rapida): filtros puros + guards do AudioController.

FFmpeg de verdade vive em `tests/test_audio_desktop.py` (lento).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from desktop.controllers.audio_controller import AudioController  # noqa: E402
from engines.audio.filters import build_af, validate_ops  # noqa: E402
from engines.audio.filters import (  # noqa: E402
    AUDIO_ROLES,
    ROLE_OPS,
    normalize_audio_role,
)


def test_audio_roles_e_presets():
    """Item 62/190: papeis de audio e a cadeia de cada um."""
    assert AUDIO_ROLES == ("dialogue", "music", "sfx", "ambience")
    assert ROLE_OPS["dialogue"] == ("enhance",)
    assert ROLE_OPS["sfx"] == ("normalize", "limit")
    assert normalize_audio_role("MUSIC") == "music"
    assert normalize_audio_role("xyz") == "dialogue"


def test_build_af_cadeias():
    assert build_af([{"op": "normalize"}]) == "loudnorm=I=-16:TP=-1.5:LRA=11"
    assert build_af([{"op": "denoise"}]) == "afftdn=nf=-25"
    assert "acompressor" in build_af([{"op": "compress"}])
    assert "alimiter" in build_af([{"op": "limit"}])
    assert "sidechaincompress" in build_af([{"op": "duck"}], duck_source=True)
    with pytest.raises(ValueError):
        build_af([{"op": "duck"}])  # sem sidechain
    with pytest.raises(ValueError):
        build_af([{"op": "voar"}])


def test_enhance_speech_encadeia_realce():
    """Item 63: realce de fala = highpass + denoise + compress + loudnorm."""
    cadeia = build_af([{"op": "enhance"}])
    assert "highpass=f=80" in cadeia
    assert "afftdn" in cadeia
    assert "acompressor" in cadeia
    assert "loudnorm" in cadeia


def test_validate_ops_limites():
    assert validate_ops([{"op": "normalize"}, {"op": "limit"}])
    with pytest.raises(ValueError):
        validate_ops([])
    with pytest.raises(ValueError):
        validate_ops([{"op": "normalize"}] * 5)
    with pytest.raises(ValueError):
        validate_ops([{"op": "duck"}, {"op": "duck"}])
    with pytest.raises(ValueError):
        validate_ops("normalize")


class FakeAudio:
    def __init__(self) -> None:
        self.processed: list = []
        self.analyzed: list = []

    def process_audio(self, pid, asset_id, ops, duck_asset_id="", audio_stream=0):
        self.processed.append((pid, asset_id, ops, duck_asset_id))
        return {"assetId": "novo"}

    def audio_analysis(self, pid, asset_id, audio_stream=0):
        self.analyzed.append((pid, asset_id))
        return {
            "assetId": asset_id,
            "silences": [{"start": 1.0, "end": 2.0}],
            "loudness": {"input_i": -20.0},
        }


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_controller_guards_e_sinais():
    _app()
    fake = FakeAudio()
    ctl = AudioController(fake)
    errors: list = []
    ctl.errorOccurred.connect(errors.append)
    assert ctl.processAsset("", "", "") is False
    assert ctl.analyzeAsset("", "") is False
    assert errors
    started: list = []
    finished: list = []
    ctl.processStarted.connect(lambda: started.append(True))
    ctl.processFinished.connect(finished.append)
    assert ctl.processAsset("p", "a", "normalize,denoise") is True
    assert started == [True]
    deadline = __import__("time").time() + 10
    while not finished and __import__("time").time() < deadline:
        QtGui.QGuiApplication.processEvents()
        __import__("time").sleep(0.05)
    assert finished == [True]
    assert fake.processed == [("p", "a", [{"op": "normalize"}, {"op": "denoise"}], "")]
    assert ctl.analyzeAsset("p", "a") is True
    deadline = __import__("time").time() + 10
    while not ctl.property("analysis") and __import__("time").time() < deadline:
        QtGui.QGuiApplication.processEvents()
        __import__("time").sleep(0.05)
    assert ctl.property("analysis")["loudness"]["input_i"] == -20.0


def test_inspector_qml():
    qml = REPO_ROOT / "desktop" / "qml" / "Inspector.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "processAsset" in text and "swapClipSource" in text and "analyzeAsset" in text
    # A regra vale para TODO QML do desktop (secao 120): nada de importar o
    # core direto nem falar HTTP. GradePanel entrou na mesma checagem.
    for name in ("Inspector.qml", "GradePanel.qml", "Main.qml"):
        body = (REPO_ROOT / "desktop" / "qml" / name).read_text(encoding="utf-8")
        for banned in ("backend", "XMLHttpRequest", "fetch("):
            assert banned not in body, f"{name} viola a regra: {banned}"
    main = (REPO_ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert "Inspector" in main and "audioController" in main
    # O Inspector recebe o painel de cor e o de sobreposicao (Ondas 6/7).
    assert "GradePanel" in text and "overlayFields" in text
