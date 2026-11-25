"""Independent alpha positions, source clock and measured-target integration."""
import copy
import subprocess
import numpy as np
import pytest
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg
from editor_suite import ProjectCreate,ClipCreate,ClipPatch
from editor_core.mask_tracking import create,normalize,alpha_filter,apply
from editor_core.motion_analysis import VERSION
from editor_core.render_graph import build_video_track_layers
from tests.test_nested_render import wait_job
from tests.test_commands_desktop import stage as stage


def trajectory(w=96,h=64):
    return dict(algorithm=VERSION,fps=30,geometry=[w,h],source=dict(sha256='a'*64),assetId='asset',interval=[0,1],roi=[.1,.2,.3,.5],
                points=[dict(t=n/30,a=1,b=0,x=n,y=0) for n in range(30)])


def render(tmp_path,data,sourcesize="96x64",**options):
    top=dict(input=1,sourceStart=0,duration=1,timelineStart=0,speed=1,maskTracking=data);top.update(options)
    filters,label,total=build_video_track_layers([[dict(input=0,sourceStart=0,duration=1,timelineStart=0,speed=1)],[top]],96,64,30,[])
    graph=tmp_path/'tracking.ffgraph';graph.write_text(';'.join(filters),encoding='utf-8')
    count=round(total*30)
    cmd=[resolve_ffmpeg(),'-v','error','-filter_complex_threads','1','-f','lavfi','-i','color=blue:s=96x64:r=30:d=1','-f','lavfi','-i',f'color=red:s={sourcesize}:r=30:d=1','-filter_complex_script',str(graph),'-map','['+label+']','-frames:v',str(count),'-pix_fmt','rgb24','-f','rawvideo','-']
    p=subprocess.run(cmd,capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.returncode==0,p.stderr.decode(errors='replace')
    return np.frombuffer(p.stdout,dtype=np.uint8).reshape(count,64,96,3)


def centroid(image):
    ys,xs=np.where((image[:,:,0]>150)&(image[:,:,2]<50));assert len(xs)>10
    return np.mean(xs),np.mean(ys)


def test_measured_mask_alpha_moves_and_manual_source_time_correction(tmp_path):
    data=create(trajectory());a=render(tmp_path,data);assert len(a)==30
    for n in (0,10,29):
        x,y=centroid(a[n]);assert abs(x-(24+n))<1 and abs(y-28.5)<1
    data['corrections']=[dict(t=0,dx=0,dy=0),dict(t=15/30,dx=.1,dy=.1),dict(t=29/30,dx=0,dy=0)]
    b=render(tmp_path,data);assert np.linalg.norm(np.array(centroid(b[15]))-np.array(centroid(a[15]))-[9.6,6.4])<1
    assert np.max(np.abs(b[0].astype(int)-a[0].astype(int)))==0


def test_reverse_speed_and_rgb_effect_keep_mask_in_source_clock(tmp_path):
    data=create(trajectory());plain=render(tmp_path,data)
    reverse=render(tmp_path,data,reverse=True)
    for n in (0,9,29):assert np.linalg.norm(np.array(centroid(reverse[n]))-centroid(plain[29-n]))<1
    stabilized=copy.deepcopy(data['trajectory']);stabilized.update(mode='fixed',autoScale=False,maxZoom=1)
    fixed=render(tmp_path,data,motionStabilization=stabilized)
    for n in (0,10,29):assert np.linalg.norm(np.array(centroid(fixed[n]))-centroid(plain[0]))<1.5
    slowed=render(tmp_path,data,speed=.5,effects=[dict(type='brightness',value=-.2)])
    assert len(slowed)==60
    for n in (0,20,58):assert abs(centroid(slowed[n])[0]-centroid(plain[n//2])[0])<1


def test_shapes_soft_edge_invert_opacity_and_disabled_preserve_alpha(tmp_path):
    data=create(trajectory());data['mask'].update(shape='ellipse',feather=.01,opacity=.5)
    image=render(tmp_path,data)[0];assert 90<image[28,24,0]<155 and 90<image[28,24,2]<155
    assert image[0,0,2]>245
    data['mask'].update(shape='pen',points=[[.1,.2],[.4,.2],[.25,.7]],opacity=1,invert=True,feather=0)
    image=render(tmp_path,data)[0];assert image[28,24,2]>245 and image[0,0,0]>245
    data['enabled']=False;image=render(tmp_path,data)[0];assert image[0,0,0]>245 and image[28,24,0]>245


def test_invalid_singular_or_outside_corrections_are_rejected():
    data=create(trajectory());bad=copy.deepcopy(data);bad['corrections'][0]['t']=-1
    with pytest.raises(ValueError):normalize(bad)
    bad=copy.deepcopy(data);bad['trajectory']['points'][1]['a']=-1
    with pytest.raises(ValueError,match='singular'):normalize(bad)
    bad=copy.deepcopy(data);bad['mask']['feather']=float('nan')
    with pytest.raises(ValueError):alpha_filter(bad)


def test_legacy_trimmed_analysis_is_retained_but_requires_reanalysis():
    from editor_core.motion_analysis import normalize as normalize_motion,correction,DECODE_CLOCK
    motion=trajectory();motion['interval']=[.3,1.3]
    for point in motion['points']:point['t']+=.3
    assert normalize_motion(motion)==motion
    before=copy.deepcopy(motion)
    with pytest.raises(ValueError,match='antiga'):correction(motion)
    with pytest.raises(ValueError,match='antiga'):create(motion)
    assert motion==before
    motion['decodeClock']=DECODE_CLOCK;assert create(motion)['trajectory']['decodeClock']==DECODE_CLOCK


@pytest.fixture()
def moving(tmp_path):
    import cv2
    rng=np.random.default_rng(817);texture=rng.integers(35,235,(64,80,3),dtype=np.uint8);texture=cv2.GaussianBlur(texture,(3,3),.5)
    frames=[]
    for n in range(60):
        image=np.full((180,320,3),(160,30,15),dtype=np.uint8);image[48:112,64+n:144+n]=texture;frames.append(image)
    path=tmp_path/'real-target.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-f','lavfi','-i','sine=frequency=660:duration=2:sample_rate=48000','-c:v','ffv1','-c:a','pcm_s16le',str(path)],input=np.stack(frames).tobytes(),capture_output=True,check=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    return path


def setup(suite,path):
    pid=suite.create_project(ProjectCreate(name='Máscara real',width=854,height=480,fps=30))['projectId'];a=suite.add_local_file(pid,path)
    p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=a['assetId'],sourceStart=.3,sourceEnd=1.7))
    return pid,p['clips'][0]['clipId']


def test_actual_tracking_application_stale_locked_range_and_reopen(tmp_path,moving):
    suite=create_suite(tmp_path/'suite')
    try:
        pid,cid=setup(suite,moving);job=wait_job(suite,suite.start_motion_analysis(pid,cid,[.22,.24,.28,.42])['jobId']);assert job['status']=='completed',job
        motion=job['result']['trajectory'];data=create(motion)
        assert motion['confidence']>.8
        assert abs(motion['points'][-1]['x']-(len(motion['points'])-1))<.7
        p=suite.get_project(pid);r=apply(suite,pid,cid,data,p['revision'],job['result']['context']);assert r['clips'][0]['maskTracking']==normalize(data)
        second=create_suite(tmp_path/'suite')
        try:assert second.get_project(pid)['clips'][0]['maskTracking']==normalize(data)
        finally:shutdown_suite(second)
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=r['revision'],locked=True));before=suite._project_path(pid).read_bytes()
        with pytest.raises(ValueError,match='Destrave'):apply(suite,pid,cid,{},suite.get_project(pid)['revision'])
        assert suite._project_path(pid).read_bytes()==before
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],locked=False))
        with pytest.raises(ValueError,match='contexto'):apply(suite,pid,cid,data,suite.get_project(pid)['revision'],job['result']['context'])
        p=suite.get_project(pid);suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],sourceStart=0))
        before=suite._project_path(pid).read_bytes()
        with pytest.raises(ValueError,match='intervalo'):apply(suite,pid,cid,data,suite.get_project(pid)['revision'])
        assert suite._project_path(pid).read_bytes()==before
    finally:shutdown_suite(suite)


