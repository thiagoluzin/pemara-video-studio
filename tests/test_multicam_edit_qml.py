"""Real multicam settings, async source creation and atomic application in QML."""
import pytest
from PySide6.QtCore import QObject,Qt
from tests.test_multicam_monitor_qml import stage as stage, files as files,prepare,settled,transport
from tests.test_commands_desktop import evaluate,key,_visual_item
from tests.test_media_library_qml import click,choose
from tests.test_media_remove_qml import wait
pytestmark=pytest.mark.ffmpeg


def test_settings_master_audio_cursor_apply_and_undo_redo_in_the_window(stage,files,tmp_path):
    from PySide6.QtCore import QMetaObject,Q_ARG
    suite,pid,ctl,mp,_=prepare(stage,files,tmp_path);settled(stage,0)
    before=suite.get_project(pid)['clips'];original=ctl.currentSource
    evaluate(stage,'multicamMonitor.transport.pause()')
    panel=stage['win'].findChild(QObject,'multicamMonitor')
    button=stage['win'].findChild(QObject,'multicamSettings')
    QMetaObject.invokeMethod(panel,'ensureControlVisible',Q_ARG('QVariant',button))
    click(stage,'multicamSettings')
    wait(lambda:stage['win'].findChild(QObject,'multicamAudioMode').isVisible())
    assert evaluate(stage,'dialogoAberto')
    choose(stage,'multicamAudioMode',1)
    choose(stage,'multicamMasterStream',1)
    click(stage,'multicamSettingsSave')
    wait(lambda:ctl.currentSource.get('audioMode')=='master' and not evaluate(stage,'dialogoAberto'))
    assert ctl.currentSource['masterAudioStream']==1
    assert stage['timelineController'].historyIndex==1
    assert transport(stage).seek(1);settled(stage,1)
    assert ctl.recordCut(1.2);settled(stage,2.2)
    ctl.activateAngleIndex(1);wait(lambda:not transport(stage).busy)
    assert ctl.recordCut(1.2);wait(lambda:not transport(stage).busy)
    assert [(c['start'],c['duration']) for c in ctl.cuts]==[(1,1.2),(2.2,1.2)]
    apply=stage['win'].findChild(QObject,'multicamApplyCuts')
    QMetaObject.invokeMethod(panel,'ensureControlVisible',Q_ARG('QVariant',apply))
    click(stage,'multicamApplyCuts')
    wait(lambda:not ctl.cuts)
    result=suite.get_project(pid)['clips'];created=[c for c in result if c.get('multicamId')]
    videos=sorted([c for c in created if c['track']=='video'],key=lambda c:c['timelineStart'])
    audios=[c for c in created if c.get('multicamRole')=='masterAudio']
    assert len(videos)==2 and len(audios)==1
    assert [c['timelineStart'] for c in videos]==[.5,1.7]
    assert all(not c['audioLinked'] for c in videos)
    assert audios[0]['audioStream']==1 and audios[0]['timelineStart']==.5
    timeline=stage['timelineController'];assert timeline.historyIndex==2
    assert timeline.undoLast()['ok'];assert suite.get_project(pid)['clips']==before
    assert timeline.redoLast()['ok'];assert suite.get_project(pid)['clips']==result
    assert timeline.undoLast()['ok'] and timeline.undoLast()['ok']
    assert ctl.currentSource==original
    assert not stage['warnings'],stage['warnings']


def test_create_dialog_selects_real_cameras_and_uses_timecode_on_a_worker(stage,files,tmp_path):
    from PySide6.QtCore import QMetaObject,Q_ARG
    _,_,ctl,_,_=prepare(stage,files,tmp_path);settled(stage,0)
    panel=stage['win'].findChild(QObject,'multicamMonitor');button=stage['win'].findChild(QObject,'multicamCreate')
    QMetaObject.invokeMethod(panel,'ensureControlVisible',Q_ARG('QVariant',button))
    click(stage,'multicamCreate')
    choose(stage,'multicamCreateSync',3)
    click(stage,'multicamCreateCamera_0');click(stage,'multicamCreateCamera_1')
    _visual_item(stage,'multicamCreatePoint_0').setProperty('text','3600')
    _visual_item(stage,'multicamCreatePoint_1').setProperty('text','3599')
    click(stage,'multicamCreateSubmit')
    wait(lambda:not ctl.busy and ctl.currentSource.get('sync')=='timecode')
    assert [a['offset'] for a in ctl.angles]==[1,0]
    assert not evaluate(stage,'dialogoAberto')
    assert not stage['warnings'],stage['warnings']


def test_audio_creation_can_cancel_without_holding_editor_lock_or_writing(stage,files,tmp_path,monkeypatch):
    import threading
    from editor_core.common import EditorSuiteError
    from PySide6.QtCore import QTimer
    suite,pid,ctl,_,_=prepare(stage,files,tmp_path);settled(stage,0)
    before=suite._project_path(pid).read_bytes();started=threading.Event();beats=[]
    def controlled(project_id,assets,spec,cancelled=None):
        started.set()
        assert cancelled.wait(3)
        raise EditorSuiteError('CANCELLED','Sincronização cancelada.')
    monkeypatch.setattr(suite,'_multicam_audio_points',controlled)
    timer=QTimer();timer.setInterval(10);timer.timeout.connect(lambda:beats.append(True));timer.start()
    assert ctl.createMulticamAsync([a['assetId'] for a in ctl.angles],'Cancelada','audio',{})
    wait(started.is_set)
    assert suite.lock.acquire(blocking=False)
    suite.lock.release()
    wait(lambda:len(beats)>=2)
    ctl.cancelCreation()
    wait(lambda:not ctl.busy)
    wait(lambda:not ctl._creation_thread.is_alive())
    timer.stop()
    assert suite._project_path(pid).read_bytes()==before
    assert 'CANCELLED' in ctl.lastError
    assert not stage['warnings'],stage['warnings']


def test_closing_editor_cancels_creation_and_ignores_queued_callbacks(stage,files,tmp_path,monkeypatch):
    import threading
    from editor_core.common import EditorSuiteError
    from PySide6.QtTest import QTest
    suite,pid,ctl,_,_=prepare(stage,files,tmp_path);settled(stage,0)
    before=suite._project_path(pid).read_bytes();started=threading.Event()
    def controlled(project_id,assets,spec,cancelled=None):
        started.set();assert cancelled.wait(3)
        raise EditorSuiteError('CANCELLED','Sincronização cancelada.')
    monkeypatch.setattr(suite,'_multicam_audio_points',controlled)
    assert ctl.createMulticamAsync([a['assetId'] for a in ctl.angles],'Encerrar','audio',{})
    wait(started.is_set);ctl.shutdown();QTest.qWait(80)
    assert not ctl.busy and not ctl._creation_thread.is_alive()
    assert not ctl.createMulticamAsync([a['assetId'] for a in ctl.angles],'Não iniciar','audio',{})
    assert suite._project_path(pid).read_bytes()==before
    assert not stage['warnings'],stage['warnings']
