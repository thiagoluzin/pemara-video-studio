"""Focused live take clock, durable queue, context refusal and actual QML flow."""
import json
from copy import deepcopy
import pytest
from PySide6.QtCore import QObject,QMetaObject,Q_ARG,Qt
from PySide6.QtMultimedia import QMediaPlayer
from tests.test_multicam_monitor_qml import stage as stage,files as files,prepare,settled
from tests.test_commands_desktop import evaluate,key,_visual_item
from tests.test_media_library_qml import click
from tests.test_media_remove_qml import wait
from desktop.controllers.multicam_live_take import LiveTake,validate_cuts
from editor_core.common import EditorSuiteError


def angles():
    return [dict(angleId=a,offset=o,inPoint=0,outPoint=5) for a,o in [('a',0),('b',1)]]


def test_live_take_overlays_only_recorded_range_and_uses_frame_boundaries():
    original=[dict(angleId='a',start=0,duration=5,audioStream=1)]
    take=LiveTake(angles(),original,1.2,'a',1)
    take.change(1.8,'b',0)
    result=take.preview(2.55)
    assert [(c['angleId'],c['start'],c['duration']) for c in result]==[
        ('a',0,1.2),('a',1.2,.6),('b',1.8,.75),('a',2.55,2.45)]
    assert original[0]['duration']==5
    assert result[1]['audioStream']==1 and result[2]['audioStream']==0


def test_same_frame_changes_coalesce_and_invalid_camera_keeps_previous_segment():
    take=LiveTake(angles(),[],1.2,'a',1)
    take.change(1.2,'b',0);take.change(1.2,'a',1)
    assert take.preview(1.5)==[dict(angleId='a',start=1.2,duration=.3,audioStream=1)]
    other=LiveTake(angles(),[],.2,'a',0)
    with pytest.raises(ValueError):other.change(.5,'b',0)
    assert other.preview(.8)==[dict(angleId='a',start=.2,duration=.6,audioStream=0)]


def test_pending_edit_rejects_overlap_and_invalid_camera_range():
    with pytest.raises(ValueError):validate_cuts(angles(),[dict(angleId='a',start=0,duration=2),dict(angleId='b',start=1.5,duration=1)])
    with pytest.raises(EditorSuiteError):validate_cuts(angles(),[dict(angleId='b',start=.5,duration=.5)])


def control(stage,name):
    item=_visual_item(stage,name);panel=stage['win'].findChild(QObject,'multicamMonitor')
    QMetaObject.invokeMethod(panel,'ensureControlVisible',Q_ARG('QVariant',item))
    return item


