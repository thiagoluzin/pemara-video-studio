"""Actual Multicam owns transport, encoded paths, sync and hidden playback."""
import pytest
from PySide6.QtCore import QUrl,Qt,QObject
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as stage, evaluate,key
from tests.test_media_relink import files as files
from tests.test_media_remove_qml import wait
from editor_core.common import ProjectCreate,ClipCreate

pytestmark=pytest.mark.ffmpeg


def prepare(stage,files,tmp_path,*,special_path=False):
    suite=stage['suite'];pid=suite.create_project(ProjectCreate(name='Multicam',width=320,height=240,fps=10))['projectId']
    ids=[]
    for name in ['original','replacement']:
        ids.append(suite.add_local_file(pid,files[name])['assetId'])
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=ids[0],sourceStart=0,sourceEnd=3))
    assert stage['projectController'].openProject(pid)
    stage['timelineController'].selectClip(suite.get_project(pid)['clips'][0]['clipId'])
    evaluate(stage,'irParaTempo(.5)')
    ctl=stage['multicamController'];assert ctl.createMulticam(ids,'Câmeras','marker',{ids[0]:1,ids[1]:0})
    mp=next(p for p in stage['win'].findChildren(QMediaPlayer) if p.objectName()!='sourceMediaPlayer')
    audio=mp.property('audioOutput');audio.setProperty('volume',0.0);audio.setProperty('muted',True)
    assert audio.property('volume')==0
    evaluate(stage,'abaMonitor=2;contentItem.forceActiveFocus()')
    wait(lambda:mp.property('duration')>0)
    wait(lambda:not stage['mediaController']._backfill_pending)
    return suite,pid,ctl,mp,audio


def test_multicam_hides_by_pausing_its_own_player(stage,files,tmp_path):
    _,_,_,mp,_=prepare(stage,files,tmp_path)
    mp.play();wait(lambda:mp.property('playbackState')==QMediaPlayer.PlayingState)
    evaluate(stage,'abaMonitor=0')
    QTest.qWait(80)
    assert mp.property('playbackState')!=QMediaPlayer.PlayingState


def test_multicam_space_controls_visible_monitor_and_not_program(stage,files,tmp_path):
    suite,pid,_,mp,_=prepare(stage,files,tmp_path)
    settled(stage,0)
    before=suite._project_path(pid).read_bytes();cursor=stage['timelineController'].playhead
    key(stage,Qt.Key_Space)
    wait(lambda:mp.property('playbackState')==QMediaPlayer.PlayingState,seconds=2)
    assert not stage['playerController'].sequencePlaying
    assert stage['timelineController'].playhead==cursor
    key(stage,Qt.Key_K)
    assert suite._project_path(pid).read_bytes()==before


def transport(stage):return stage['multicamController'].transport


def settled(stage,point):
    wait(lambda:not transport(stage).busy and transport(stage).position==pytest.approx(point,abs=.002))


