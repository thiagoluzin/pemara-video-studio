"""Known scanline distortion, adjustable correction, physical trajectory and silent UI."""
import copy,json,math,subprocess,hashlib
import cv2
import numpy as np
import pytest
from PySide6.QtCore import QObject,QMetaObject,Qt
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg
from editor_suite import RenderCreate,PreviewCreate
from editor_core.motion_analysis import VERSION,correction,filter_chain
from editor_core.rolling_shutter import settings,velocity,crop_bound
from desktop.controllers.timeline_controller import TimelineController
from tests.test_motion_analysis import setup,analyze,wait,frames
from tests.test_commands_desktop import stage as stage
from tests.test_nested_render import run,wait_job


def synthetic_data(n=5,w=160,h=90,angle=.02):
    points=[]
    for i in range(n):
        a,b=math.cos(i*angle),math.sin(i*angle)
        points.append(dict(t=i/30,a=a,b=b,x=w/2-a*w/2+b*h/2,y=h/2-b*w/2-a*h/2))
    return dict(algorithm=VERSION,fps=30,geometry=[w,h],interval=[0,n/30],points=points,source=dict(sha256='a'*64),mode='rolling',autoScale=False,maxZoom=1.3)


def test_configuration_and_zero_readout_keep_legacy_filter():
    for cfg in [dict(enabled=True,readoutMs=float('nan')),dict(enabled=True,readoutMs=40),dict(enabled=True,direction='bad'),dict(enabled='true')]:
        with pytest.raises(ValueError):settings(cfg)
    data=synthetic_data();before=filter_chain(data)
    assert filter_chain(dict(data,rollingShutter=dict(enabled=True,readoutMs=0)))==before
    assert filter_chain(dict(data,rollingShutter=dict(enabled=False,readoutMs=30)))==before


def test_velocity_and_quadratic_crop_envelope_all_directions():
    data=synthetic_data(angle=.03);rates=velocity(data);w,h=data['geometry']
    expected=np.array([[0,-math.sin(.03)*h/w,math.sin(.03)*h/w/2],[math.sin(.03)*w/h,0,-math.sin(.03)*w/h/2]])
    assert np.max(np.abs(rates[2]-expected))<1e-12
    inverse=np.array([[1,.07,.02],[-.04,1,-.01],[0,0,1.]])
    xx,yy=np.meshgrid(np.linspace(0,1,41),np.linspace(0,1,41));p=np.stack([xx,yy],axis=-1)
    for axis in (0,1):
        for factor in (-1.,1.):
            zoom=crop_bound(inverse,rates[2],factor,axis,w,h)
            center=inverse@np.array([.5,.5,1.]);q=(p-.5)@inverse[:2,:2].T/zoom+center[:2]
            warped=q+factor*(q[...,axis:axis+1]-.5)*(q@rates[2][:,:2].T+rates[2][:,2])
            assert np.min(warped[...,0])>=1/w-1e-10 and np.max(warped[...,0])<=1-1/w+1e-10
            assert np.min(warped[...,1])>=1/h-1e-10 and np.max(warped[...,1])<=1-1/h+1e-10


def test_actual_sampler_matches_independent_rotation_readout_map():
    w,h=160,90;angle=.025;data=synthetic_data(w=w,h=h,angle=angle)
    data['rollingShutter']=dict(enabled=True,readoutMs=30,direction='top-bottom')
    rng=np.random.default_rng(6);base=cv2.GaussianBlur(rng.integers(20,235,(h,w,3),dtype=np.uint8),(3,3),.7)
    result=subprocess.run([resolve_ffmpeg(),'-v','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','30','-i','pipe:0','-vf',','.join(filter_chain(data)),'-frames:v','5','-pix_fmt','bgr24','-f','rawvideo','pipe:1'],input=np.tile(base[None],(5,1,1,1)).tobytes(),capture_output=True,check=True,timeout=30)
    output=np.frombuffer(result.stdout,dtype=np.uint8).reshape(5,h,w,3)
    yy,xx=np.indices((h,w),dtype=np.float32);qx,qy=xx/w,yy/h
    dx=-math.sin(angle)*h/w*(qy-.5);dy=math.sin(angle)*w/h*(qx-.5)
    mx=(qx+.9*(qy-.5)*dx)*w;my=(qy+.9*(qy-.5)*dy)*h
    reference=cv2.remap(base,mx.astype('float32'),my.astype('float32'),cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    assert np.mean(np.abs(output[1:4,10:-10,10:-10].astype(float)-reference[None,10:-10,10:-10].astype(float)))<1.5


@pytest.fixture()
def scan_source(tmp_path):
    w,h=320,180;vx=3.;readout=.9;rng=np.random.default_rng(73)
    base=cv2.GaussianBlur(rng.integers(10,120,(h,w,3),dtype=np.uint8),(3,3),.6);base[:,100:104]=245
    yy,xx=np.indices((h,w),dtype=np.float32);images=[]
    for n in range(30):images.append(cv2.remap(base,xx-vx*n-readout*vx*(yy/h-.5),yy,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT))
    path=tmp_path/'rolling.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-f','lavfi','-i','sine=frequency=770:sample_rate=48000:duration=1','-c:v','ffv1','-c:a','pcm_s16le',str(path)],input=np.stack(images).tobytes(),capture_output=True,check=True,timeout=30)
    return (path,)


