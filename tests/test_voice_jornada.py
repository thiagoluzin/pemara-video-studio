"""Jornada real da aba Voz com SAPI e FFmpeg, fora do loop rapido."""
from pathlib import Path
import pytest
from PySide6.QtCore import QObject, QMetaObject, QUrl
from PySide6.QtTest import QTest
from test_voice_desktop import stage as voice_stage, open_voice, wait_for
from test_commands_desktop import project

@pytest.fixture()
def stage(tmp_path, monkeypatch):
    yield from voice_stage.__wrapped__(tmp_path, monkeypatch)

@pytest.mark.ffmpeg
def test_jornada_voz_windows_qml_ffprobe_perfil_timeline_undo_redo(stage, tmp_path):
    """SAPI real -> WAV -> perfil por file URL -> timeline, sem mock do motor."""
    project(stage)
    open_voice(stage)
    ctl = stage["voiceController"]
    if not ctl.systemVoices:
        pytest.skip("Nenhuma voz SAPI pt-BR selecionável neste contexto; jornada de síntese não validada")
    text = stage["win"].findChild(QObject, "voiceScript")
    text.setProperty("text", "Olá. Esta é uma narração em português brasileiro. A música começou no fim da tarde.")
    button = stage["win"].findChild(QObject, "voiceGenerateSystem")
    assert button.property("enabled")
    before = len(stage["suite"].get_project(ctl.projectId)["clips"])
    QMetaObject.invokeMethod(button, "clicked")
    wait_for(lambda: not ctl.busy and bool(ctl.resultAssetId), 45000)
    path, _ = stage["suite"].asset_path(ctl.projectId, ctl.resultAssetId)
    probe = stage["suite"]._probe(path)
    assert probe["hasAudio"] and probe["duration"] > 3
    assert len(stage["suite"].get_project(ctl.projectId)["clips"]) == before
    # A importacao passa pelo slot declarado, com a mesma file URL do dialogo.
    stage["win"].findChild(QObject, "voicePanel").setProperty(
        "referenceUrl", QUrl.fromLocalFile(str(path)).toString()
    )
    stage["win"].findChild(QObject, "voiceProfileName").setProperty("text", "Minha referência PT-BR")
    stage["win"].findChild(QObject, "voiceConsent").setProperty("checked", True)
    save = stage["win"].findChild(QObject, "voiceSaveProfile")
    assert save.property("enabled")
    QMetaObject.invokeMethod(save, "clicked")
    wait_for(lambda: not ctl.busy)
    assert len(ctl.profiles) == 1
    assert ctl.profiles[0]["locale"] == "pt-BR"
    assert ctl.profiles[0]["consentConfirmed"] is True
    add = stage["win"].findChild(QObject, "voiceAddToTimeline")
    assert add.property("enabled")
    QMetaObject.invokeMethod(add, "clicked")
    tl = stage["timelineController"]
    assert len(stage["suite"].get_project(ctl.projectId)["clips"]) == before + 1
    assert tl.undoLast().get("ok")
    assert len(stage["suite"].get_project(ctl.projectId)["clips"]) == before
    assert tl.redoLast().get("ok")
    assert len(stage["suite"].get_project(ctl.projectId)["clips"]) == before + 1
    # Captura da janela realmente carregada, para inspecao visual. Fica no
    # temporario do teste: um recibo antigo em artifacts/voice nao e
    # sobrescrito por uma rodada nova.
    output = tmp_path / "voice-jornada"
    output.mkdir(parents=True, exist_ok=True)
    stage["win"].setProperty("width", 1500)
    QTest.qWait(150)
    assert stage["win"].grabWindow().save(str(output / "aba-voz.png"))
    assert not [w for w in stage["warnings"] if "VoicePanel" in w or "voiceController" in w]