def test_live_angle_switch_preserves_global_time_offset_and_hidden_selection(stage,files,tmp_path):
    suite,pid,ctl,mp,audio=prepare(stage,files,tmp_path)
    settled(stage,0)
    selected=stage['timelineController'].selectedClipId
    before=suite._project_path(pid).read_bytes();cursor=stage['timelineController'].playhead
    assert transport(stage).seek(1.5);settled(stage,1.5)
    key(stage,Qt.Key_L)
    wait(lambda:transport(stage).position>1.65)
    point=transport(stage).position
    key(stage,Qt.Key_2)
    wait(lambda:ctl.activeAngleId==ctl.angles[1]['angleId'])
    try:wait(lambda:not transport(stage).busy and mp.property('playbackState')==QMediaPlayer.PlayingState)
    finally:
        t=transport(stage)
        print('live-state',{'position':t.position,'mode':t._mode,'rate':t._rate,'loading':t._loading,'seeking':t._seeking,'gap':t._gap,'visible':t._visible,'nativeMessage':t._native.message,'nativeBusy':t._native.busy,'nativeMode':t._native._direction,'nativeCue':t._native._cue,'player':mp.property('playbackState'),'source':mp.property('source').toString(),'frame':mp.videoSink().videoFrame().startTime(),'warnings':stage['warnings'],'baseSource':mp.source().toString(),'samePlayer':t._native._player is mp,'spec':t._spec,'controllerSource':ctl.sourceId,'active':ctl.activeAngleId,'qmlUrl':evaluate(stage,'multicamMonitor.arquivoAtivo()')})
    assert transport(stage).position>=point-.06
    assert abs(transport(stage).position-(mp.property('position')/1000+1))<.11
    assert mp.property('audioOutput').property('volume')==0
    evaluate(stage,'abaMonitor=1')
    wait(lambda:not transport(stage).playing and mp.property('playbackState')!=QMediaPlayer.PlayingState)
    position=transport(stage).position
    evaluate(stage,'abaMonitor=0');key(stage,Qt.Key_Space)
    wait(lambda:stage['playerController'].sequencePlaying)
    evaluate(stage,'abaMonitor=2')
    assert not stage['playerController'].sequencePlaying
    QTest.qWait(100)
    assert transport(stage).position==pytest.approx(position,abs=.002)
    assert ctl.activeAngleId==ctl.angles[1]['angleId']
    assert stage['timelineController'].selectedClipId==selected
    assert suite._project_path(pid).read_bytes()==before
    # Program playback intentionally advances its cursor only while visible.
    assert stage['timelineController'].playhead>=cursor
    assert not stage['warnings'],stage['warnings']


def test_multicam_leading_and_trailing_gaps_do_not_display_or_play_other_times(stage,files,tmp_path):
    _,_,ctl,mp,_=prepare(stage,files,tmp_path)
    settled(stage,0)
    ctl.activateAngleIndex(1)
    wait(lambda:not transport(stage).busy)
    assert transport(stage).position==0 and not transport(stage).frameVisible
    assert mp.property('playbackState')!=QMediaPlayer.PlayingState
    assert transport(stage).seek(.9)
    key(stage,Qt.Key_L)
    wait(lambda:transport(stage).frameVisible and transport(stage).position>=1)
    key(stage,Qt.Key_K)
    assert transport(stage).seek(4.8);settled(stage,4.8)
    ctl.activateAngleIndex(0)
    wait(lambda:not transport(stage).busy)
    assert transport(stage).position==pytest.approx(4.8) and not transport(stage).frameVisible
    key(stage,Qt.Key_L)
    wait(lambda:not transport(stage).playing)
    assert transport(stage).position==5
    key(stage,Qt.Key_J)
    wait(lambda:transport(stage).frameVisible and transport(stage).position<4,seconds=3)
    key(stage,Qt.Key_K)
    assert not stage['warnings'],stage['warnings']


def test_multicam_steps_reverse_rates_audio_choice_and_refresh_preserve_context(stage,files,tmp_path):
    suite,pid,ctl,mp,audio=prepare(stage,files,tmp_path)
    settled(stage,0)
    assert evaluate(stage,'multicamMonitor.selectAudio(1)')
    wait(lambda:not transport(stage).busy and mp.property('activeAudioTrack')==1)
    assert transport(stage).seek(1);settled(stage,1)
    key(stage,Qt.Key_Right);settled(stage,1.1)
    assert mp.videoSink().videoFrame().startTime()==1100000
    audio.setProperty('muted',False)
    for rate in [1,2,4]:
        key(stage,Qt.Key_J)
        assert transport(stage).label.startswith('−'+str(rate)+'×')
    wait(lambda:transport(stage).position<1)
    key(stage,Qt.Key_K);wait(lambda:not transport(stage).busy)
    assert mp.property('playbackRate')==1 and not audio.property('muted') and audio.property('volume')==0
    ctl.activateAngleIndex(1);wait(lambda:not transport(stage).busy)
    angle=ctl.activeAngleId;point=transport(stage).position
    ctl.refresh();wait(lambda:not transport(stage).busy)
    assert ctl.activeAngleId==angle and transport(stage).position==pytest.approx(point,abs=.002)
    ctl.activateAngleIndex(0);wait(lambda:not transport(stage).busy)
    assert mp.property('activeAudioTrack')==1
    before=suite._project_path(pid).read_bytes()
    assert evaluate(stage,'executeCommand("playback.end")');settled(stage,5)
    assert evaluate(stage,'executeCommand("playback.start")');settled(stage,0)
    assert suite._project_path(pid).read_bytes()==before
    assert not stage['warnings'],stage['warnings']


