"""Real tones prove that Inspector processing retains the chosen language/stream."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest

from app.bootstrap import resolve_ffmpeg
from editor_suite import ClipCreate, ProjectCreate
from tests.test_commands_desktop import stage as shared_stage

stage = shared_stage


def prepare(stage, tmp_path, ordinal):
    ff=resolve_ffmpeg()
    source=tmp_path/'dois áudios.mkv'
    subprocess.run([ff,'-v','error','-y','-f','lavfi','-i','sine=frequency=440:duration=2',
        '-f','lavfi','-i','sine=frequency=880:duration=2','-f','lavfi','-i','color=black:s=64x64:r=5:d=2',
        '-map','2:v','-map','0:a','-map','1:a','-c:v','libx264',
        '-ac:a:0','1','-ac:a:1','2','-c:a','pcm_s16le',str(source)],check=True,timeout=30)
    s=stage['suite']
    pid=s.create_project(ProjectCreate(name='Idioma do processamento'))['projectId']
    aid=s.add_local_file(pid,source)['assetId']
    result=s.add_clip(pid,ClipCreate(expectedRevision=s.get_project(pid)['revision'],track='music',
        assetId=aid,mediaComponent='audio',sourceStart=.5,sourceEnd=1.5,volume=.25,audioStream=ordinal))
    cid=result['clips'][0]['clipId']
    assert stage['projectController'].openProject(pid)
    stage['timelineController'].selectClip(cid)
    QTest.qWait(30)
    return s,pid,aid,cid,ff


@pytest.mark.parametrize('ordinal,expected_hz', [(0,440),(1,880)])
def test_inspector_processes_selected_stream_not_default(stage,tmp_path,ordinal,expected_hz):
    s,pid,aid,cid,ff=prepare(stage,tmp_path,ordinal)
    button=next(obj for obj in stage['win'].findChildren(QObject)
        if obj.property('text')=='Normalizar')
    assert button.property('enabled')
    completed=[]
    stage['audioController'].processFinished.connect(completed.append)
    button.clicked.emit()
    for _ in range(1500):
        if completed:
            break
        QTest.qWait(20)
    assert completed==[True]
    variant=next(a for a in s.get_project(pid)['assets'] if a.get('sourceAssetId')==aid)
    path=s.asset_path(pid,variant['assetId'])[0]
    raw=subprocess.run([ff,'-v','error','-i',str(path),'-ac','1','-ar','48000','-f','f32le','pipe:1'],
        capture_output=True,check=True,timeout=30).stdout
    pcm=np.frombuffer(raw,dtype='<f4')[24000:72000]
    actual=np.abs(np.fft.rfft(pcm)).argmax()*48000/len(pcm)
    assert abs(actual-expected_hz)<2, (ordinal,actual,expected_hz)
    assert variant['sourceAudioStream']==ordinal
    old=next(c for c in s.get_project(pid)['clips'] if c['clipId']==cid)
    use=stage['win'].findChild(QObject,'useLatestAudioVariant')
    assert use and use.property('enabled'), 'Processamento precisa atualizar a biblioteca do inspetor'
    revision=s.get_project(pid)['revision']
    use.clicked.emit()
    QTest.qWait(30)
    assert s.get_project(pid)['revision']==revision+1
    new=next(c for c in s.get_project(pid)['clips'] if c['clipId']==cid)
    assert new=={**old,'assetId':variant['assetId'],'audioStream':0}
    assert stage['timelineController'].undoLast()['ok']
    assert next(c for c in s.get_project(pid)['clips'] if c['clipId']==cid)==old
    assert not stage['warnings']


def test_variant_from_different_stream_cannot_silently_replace_selection(stage,tmp_path):
    s,pid,aid,cid,ff=prepare(stage,tmp_path,1)
    variant=s.process_audio(pid,aid,[{'op':'normalize'}])
    path=s.projects_root/pid/'project.json'
    before=path.read_bytes()
    assert not stage['audioController'].swapClipSource(pid,cid,variant['assetId'])
    assert path.read_bytes()==before
    assert not stage['timelineController'].canUndo()


@pytest.mark.parametrize('invalid', [2, True])
def test_invalid_selected_stream_does_not_create_variant(stage,tmp_path,invalid):
    from editor_suite import EditorSuiteError
    s,pid,aid,cid,ff=prepare(stage,tmp_path,0)
    path=s.projects_root/pid/'project.json'
    before=path.read_bytes()
    files=set((path.parent/'media').iterdir())
    with pytest.raises(EditorSuiteError) as error:
        s.process_audio(pid,aid,[{'op':'normalize'}],audio_stream=invalid)
    assert error.value.code=='INVALID_AUDIO_STREAM'
    assert path.read_bytes()==before
    assert set((path.parent/'media').iterdir())==files
