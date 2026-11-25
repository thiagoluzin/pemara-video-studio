"""Backward image pairs and actual interpolated alpha, no native screen use."""
import copy
import subprocess
import threading
from types import SimpleNamespace
import numpy as np
import pytest
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg
from editor_core.mask_tracking import create,playhead_source_time
from editor_core.motion_analysis import normalize
from editor_core.job_replay import replay
from tests.test_commands_desktop import stage as stage
from tests.test_mask_tracking_delivery import render,trajectory,setup


@pytest.fixture()
def fast_target(tmp_path):
    import cv2
    rng=np.random.default_rng(817);texture=cv2.GaussianBlur(rng.integers(35,235,(64,80,3),dtype=np.uint8),(3,3),.5);frames=[]
    for n in range(60):
        image=np.full((180,320,3),(160,30,15),dtype=np.uint8);x=20+round(3.5*n);image[48:112,x:x+80]=texture;frames.append(image)
    path=tmp_path/'anchor-target.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-f','lavfi','-i','sine=frequency=660:duration=2:sample_rate=48000','-c:v','ffv1','-c:a','pcm_s16le',str(path)],input=np.stack(frames).tobytes(),capture_output=True,check=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    return path


def terminal(suite,jid):
    from PySide6.QtTest import QTest
    for _ in range(2500):
        row=suite.get_job(jid)
        if row['status'] in ('completed','failed','canceled','interrupted'):return row
        QTest.qWait(10)
    raise AssertionError('Análise não terminou.')


def test_backward_uses_anchor_pixels_and_cache_separates_references(tmp_path,fast_target):
    suite=create_suite(tmp_path/'suite')
    try:
        pid,cid=setup(suite,fast_target);roi=[.44,.24,.28,.42];before=suite._project_path(pid).read_bytes()
        old=terminal(suite,suite.start_motion_analysis(pid,cid,roi)['jobId']);assert old['status']=='failed' and 'textura' in old['message']
        row=terminal(suite,suite.start_motion_analysis(pid,cid,roi,anchor=1.2)['jobId']);assert row['status']=='completed',row
        result=row['result'];data=result['trajectory'];assert data['trackingDirections']=='both' and data['anchorTime']==1.2
        assert len(data['points'])==42 and abs(data['points'][27]['x'])<1e-8
        for n,p in enumerate(data['points']):assert abs(p['x']-(round(3.5*(n+9))-126))<.8
        assert data['points'][0]['x']<-90 and data['points'][-1]['x']>40
        assert row['retryRequest']['anchor']==1.2 and suite._project_path(pid).read_bytes()==before
        same=terminal(suite,suite.start_motion_analysis(pid,cid,roi,anchor=1.2)['jobId']);assert same['result']['reused']
        other=terminal(suite,suite.start_motion_analysis(pid,cid,roi,anchor=1.166666667)['jobId']);assert other['status']=='completed' and not other['result']['reused']
        assert other['result']['trajectory']['anchorTime']==1.166666667
        with pytest.raises(ValueError):suite.start_motion_analysis(pid,cid,roi,anchor=9)
        bad=copy.deepcopy(data);bad['anchorTime']=.7
        with pytest.raises(ValueError,match='referência'):normalize(bad)
    finally:shutdown_suite(suite)


def test_playhead_source_map_normal_reverse_ramp_freeze_and_edges():
    clip=dict(sourceStart=.3,sourceEnd=1.7,duration=1.4,speed=2,timelineStart=5)
    assert playhead_source_time(clip,5.2)==pytest.approx(.7)
    assert playhead_source_time(dict(clip,reverse=True),5.2)==pytest.approx(1.3)
    assert playhead_source_time(dict(clip,speedRamp=[dict(t=0,speed=1),dict(t=.2,speed=2)]),5.3)==pytest.approx(.7)
    assert playhead_source_time(dict(clip,freeze=True),5.3)==pytest.approx(.3)
    for time in (4.9,5.7,float('nan')):
        with pytest.raises(ValueError):playhead_source_time(clip,time)


@pytest.mark.parametrize('mode',['blending','optical_flow'])
def test_intermediate_matte_follows_render_interpolation_not_sampling(tmp_path,mode):
    motion=trajectory()
    for n,p in enumerate(motion['points']):p['x']=8*np.sin(n*np.pi/6)
    data=create(motion);images=render(tmp_path,data,speed=.5,timeInterpolation=mode)
    sampled=render(tmp_path,data,speed=.5,timeInterpolation='sampling')
    xx=np.arange(96)[None,:]
    def center(a):
        weights=a[:,:,0].astype(float);return float((weights*xx).sum()/weights.sum())
    # The first midpoint is2px from either source sample; a duplicated mask
    # cannot meet this while genuine alpha interpolation has the right mass.
    expected=26.
    assert abs(center(images[1])-expected)<.75
    assert abs(center(sampled[1])-expected)>1.5
    for n in (1,3,7,13):
        t=n/2;expected=24+np.interp(t,np.arange(30),[p['x'] for p in motion['points']])
        assert abs(center(images[n])-expected)<.8


def test_job_replay_retains_anchor_and_unanchored_requests_remain_compatible():
    for request in [dict(clipId='c',roi=[.4,.2,.3,.4]),dict(clipId='c',roi=[.4,.2,.3,.4],anchor=1.2)]:
        calls=[];project=dict(projectId='p',revision=4,activeSequenceId='seq')
        row=dict(jobId='j',projectId='p',status='interrupted',kind='motion-analysis',retryRequest=request,retryContext=dict(projectId='p',revision=4,sequenceId='seq'))
        suite=SimpleNamespace(lock=threading.RLock(),get_job=lambda _,row=row:row,job_service=SimpleNamespace(list=lambda *_:[]),_load_project=lambda _,project=project:project,
            start_motion_analysis=lambda *a,calls=calls,**kw:calls.append((a,kw)) or {'jobId':'child'})
        assert replay(suite,'p','j')['jobId']=='child'
        assert calls==[(('p','c',request['roi']),{'anchor':1.2} if 'anchor' in request else {})]


def test_qml_anchor_button_uses_playhead_and_commits_both_directions(stage,fast_target):
    from PySide6.QtCore import QObject,QMetaObject
    from PySide6.QtTest import QTest
    suite=stage['suite'];pid,cid=setup(suite,fast_target);assert stage['projectController'].openProject(pid)
    ctl=stage['timelineController'];ctl.selectClip(cid);ctl.setPlayhead(.9);tracking=ctl.maskTracking
    panel=stage['win'].findChild(QObject,'maskTrackingPanel');panel.setProperty('expanded',True)
    for name,value in [('X','44'),('Y','24'),('W','28'),('H','42')]:stage['win'].findChild(QObject,'maskTrackRoi'+name).setProperty('text',value)
    before=suite._project_path(pid).read_bytes();h=ctl.historyIndex
    assert QMetaObject.invokeMethod(stage['win'].findChild(QObject,'maskTrackAnalyzeAnchor'),'clicked')
    for _ in range(1500):
        QTest.qWait(10)
        if not tracking.busy:break
    assert tracking.ready,tracking.message
    assert tracking.state['anchorTime']==1.2 and tracking.state['directions']=='both'
    assert suite._project_path(pid).read_bytes()==before and ctl.historyIndex==h
    assert tracking.apply() and ctl.historyIndex==h+1
    assert ctl.undoLast()['ok'] and not suite.get_project(pid)['clips'][0].get('maskTracking')
    assert ctl.redoLast()['ok'] and tracking.loadApplied() and tracking.state['anchorTime']==1.2
    assert not stage['warnings']
