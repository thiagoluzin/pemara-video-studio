"""Actual Source decoder owns J/K/L, sampled frame navigation and monitor state."""
import pytest
from PySide6.QtCore import Qt, QObject
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from tests.test_source_assembly_qml import stage as stage, files as files, open_source
from tests.test_commands_desktop import evaluate, key
from tests.test_media_remove_qml import wait

pytestmark=pytest.mark.ffmpeg


def prepare(stage,files,tmp_path):
    pid,_,_,source,mp=open_source(stage,files,tmp_path)
    transport=stage['mediaController'].sourceTransport
    audio=mp.property('audioOutput')
    assert audio.property('volume')==0
    evaluate(stage,'irParaTempo(2); sourceMonitor.irPara(1)')
    wait(lambda:transport.frameReady and transport.position==pytest.approx(1))
    QTest.qWait(120)
    return pid,source,mp,transport,audio


@pytest.mark.parametrize('direction',[-1,1])
def test_source_jkl_rates_pause_and_hidden_timeline_are_independent(stage,files,tmp_path,direction):
    pid,source,mp,transport,audio=prepare(stage,files,tmp_path)
    before=stage['suite']._project_path(pid).read_bytes()
    marks=(source.property('sourceIn'),source.property('sourceOut'))
    audio.setProperty('muted',False)  # Output volume remains zero; test real mute restoration.
    for rate in [1,2,4]:
        key(stage,Qt.Key_J if direction<0 else Qt.Key_L)
        assert transport.label.startswith(('−' if direction<0 else '')+str(rate)+'×')
        if direction<0:
            assert audio.property('muted')
        else:assert mp.property('playbackRate')==rate
    wait(lambda:transport.position < .95 if direction<0 else transport.position>1.05)
    key(stage,Qt.Key_K)
    wait(lambda:not transport.busy)
    assert not transport.playing and transport.label==''
    assert mp.property('playbackRate')==1 and not audio.property('muted')
    assert stage['timelineController'].playhead==2
    assert not stage['playerController'].sequencePlaying
    assert stage['suite']._project_path(pid).read_bytes()==before
    assert (source.property('sourceIn'),source.property('sourceOut'))==marks
    assert audio.property('volume')==0
    assert not stage['warnings'],stage['warnings']


def test_source_frame_steps_use_observed_pts_and_keep_marks(stage,files,tmp_path):
    pid,source,mp,transport,_=prepare(stage,files,tmp_path)
    before=stage['suite']._project_path(pid).read_bytes()
    received=[]
    transport.frameConfirmed.connect(received.append)
    assert evaluate(stage,'executeCommand("playback.next_frame")')
    wait(lambda:not transport.busy and bool(received))
    assert transport.position==pytest.approx(1.1)
    assert received[-1]['ptsUs']==1100000
    assert evaluate(stage,'sourceMonitor.marcarIn()')
    assert evaluate(stage,'executeCommand("playback.next_ten")')
    wait(lambda:not transport.busy and transport.position>2)
    assert transport.position==pytest.approx(2.1)
    assert evaluate(stage,'sourceMonitor.marcarOut()')
    assert (source.property('sourceIn'),source.property('sourceOut'))==pytest.approx((1.1,2.1))
    assert evaluate(stage,'executeCommand("playback.previous_frame")')
    wait(lambda:not transport.busy and transport.position<2.1)
    assert transport.position==pytest.approx(2)
    assert stage['timelineController'].playhead==2
    assert stage['suite']._project_path(pid).read_bytes()==before
    assert not stage['warnings'],stage['warnings']


def test_source_shuttle_and_switch_pause_restore_source_state(stage,files,tmp_path):
    pid,source,mp,transport,audio=prepare(stage,files,tmp_path)
    evaluate(stage,'sourceMonitor.sourceIn=.5; sourceMonitor.sourceOut=2.5')
    key(stage,Qt.Key_J,Qt.ShiftModifier)
    assert transport.label.startswith('−2×')
    wait(lambda:transport.position<.95)
    evaluate(stage,'abaMonitor=0; contentItem.forceActiveFocus()')
    wait(lambda:not transport.playing)
    position=transport.position
    assert mp.property('playbackRate')==1 and audio.property('muted')
    evaluate(stage,'abaMonitor=1')
    QTest.qWait(100)
    assert transport.position==pytest.approx(position,abs=.002)
    assert (source.property('sourceIn'),source.property('sourceOut'))==(.5,2.5)
    assert stage['timelineController'].playhead==2
    key(stage,Qt.Key_L,Qt.ShiftModifier)
    assert transport.label.startswith('2×')
    key(stage,Qt.Key_K)
    assert not stage['warnings'],stage['warnings']