def lean(images):
    values=[];centers=[]
    for n,image in enumerate(images):
        gray=image.mean(axis=2);ys=np.arange(25,155);xs=np.arange(max(0,85+n*3),min(320,120+n*3))
        weights=np.maximum(gray[np.ix_(ys,xs)]-160,0)
        assert np.min(weights.sum(axis=1))>100
        centroids=(weights*xs[None]).sum(axis=1)/weights.sum(axis=1)
        values.append(float(np.polyfit(ys,centroids,1)[0]*180));centers.append(float(centroids.mean()))
    return float(np.mean(np.abs(values))),centers


def test_encoded_pattern_adjustment_preview_history_and_reopen(tmp_path,scan_source):
    suite=create_suite(tmp_path/'suite');ctl=TimelineController(suite)
    try:
        pid,cid=setup(suite,scan_source);ctl.setProjectId(pid);ctl.selectClip(cid);r=analyze(suite,pid,cid)
        ctl.motion._data=copy.deepcopy(r['trajectory']);ctl.motion._context=r['context'];ctl.motion._pid=pid;ctl.motion._cid=cid
        assert ctl.motion.configure('rolling',0,False,1.3);outputs=[];measurements=[]
        for name,ms in [('zero',0),('half',15),('full',30)]:
            if name!='zero':assert ctl.motion.loadApplied()
            assert ctl.motion.configureRolling(True,ms,'top-bottom');assert ctl.motion.apply()
            wait_job(suite,suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],compatibilityPreset='tvbox480',encoder='cpu',outputDir=str(tmp_path/name)))['jobId'])
            path=next((tmp_path/name).glob('*.mp4'));decoded=frames(path);assert len(decoded)==30
            measurements.append(lean(decoded));outputs.append(path)
        before,half,full=[m[0] for m in measurements]
        assert 2<before<3.5 and full<.35 and full+.5<half<before-.5,(before,half,full)
        # Repair must preserve the pan, rather than silently stabilizing it.
        assert 85<measurements[2][1][-1]-measurements[2][1][0]<89
        p=suite.get_project(pid);full_state=p['clips'][0]['motionStabilization']
        assert ctl.undoLast()['ok'] and suite.get_project(pid)['clips'][0]['motionStabilization']['rollingShutter']['readoutMs']==15
        assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'][0]['motionStabilization']==full_state
        preview=wait_job(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['result']['preview']
        retained=tmp_path/'preview-retained.mp4';retained.write_bytes((suite._preview_dir(pid)/preview['filename']).read_bytes());assert lean(frames(retained))[0]<.35;outputs.append(retained)
        reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips'][0]['motionStabilization']==full_state
        finally:shutdown_suite(reopened)
        for path in outputs:
            pcm=np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
            frequency=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))];assert abs(frequency-770)<2
            run([resolve_ffmpeg(),'-v','error','-xerror','-i',str(path),'-f','null','-'])
        (tmp_path/'rolling-media-proof.json').write_text(json.dumps(dict(zeroLeanPx=before,halfLeanPx=half,fullLeanPx=full,panCenters=measurements[2][1],retained=[dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in outputs]),indent=2))
    finally:ctl.motion.cancel();ctl.sourceFrames.shutdown();shutdown_suite(suite)


def test_qml_calibration_controls_persist_and_reject_invalid(stage,scan_source):
    suite=stage['suite'];pid,cid=setup(suite,scan_source);ctl=stage['timelineController'];ctl.setProjectId(pid);ctl.selectClip(cid)
    button=stage['win'].findChild(QObject,'motionAnalyze');assert QMetaObject.invokeMethod(button,'clicked',Qt.DirectConnection)
    wait(lambda:not ctl.motion.busy);assert ctl.motion.ready
    assert ctl.motion.configure('rolling',0,True,1.3)
    assert ctl.motion.configureRolling(True,30,'top-bottom')
    valid=copy.deepcopy(ctl.motion._data)
    assert not ctl.motion.configureRolling(True,40,'top-bottom');assert ctl.motion._data==valid
    assert ctl.motion.apply();assert ctl.motion.loadApplied();assert ctl.motion.summary['rollingShutter']['readoutMs']==30
    assert stage['win'].findChild(QObject,'rollingEnabled') and stage['win'].findChild(QObject,'rollingReadout') and stage['win'].findChild(QObject,'rollingDirection')
    assert not [w for w in stage['warnings'] if 'MotionPanel' in w],stage['warnings']
    ctl.motion.cancel();ctl.sourceFrames.shutdown()