@pytest.fixture
def encoded_stage(tmp_path,monkeypatch):
    profile=tmp_path/'São Paulo # 100%';profile.mkdir()
    yield from stage.__wrapped__(profile,monkeypatch)


def test_multicam_encoded_path_decoder_and_offset_frame_step(encoded_stage,files,tmp_path):
    stage=encoded_stage
    _,_,ctl,mp,_=prepare(stage,files,tmp_path)
    settled(stage,0)
    ctl.activateAngleIndex(1);wait(lambda:not transport(stage).busy)
    assert transport(stage).seek(1.5);settled(stage,1.5)
    assert mp.source()==QUrl(stage['mediaController'].sourcePlayableUrl(ctl.angles[1]['assetId'],0))
    assert '# 100%' in mp.source().toLocalFile()
    assert transport(stage).step(1);settled(stage,1.55)
    assert mp.videoSink().videoFrame().startTime()==550000
    assert not stage['warnings'],stage['warnings']


def test_multicam_menu_palette_text_popup_and_remapped_camera_key(stage,files,tmp_path):
    from tests.test_media_library_qml import click
    from PySide6.QtCore import QMetaObject
    suite,pid,ctl,mp,_=prepare(stage,files,tmp_path)
    settled(stage,0)
    original=ctl.activeAngleId
    control=stage['win'].findChild(QObject,'multicamCutDuration')
    control.property('contentItem').forceActiveFocus()
    assert evaluate(stage,'campoDeTextoAtivo')
    key(stage,Qt.Key_2)
    assert ctl.activeAngleId==original
    evaluate(stage,'contentItem.forceActiveFocus()')
    from PySide6.QtCore import Q_ARG
    panel=stage['win'].findChild(QObject,'multicamMonitor')
    audio_control=stage['win'].findChild(QObject,'multicamAudioTrack')
    QMetaObject.invokeMethod(panel,'ensureControlVisible',Q_ARG('QVariant',audio_control))
    QTest.qWait(30)
    click(stage,'multicamAudioTrack')
    assert evaluate(stage,'dialogoAberto')
    key(stage,Qt.Key_2);assert ctl.activeAngleId==original
    key(stage,Qt.Key_Escape)
    commands=stage['projectController'].commands
    assert commands.saveShortcut('multicam.angle_2','Alt+2')
    key(stage,Qt.Key_2);assert ctl.activeAngleId==original
    key(stage,Qt.Key_2,Qt.AltModifier)
    wait(lambda:ctl.activeAngleId==ctl.angles[1]['angleId'] and not transport(stage).busy)
    first=stage['win'].findChild(QObject,'commandMenuItem_multicam.angle_1')
    assert first and first.property('enabled') and not first.property('checked')
    click(stage,'btnMenu')
    click(stage,'commandMenuCategoryItem_Multicam')
    click(stage,'commandMenuItem_multicam.angle_1')
    wait(lambda:ctl.activeAngleId==original and not transport(stage).busy)
    assert first.property('checked')
    key(stage,Qt.Key_P,Qt.ControlModifier | Qt.ShiftModifier)
    wait(lambda:evaluate(stage,'commandPalette.visible'))
    stage['win'].findChild(QObject,'commandSearch').setProperty('text','camera 2')
    key(stage,Qt.Key_Return)
    wait(lambda:ctl.activeAngleId==ctl.angles[1]['angleId'] and not transport(stage).busy)
    before=suite._project_path(pid).read_bytes()
    evaluate(stage,'abaMonitor=0')
    assert not evaluate(stage,'executeCommand("multicam.angle_1")')
    assert ctl.activeAngleId==ctl.angles[1]['angleId'] and suite._project_path(pid).read_bytes()==before
    assert not stage['warnings'],stage['warnings']


