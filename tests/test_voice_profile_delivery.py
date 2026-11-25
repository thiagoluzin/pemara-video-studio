"""Minimal real reference editing/archiving and selected-stream paths; no neural claims."""
import io
import json
from pathlib import Path
import subprocess
import wave

import numpy as np
import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest
from starlette.datastructures import UploadFile

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_suite import EditorSuite, EditorSuiteError, ProjectCreate
from tests.test_commands_desktop import stage as stage


def media(path):
    command=[resolve_ffmpeg(), '-v','error','-y','-f','lavfi','-i','color=black:s=32x32:r=10:d=6',
             '-f','lavfi','-i','sine=frequency=440:duration=6:sample_rate=24000',
             '-f','lavfi','-i',"sine=frequency=880:duration=6:sample_rate=24000,volume=0:enable='lt(t,3)'",
             '-map','0:v','-map','1:a','-map','2:a','-c:v','libx264','-c:a','aac',str(path)]
    subprocess.run(command,check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    return path


def create(suite,path,**options):
    with path.open('rb') as stream:
        return suite.create_voice_profile('Perfil de teste',True,UploadFile(stream,filename=path.name),
            locale='pt-BR',reference_text='Referência de ensaio de arquivo.',reference_text_verified=True,**options)


@pytest.fixture
def core(tmp_path):
    suite=EditorSuite(tmp_path/'studio',ffmpeg=resolve_ffmpeg(),ffprobe=resolve_ffprobe())
    try:yield suite
    finally:shutdown_suite(suite)


def test_profile_edit_conflict_and_archive_preserve_audio_and_assets(core,tmp_path):
    profile=create(core,media(tmp_path/'reference.mp4'),sample_start=3,sample_end=6,audio_stream=1)
    pid=profile['voiceProfileId']
    reference=core._voice_reference(pid)
    before=reference.read_bytes()
    project=core.create_project(ProjectCreate(name='Narrações preservadas'))['projectId']
    asset=core.add_local_file(project,reference)
    edited=core.update_voice_profile(pid,'Nome revisado','Texto revisado.',True,1)
    assert edited['profileRevision']==2 and edited['referenceTextVerified']
    metadata=core._voice_profile_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        core.update_voice_profile(pid,'Outro','Outro texto',True,1)
    assert error.value.code=='VOICE_PROFILE_CONFLICT'
    assert core._voice_profile_path(pid).read_bytes()==metadata
    assert core.archive_voice_profile(pid,2)['archived']
    assert core.list_voice_profiles()==[] and reference.read_bytes()==before
    assert core.asset_path(project,asset['assetId'])[0].is_file()
    with pytest.raises(EditorSuiteError):core._voice_reference(pid)


def test_selected_reference_and_transcript_use_same_interval_and_audio(core,tmp_path,monkeypatch):
    source=media(tmp_path/'dual.mp4')
    profile=create(core,source,sample_start=3,sample_end=6,audio_stream=1)
    assert (profile['referenceStart'],profile['referenceEnd'],profile['sourceAudioStream'])==(3,6,1)
    def inspect(path,**kwargs):
        with wave.open(str(path)) as stream:
            rate=stream.getframerate(); pcm=np.frombuffer(stream.readframes(stream.getnframes()),dtype='<i2')
        assert abs(len(pcm)/rate-3)<.06
        dominant=np.argmax(abs(np.fft.rfft(pcm)))*rate/len(pcm)
        assert abs(dominant-880)<3
        return {'text':'Texto do trecho selecionado.'}
    inspect(core._voice_reference(profile['voiceProfileId']))
    monkeypatch.setattr(core,'transcribe_short_audio',inspect)
    assert core.transcribe_voice_reference(source,sample_start=3,sample_end=6,audio_stream=1)['text']


def test_silence_and_invalid_ranges_do_not_publish_profile(core,tmp_path):
    source=media(tmp_path/'source.mp4')
    with pytest.raises(EditorSuiteError):create(core,source,sample_start=0,sample_end=3,audio_stream=1)
    with pytest.raises(EditorSuiteError):create(core,source,sample_start=5,sample_end=8)
    with pytest.raises(EditorSuiteError):create(core,source,sample_start=None)
    assert core.list_voice_profiles()==[] and list(core.voices_root.glob('*/profile.json'))==[]


def test_profile_controls_work_through_qml_slots_without_native_input(stage,tmp_path):
    suite=stage['suite']; ctl=stage['voiceController']
    profile=create(suite,media(tmp_path/'sample.mp4'))
    ctl.refresh()
    for _ in range(1000):
        if not ctl.busy:break
        QTest.qWait(20)
    assert not ctl.busy
    panel=stage['win'].findChild(QObject,'voicePanel')
    assert panel
    name=stage['win'].findChild(QObject,'voiceSelectedProfileName')
    assert name
    name.setProperty('text','Perfil editado pela interface')
    button=stage['win'].findChild(QObject,'voiceUpdateProfile')
    assert button and button.property('enabled')
    button.clicked.emit()
    for _ in range(1000):
        if not ctl.busy:break
        QTest.qWait(20)
    assert suite.list_voice_profiles()[0]['name']=='Perfil editado pela interface'
    archive=stage['win'].findChild(QObject,'voiceArchiveProfile')
    assert archive and archive.property('enabled')
    archive.clicked.emit()
    dialog=stage['win'].findChild(QObject,'voiceArchiveProfileDialog')
    assert dialog and dialog.property('profileId')==profile['voiceProfileId']
    dialog.accepted.emit()
    for _ in range(1000):
        if not ctl.busy:break
        QTest.qWait(20)
    assert not ctl.busy and suite.list_voice_profiles()==[]
    assert not [w for w in stage['warnings'] if 'VoicePanel' in w]