def test_source_vfr_steps_follow_observed_samples_instead_of_nominal_fps(stage,files,tmp_path):
    import subprocess
    from app.bootstrap import resolve_ffmpeg
    from editor_core.common import ProjectCreate
    suite=stage['suite']
    pid=suite.create_project(ProjectCreate(name='VFR',width=320,height=240,fps=30))['projectId']
    assert stage['projectController'].openProject(pid)
    path=tmp_path/'vfr.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=10:d=1',
        '-vf',"select='eq(n,0)+eq(n,1)+eq(n,3)+eq(n,7)'",'-fps_mode','vfr','-c:v','ffv1',str(path)],
        check=True,capture_output=True,timeout=20)
    asset=suite.add_local_file(pid,path)
    stage['mediaController'].refresh()
    evaluate(stage,'abaMonitor=1; sourceMonitor.openAsset("'+asset['assetId']+'")')
    wait(lambda:evaluate(stage,'sourceMonitor.canTransport'))
    transport=stage['mediaController'].sourceTransport
    wait(lambda:not stage['mediaController']._backfill_pending)
    before=suite._project_path(pid).read_bytes()
    evaluate(stage,'sourceMonitor.irPara(.15)')
    wait(lambda:transport.frameReady and transport.position==pytest.approx(.1))
    assert evaluate(stage,'executeCommand("playback.next_frame")')
    wait(lambda:transport.frameReady and transport.position==pytest.approx(.3))
    assert evaluate(stage,'executeCommand("playback.next_ten")')
    wait(lambda:transport.frameReady and transport.position==pytest.approx(.7))
    assert evaluate(stage,'executeCommand("playback.previous_ten")')
    wait(lambda:transport.frameReady and transport.position==0)
    assert suite._project_path(pid).read_bytes()==before
    assert not stage['warnings'],stage['warnings']


def test_audio_source_frame_grid_does_not_accumulate_millisecond_rounding(stage,files,tmp_path):
    pid,_,mp,transport,audio=prepare(stage,files,tmp_path)
    import subprocess
    from app.bootstrap import resolve_ffmpeg
    audio_path=tmp_path/'audio.wav'
    subprocess.run([resolve_ffmpeg(),'-v','error','-i',str(files['audio']),'-c:a','pcm_s16le',str(audio_path)],check=True,capture_output=True,timeout=20)
    asset=stage['suite'].add_local_file(pid,audio_path)
    stage['mediaController'].refresh()
    evaluate(stage,'sourceMonitor.openAsset("'+asset['assetId']+'")')
    wait(lambda:evaluate(stage,'sourceMonitor.canTransport'))
    evaluate(stage,'sourceMonitor.irPara(1)')
    before=stage['suite']._project_path(pid).read_bytes()
    for _ in range(int(stage['timelineController'].fps)):
        assert evaluate(stage,'executeCommand("playback.next_frame")')
    assert transport.position==pytest.approx(2,abs=1e-9)
    assert stage['timelineController'].playhead==2
    assert audio.property('volume')==0 and not transport.playing
    assert stage['suite']._project_path(pid).read_bytes()==before
    assert not stage['warnings'],stage['warnings']


def test_repeated_source_seek_and_return_after_playback_confirm_the_actual_sink(stage,files,tmp_path):
    _,_,mp,transport,_=prepare(stage,files,tmp_path)
    for _ in range(2):
        evaluate(stage,'sourceMonitor.irPara(1)')
        wait(lambda:transport.frameReady and transport.position==pytest.approx(1))
    key(stage,Qt.Key_L)
    wait(lambda:transport.position>1.2)
    key(stage,Qt.Key_K)
    evaluate(stage,'sourceMonitor.irPara(1)')
    wait(lambda:transport.frameReady and transport.position==pytest.approx(1))
    assert mp.videoSink().videoFrame().startTime()==1000000
    assert not stage['warnings'],stage['warnings']