def test_qml_controller_uses_real_job_draft_correction_one_history_and_undo(stage,moving):
    from PySide6.QtCore import QObject,QMetaObject
    from PySide6.QtTest import QTest
    suite=stage['suite'];pid,cid=setup(suite,moving);assert stage['projectController'].openProject(pid)
    ctl=stage['timelineController'];ctl.selectClip(cid);tracking=ctl.maskTracking
    panel=stage['win'].findChild(QObject,'maskTrackingPanel');assert panel;panel.setProperty('expanded',True)
    for name,value in [('X','22'),('Y','24'),('W','28'),('H','42')]:stage['win'].findChild(QObject,'maskTrackRoi'+name).setProperty('text',value)
    before=suite._project_path(pid).read_bytes();history=ctl.historyIndex
    assert QMetaObject.invokeMethod(stage['win'].findChild(QObject,'maskTrackAnalyze'),'clicked')
    for _ in range(1000):
        QTest.qWait(10)
        if not tracking.busy:break
    assert tracking.ready,tracking.message
    assert suite._project_path(pid).read_bytes()==before and ctl.historyIndex==history
    assert tracking.setMask('shape','ellipse') and tracking.correct(.8,.03,0)
    assert tracking.apply();assert ctl.historyIndex==history+1
    value=copy.deepcopy(suite.get_project(pid)['clips'][0]['maskTracking'])
    assert ctl.undoLast() and not suite.get_project(pid)['clips'][0].get('maskTracking')
    assert ctl.redoLast() and suite.get_project(pid)['clips'][0]['maskTracking']==value
    assert tracking.loadApplied() and tracking.state['mask']['shape']=='ellipse'
    assert tracking.remove() and not suite.get_project(pid)['clips'][0].get('maskTracking')
    assert not stage['warnings']


def test_tracked_source_padding_is_transparent_over_lower_track(tmp_path):
    data=create(trajectory());data['mask'].update(shape='ellipse')
    image=render(tmp_path,data,sourcesize='94x64')[0]
    assert image[30,0,2]>245 and image[30,95,2]>245
    assert image[28,24,0]>245