@pytest.mark.ffmpeg
def test_actual_live_buttons_shortcut_pause_edit_recover_and_single_commit(stage,files,tmp_path):
    suite,pid,ctl,mp,audio=prepare(stage,files,tmp_path);settled(stage,0)
    t=ctl.transport
    assert t.seek(1.2);settled(stage,1.2)
    before=suite._project_path(pid).read_bytes();revision=suite.get_project(pid)['revision']
    control(stage,'multicamLiveRecord');click(stage,'multicamLiveRecord')
    wait(lambda:ctl.live.active and t.framePosition>=1.5)
    key(stage,Qt.Key_2)
    wait(lambda:ctl.activeAngleId==ctl.angles[1]['angleId'] and not ctl.live.busy and not t.busy)
    boundary=ctl.live._take.current['start']
    assert boundary==pytest.approx(t._native._observed+t._offset-t._in,abs=.15)
    wait(lambda:t.framePosition>=boundary+.3)
    key(stage,Qt.Key_K)
    wait(lambda:not ctl.live.active)
    assert not t.playing and len(ctl.cuts)==2
    queue=deepcopy(ctl.cuts)
    assert queue[0]['start']==1.2 and queue[0]['duration']==pytest.approx(boundary-1.2,abs=1e-6)
    assert queue[1]['start']==boundary
    assert suite._project_path(pid).read_bytes()==before and suite.get_project(pid)['revision']==revision
    draft=suite._project_dir(pid)/'multicam-draft.json'
    assert json.loads(draft.read_bytes())['sessions'][ctl.sourceId]['cuts']==queue
    control(stage,'multicamEditCut_1');click(stage,'multicamEditCut_1')
    assert evaluate(stage,'dialogoAberto')
    _visual_item(stage,'multicamEditDuration').setProperty('text',str(round(queue[1]['duration']-.1,6)))
    click(stage,'multicamEditSave')
    wait(lambda:not evaluate(stage,'dialogoAberto'))
    assert ctl.cuts[1]['duration']==pytest.approx(queue[1]['duration']-.1)
    queue=deepcopy(ctl.cuts);source=ctl.sourceId
    ctl.setProjectId('');ctl.setProjectId(pid);ctl.refresh()
    wait(lambda:ctl.sourceId==source and not t.busy)
    assert ctl.cuts==queue
    assert ctl.applyCutsAt(.5,'','')
    result=suite.get_project(pid)['clips']
    assert len([c for c in result if c.get('multicamId')])==2
    timeline=stage['timelineController'];assert timeline.historyIndex==1
    assert timeline.undoLast()['ok'] and suite._project_path(pid).read_bytes()!=b''
    assert not any(c.get('multicamId') for c in suite.get_project(pid)['clips'])
    assert timeline.redoLast()['ok'] and suite.get_project(pid)['clips']==result
    assert not ctl.cuts and not json.loads(draft.read_bytes())['sessions'][source]['cuts']
    assert audio.property('volume')==0 and not stage['warnings'],stage['warnings']


@pytest.mark.ffmpeg
def test_leaving_panel_finishes_take_context_refuses_then_explicit_revalidation(stage,files,tmp_path):
    suite,pid,ctl,_,_=prepare(stage,files,tmp_path);settled(stage,0)
    assert ctl.live.start();wait(lambda:ctl.transport.framePosition>=.3)
    evaluate(stage,'abaMonitor=0');wait(lambda:not ctl.live.active)
    assert len(ctl.cuts)==1 and not ctl.transport.playing
    original=deepcopy(ctl.cuts)
    assert ctl.saveSourceSettings(ctl.sourceId,ctl.sourceRevision(),{'audioMode':'none'})
    before=suite._project_path(pid).read_bytes()
    assert not ctl.applyCutsAt(0,'','')
    assert ctl.cuts==original and suite._project_path(pid).read_bytes()==before
    assert ctl.revalidateCuts() and ctl.applyCutsAt(0,'','')
    assert not stage['warnings'],stage['warnings']


@pytest.mark.ffmpeg
def test_corrupt_draft_is_conserved_without_overwriting_project(stage,files,tmp_path):
    suite,pid,ctl,_,_=prepare(stage,files,tmp_path);settled(stage,0)
    ctl.setProjectId('')
    path=suite._project_dir(pid)/'multicam-draft.json';path.write_bytes(b'{damaged private draft')
    before=suite._project_path(pid).read_bytes()
    ctl.setProjectId(pid);ctl.refresh()
    assert not ctl._draft_writable and path.read_bytes()==b'{damaged private draft'
    assert suite._project_path(pid).read_bytes()==before


@pytest.mark.ffmpeg
def test_shutdown_while_loading_stops_without_resuming_and_retains_queue(stage,files,tmp_path):
    from desktop.controllers.multicam_controller import MulticamController
    suite,pid,ctl,mp,_=prepare(stage,files,tmp_path);settled(stage,0)
    assert ctl.transport.seek(1.2);settled(stage,1.2)
    assert ctl.live.start();wait(lambda:ctl.transport.framePosition>=1.5)
    ctl.activateAngleIndex(1)
    assert ctl.live.busy
    ctl.shutdown()
    assert not ctl.live.active and not ctl.transport.playing and ctl.cuts
    other=MulticamController(suite)
    try:
        other.setProjectId(pid);other.refresh()
        assert other.cuts==ctl.cuts
        assert not other.live.active
    finally:other.shutdown()
    assert mp.property('playbackState')!=QMediaPlayer.PlayingState
