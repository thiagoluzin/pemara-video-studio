"""Three loaded monitors retain independent selections, clocks and audio."""
import pytest
from PySide6.QtCore import QObject,Qt
from tests.test_multicam_monitor_qml import stage as stage,files as files,prepare,settled,transport
from tests.test_commands_desktop import evaluate,key
from tests.test_media_remove_qml import wait
pytestmark=pytest.mark.ffmpeg


def test_three_loaded_monitors_keep_source_marks_camera_audio_and_timeline_selection(stage,files,tmp_path):
    suite,pid,ctl,mp,_=prepare(stage,files,tmp_path);settled(stage,0)
    before=suite._project_path(pid).read_bytes();selected=stage['timelineController'].selectedClipId
    ctl.activateAngleIndex(1);wait(lambda:not transport(stage).busy)
    assert transport(stage).seek(1.5);settled(stage,1.5)
    camera=ctl.activeAngleId
    evaluate(stage,'abaMonitor=1;sourceMonitor.openAsset("'+ctl.angles[0]['assetId']+'")')
    wait(lambda:evaluate(stage,'sourceMonitor.canTransport'))
    assert evaluate(stage,'sourceMonitor.selectAudio(1)')
    evaluate(stage,'sourceMonitor.irPara(1.1)')
    source_transport=stage['mediaController'].sourceTransport
    wait(lambda:source_transport.frameReady and source_transport.position==pytest.approx(1.1))
    evaluate(stage,'sourceMonitor.sourceIn=.5;sourceMonitor.sourceOut=2')
    source=stage['win'].findChild(QObject,'sourceMonitor')
    raw=stage['win'].findChild(QObject,'sourceMediaPlayer')
    wait(lambda:raw.property('activeAudioTrack')==1)
    evaluate(stage,'abaMonitor=0;irParaTempo(.7);abaMonitor=2')
    assert transport(stage).position==pytest.approx(1.5) and ctl.activeAngleId==camera
    assert mp.property('activeAudioTrack')==0
    key(stage,Qt.Key_L)
    wait(lambda:transport(stage).position>1.65)
    key(stage,Qt.Key_K);wait(lambda:not transport(stage).busy)
    multi_position=transport(stage).position
    evaluate(stage,'abaMonitor=1')
    assert source_transport.position==pytest.approx(1.1)
    assert (source.property('sourceIn'),source.property('sourceOut'))==(.5,2)
    assert raw.property('activeAudioTrack')==1 and not raw.property('playing')
    assert stage['timelineController'].playhead==pytest.approx(.7)
    assert stage['timelineController'].selectedClipId==selected and selected
    evaluate(stage,'abaMonitor=2')
    assert transport(stage).position==pytest.approx(multi_position,abs=.002)
    assert ctl.activeAngleId==camera and mp.property('activeAudioTrack')==0 and not transport(stage).playing
    assert not stage['playerController'].sequencePlaying
    assert suite._project_path(pid).read_bytes()==before
    for player in [mp,raw]:assert player.property('audioOutput').property('volume')==0
    assert not stage['warnings'],stage['warnings']
