"""Aba Voz real: PT-BR, operacoes locais, troca de projeto e undo/redo."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QMetaObject, QUrl
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtTest import QTest

from test_commands_desktop import stage as commands_stage, evaluate, project


@pytest.fixture()
def stage(tmp_path, monkeypatch):
    app = QGuiApplication.instance() or QGuiApplication([])
    # O plugin offscreen do Windows nao descobre as fontes do sistema.
    font_path = Path("C:/Windows/Fonts/segoeui.ttf")
    if font_path.is_file():
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            app.setFont(QFont(families[0], 10))
    yield from commands_stage.__wrapped__(tmp_path, monkeypatch)


def wait_for(predicate, timeout_ms=15000):
    for _ in range(timeout_ms // 20):
        if predicate():
            return
        QTest.qWait(20)
    assert predicate(), "A operacao da aba Voz nao terminou"


def open_voice(stage):
    tab = stage["win"].findChild(QObject, "voiceTab")
    assert tab is not None
    QMetaObject.invokeMethod(tab, "clicked")
    assert stage["win"].property("abaFerramentas") == 8
    wait_for(lambda: not stage["voiceController"].busy)


def test_aba_voz_abre_e_bloqueia_geracao_sem_projeto(stage, tmp_path, monkeypatch):
    # This case explicitly exercises an absent engine, even on a configured PC.
    monkeypatch.setenv("PVS_OMNIVOICE_CONFIG", str(tmp_path / "runtime-ausente.json"))
    open_voice(stage)
    button = stage["win"].findChild(QObject, "voiceGenerateSystem")
    assert not button.property("enabled")
    assert not stage["voiceController"].cloneReady
    assert stage["win"].findChild(QObject, "voicePanel").property("visible")
    errors = [w for w in stage["warnings"] if "VoicePanel" in w or "voiceController" in w]
    assert not errors, errors


def test_voz_recusa_voz_estrangeira_e_referencia_sem_confirmacao(stage, tmp_path):
    project(stage)
    open_voice(stage)
    ctl = stage["voiceController"]
    assert not ctl.generateSystem("Teste brasileiro.", "Microsoft Zira Desktop")
    sample = tmp_path / "amostra.wav"
    sample.write_bytes(b"not audio")
    assert not ctl.importProfile(QUrl.fromLocalFile(str(sample)).toString(), "Minha voz", False)
    assert not stage["suite"].list_voice_profiles()


def test_resultado_de_outro_projeto_nao_contamina_projeto_aberto(stage, monkeypatch):
    project(stage)
    ctl = stage["voiceController"]
    ctl._state["systemVoices"] = ["Maria PT-BR"]
    release = threading.Event()
    started = threading.Event()

    def start(pid, spec):
        started.set()
        assert release.wait(5)
        return {"jobId": "job", "status": "running"}

    monkeypatch.setattr(stage["suite"], "_system_voices", lambda **kw: ["Maria PT-BR"])
    monkeypatch.setattr(stage["suite"], "start_voice", start)
    monkeypatch.setattr(stage["suite"], "get_job", lambda jid: {
        "jobId": jid, "status": "completed", "result": {"asset": {"assetId": "antigo"}}
    })
    seen = []
    ctl.assetReady.connect(seen.append)
    assert ctl.generateSystem("Teste.", "Maria PT-BR")
    wait_for(started.is_set)
    ctl.setProjectId("outro")
    release.set()
    wait_for(lambda: not ctl.busy)
    assert ctl.resultAssetId == ""
    assert seen == []


def test_reference_transcription_consumes_public_short_audio_contract_and_updates_qml(stage,tmp_path,monkeypatch):
    open_voice(stage)
    controller=stage['voiceController']
    source=tmp_path/'reference.wav'
    source.write_bytes(b'contract-only-input')
    calls=[]
    def transcribe(path,**options):
        calls.append((path,options,threading.current_thread().name))
        return {'text':'Uma referencia brasileira.','language':'pt','durationSeconds':5,'segmentCount':1,
                'engine':'faster-whisper','model':'small','device':'cpu','computeType':'int8'}
    monkeypatch.setattr(stage['suite'],'transcribe_short_audio',transcribe)
    assert controller.transcribeReference(QUrl.fromLocalFile(str(source)).toString())
    wait_for(lambda:not controller.busy)
    field=stage['win'].findChild(QObject,'voiceReferenceTranscript')
    assert field.property('text')=='Uma referencia brasileira.'
    assert not stage['win'].findChild(QObject,'voiceReferenceVerified').property('checked')
    assert calls[0][0]==source
    assert calls[0][1]=={'language':'pt','max_duration_seconds':30}
    assert calls[0][2].startswith('pvs-voice-')
    assert not stage['warnings']


def test_clone_button_routes_selected_profile_to_neural_engine_without_windows_fallback(stage,monkeypatch):
    project(stage)
    open_voice(stage)
    controller=stage['voiceController']
    controller._state.update(cloneReady=True,profiles=[{'voiceProfileId':'test_profile',
        'name':'Pessoa escolhida','locale':'pt-BR','referenceText':'Texto da referencia.',
        'referenceTextVerified':True}],systemVoices=[])
    controller.stateChanged.emit()
    QTest.qWait(30)
    requests=[]
    def start(pid,spec):
        requests.append((pid,spec.model_dump()))
        return {'jobId':'contract-job','status':'queued'}
    monkeypatch.setattr(stage['suite'],'start_voice',start)
    monkeypatch.setattr(stage['suite'],'get_job',lambda jid:{'jobId':jid,'status':'completed','result':{'asset':{}}})
    script=stage['win'].findChild(QObject,'voiceScript')
    script.setProperty('text','Nova narracao brasileira.')
    QTest.qWait(20)
    button=stage['win'].findChild(QObject,'voiceGenerateClone')
    assert button.property('enabled')
    assert QMetaObject.invokeMethod(button,'clicked')
    wait_for(lambda:not controller.busy)
    assert len(requests)==1
    pid,spec=requests[0]
    assert pid==controller.projectId and spec['engine']=='omnivoice'
    assert spec['voiceProfileId']=='test_profile' and spec['referenceText']=='Texto da referencia.'
    assert spec['referenceTextVerified'] and spec['mode']=='final' and not spec['addToTimeline']
    assert not stage['warnings']


def test_save_wav_button_and_worker_use_current_result_and_preserve_state(stage, tmp_path, monkeypatch):
    project(stage)
    open_voice(stage)
    controller = stage['voiceController']
    button = stage['win'].findChild(QObject, 'voiceSaveWav')
    assert button is not None and not button.property('enabled')
    controller._asset_id = 'completed-narration'
    controller.stateChanged.emit()
    assert button.property('enabled')
    calls, saved = [], []

    def save(pid, aid, path, **options):
        calls.append((pid, aid, path, options, threading.current_thread().name))
        return {'projectId': pid, 'assetId': aid, 'outputPath': path}

    monkeypatch.setattr(stage['suite'], 'save_voice_audio', save)
    controller.narrationSaved.connect(saved.append)
    destination = tmp_path / 'narração com espaços.wav'
    before = stage['suite'].get_project(controller.projectId)
    assert controller.saveNarration(QUrl.fromLocalFile(str(destination)).toString(), True)
    wait_for(lambda: not controller.busy)
    assert calls[0][:2] == (controller.projectId, 'completed-narration')
    assert Path(calls[0][2]) == destination and calls[0][3] == {'overwrite': True}
    assert calls[0][4].startswith('pvs-voice-')
    assert [Path(path) for path in saved] == [destination]
    assert controller.resultAssetId == 'completed-narration'
    assert stage['suite'].get_project(controller.projectId) == before
    assert not stage['warnings']


def test_saving_old_project_cannot_publish_result_in_new_project(stage, tmp_path, monkeypatch):
    project(stage)
    controller = stage['voiceController']
    controller._asset_id = 'old-narration'
    started, release = threading.Event(), threading.Event()

    def save(pid, aid, path, **options):
        started.set()
        assert release.wait(5)
        return {'projectId': pid, 'assetId': aid, 'outputPath': path}

    monkeypatch.setattr(stage['suite'], 'save_voice_audio', save)
    assert controller.saveNarration(str(tmp_path / 'old.wav'), False)
    wait_for(started.is_set)
    controller.setProjectId('different-project')
    release.set()
    wait_for(lambda: not controller.busy)
    assert controller.resultAssetId == ''
    assert 'WAV salva:' not in controller.message
    assert not controller.saveNarration(str(tmp_path / 'new.wav'), False)


