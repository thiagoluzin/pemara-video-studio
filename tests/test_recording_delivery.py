"""PCM/recovery and QML publication without opening a microphone or playing sound."""
import array
import json
import struct
import time
import wave

from PySide6.QtCore import QObject
from PySide6.QtMultimedia import QAudioFormat
from PySide6.QtTest import QTest

from editor_suite import ProjectCreate
from desktop.controllers.recording_controller import pcm16,repair_recording_header
from tests.test_commands_desktop import stage as stage


def test_pcm_formats_and_crash_header_repair_keep_data(tmp_path):
    samples=array.array('f',[0,.5,-.5,float('nan'),2,-2]).tobytes()
    converted,peak=pcm16(samples,QAudioFormat.SampleFormat.Float)
    assert list(array.array('h',converted))==[0,16384,-16384,0,32767,-32767] and .99<peak<=1
    assert pcm16(bytes([0,128,255]),QAudioFormat.SampleFormat.UInt8)[0]==array.array('h',[-32768,0,32512]).tobytes()
    assert pcm16(array.array('i',[0,2147483647,-2147483648]).tobytes(),QAudioFormat.SampleFormat.Int32)[0]==array.array('h',[0,32767,-32768]).tobytes()
    path=tmp_path/'partial.wav'
    with wave.open(str(path),'wb') as file:
        file.setnchannels(2);file.setsampwidth(2);file.setframerate(48000);file.writeframes(converted)
    payload=path.read_bytes()[44:]
    with path.open('r+b') as file:file.seek(40);file.write(struct.pack('<I',0))
    assert repair_recording_header(path,48000,2)==3
    assert path.read_bytes()[44:]==payload and path.with_suffix('.header-before-repair.bin').exists()
    with wave.open(str(path)) as file:assert file.getnframes()==3


def test_recording_recovery_qml_adds_once_at_captured_position_and_undo(stage):
    suite=stage['suite'];voice=stage['voiceController'];timeline=stage['timelineController'];recorder=voice.recording
    assert recorder._source is None and recorder._sink is None
    assert not recorder.startRecording('missing',0,0,0,False,0),'No project must prevent device activation'
    pid=suite.create_project(ProjectCreate(name='Recuperação de tomada'))['projectId']
    assert stage['projectController'].openProject(pid)
    path=recorder._work/'delivery-take.wav'
    assert not path.exists()
    with wave.open(str(path),'wb') as file:
        file.setnchannels(1);file.setsampwidth(2);file.setframerate(44100)
        file.writeframes(array.array('h',[100,-100]*11025).tobytes())
    with path.open('r+b') as file:file.seek(40);file.write(struct.pack('<I',0))
    metadata={'path':str(path),'sampleRate':44100,'channels':1,'frames':0,'projectId':pid,
              'timelineStart':3.25,'alignmentMs':0,'canceled':False,'deviceName':'Synthetic PCM fixture; no device opened'}
    path.with_suffix('.json').write_text(json.dumps(metadata),encoding='utf-8')
    button=stage['win'].findChild(QObject,'recordingRecover')
    assert button and button.property('enabled');button.clicked.emit()
    deadline=time.monotonic()+30
    while recorder.busy and time.monotonic()<deadline:QTest.qWait(20)
    assert not recorder.busy,recorder.message
    project=suite.get_project(pid)
    assert len(project['clips'])==1 and project['clips'][0]['timelineStart']==3.25
    assert project['assets'][0]['source']=='voice-recording'
    assert project['assets'][0]['recording']['frames']==22050
    assert recorder.recoverRecordings()==0 and len(suite.get_project(pid)['assets'])==1
    assert timeline.undoLast()['ok'] and not suite.get_project(pid)['clips']
    assert timeline.redoLast()['ok'] and len(suite.get_project(pid)['clips'])==1
    assert recorder._source is None and recorder._sink is None
    assert not [w for w in stage['warnings'] if 'RecordingPanel' in w or 'VoicePanel' in w]