def test_multicam_chosen_audio_is_decoded_and_retained_across_monitor_switches(stage,files,tmp_path):
    import numpy as np
    from PySide6.QtMultimedia import QAudioBufferOutput,QAudioFormat
    _,_,ctl,mp,audio=prepare(stage,files,tmp_path)
    settled(stage,0)
    assert evaluate(stage,'multicamMonitor.selectAudio(1)')
    wait(lambda:not transport(stage).busy and mp.property('activeAudioTrack')==1)
    output=QAudioBufferOutput(mp);mp.setAudioBufferOutput(output);buffers=[]
    def receive(buffer):
        if buffer.isValid():
            fmt=buffer.format()
            dtype={QAudioFormat.Int16:'<i2',QAudioFormat.Int32:'<i4',QAudioFormat.Float:'<f4',QAudioFormat.UInt8:'u1'}[fmt.sampleFormat()]
            samples=np.frombuffer(bytes(buffer.constData()),dtype=dtype).reshape(-1,fmt.channelCount())[:,0].copy()
            buffers.append((samples,fmt.sampleRate()))
    output.audioBufferReceived.connect(receive)
    key(stage,Qt.Key_Space)
    wait(lambda:buffers and sum(len(row[0]) for row in buffers)>=buffers[0][1]//2)
    evaluate(stage,'abaMonitor=1')
    wait(lambda:not transport(stage).playing)
    point=transport(stage).position;angle=ctl.activeAngleId
    evaluate(stage,'abaMonitor=0;abaMonitor=2')
    QTest.qWait(80)
    assert transport(stage).position==pytest.approx(point,abs=.002) and ctl.activeAngleId==angle
    assert mp.property('activeAudioTrack')==1
    pcm=np.concatenate([b[0] for b in buffers]);rate=buffers[0][1]
    hz=np.fft.rfftfreq(len(pcm),1/rate)[np.argmax(abs(np.fft.rfft(pcm)))]
    assert abs(hz-660)<5,hz
    assert audio.property('volume')==0
    mp.setAudioBufferOutput(None)
    assert not stage['warnings'],stage['warnings']


def test_multicam_controls_are_accessible_at_minimum_window(stage,files,tmp_path):
    from PySide6.QtCore import QPointF,QMetaObject,Q_ARG
    prepare(stage,files,tmp_path);settled(stage,0)
    stage['win'].resize(1000,720);QTest.qWait(100)
    panel=stage['win'].findChild(QObject,'multicamMonitor')
    geometry={}
    for name in ['multicamSourceChooser','multicamPlayPause','multicamSeek','multicamAudioTrack','multicamAngle_0','multicamCutDuration','multicamApplyCuts']:
        from tests.test_commands_desktop import _visual_item
        obj=_visual_item(stage,name)
        QMetaObject.invokeMethod(panel,'ensureControlVisible',Q_ARG('QVariant',obj))
        QTest.qWait(30)
        point=obj.mapToItem(panel,QPointF())
        geometry[name]=[point.x(),point.y(),obj.width(),obj.height()]
        assert point.x()>=0 and point.x()+obj.width()<=panel.width()+1 and point.y()>=0 and point.y()+obj.height()<=panel.height()+1,(panel.width(),panel.height(),geometry)
    assert not stage['warnings'],stage['warnings']


def test_multicam_shutdown_cancels_queued_load_and_its_own_decoder(stage,files,tmp_path):
    _,_,ctl,mp,_=prepare(stage,files,tmp_path);settled(stage,0)
    ctl.activateAngleIndex(1)
    transport(stage).shutdown()
    QTest.qWait(80)
    assert not transport(stage).busy and not transport(stage).playing
    assert mp.property('source').isEmpty()
    assert not transport(stage)._timer.isActive()
    assert not stage['warnings'],stage['warnings']
