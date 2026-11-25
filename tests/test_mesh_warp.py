"""Nine-point Warp against independent OpenCV triangles and real editor media."""
import copy,hashlib,json,subprocess
import cv2
import numpy as np
import pytest
from PySide6.QtCore import QObject,QMetaObject,Qt
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg
from editor_suite import ProjectCreate,ClipCreate,ClipPatch,TrackCreate,TrackPatch,RenderCreate,PreviewCreate
from editor_core.mesh_warp import identity,normalize,active,chain
from editor_core.common import EditorSuiteError
from desktop.controllers.timeline_controller import TimelineController
from tests.test_commands_desktop import stage as stage
from tests.test_nested_render import run,wait_job


def mesh():
    return dict(enabled=True,points=[dict(x=x,y=y) for x,y in [(.08,.08),(.5,.02),(.92,.08),(.03,.5),(.62,.45),(.98,.55),(.08,.92),(.5,.98),(.92,.92)]])


def oracle(image,data,background=(0,0,0)):
    """Forward OpenCV warps and polygon rasterizer, not product inverse expressions."""
    h,w=image.shape[:2];result=np.zeros_like(image);result[:]=background;interior=np.zeros((h,w),np.uint8);coverage=np.zeros((h,w),np.uint8)
    for row in range(2):
        for col in range(2):
            src=[(col*w/2,row*h/2),((col+1)*w/2,row*h/2),((col+1)*w/2,(row+1)*h/2),(col*w/2,(row+1)*h/2)]
            ids=[row*3+col,row*3+col+1,row*3+col+4,row*3+col+3]
            dst=[(data['points'][i]['x']*w,data['points'][i]['y']*h) for i in ids]
            for indices in [(0,1,2),(0,2,3)]:
                a=np.float32([src[i] for i in indices]);b=np.float32([dst[i] for i in indices])
                matrix=cv2.getAffineTransform(a,b);warped=cv2.warpAffine(image,matrix,(w,h),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
                mask=np.zeros((h,w),np.uint8);cv2.fillConvexPoly(mask,np.rint(b).astype('int32'),255)
                result[mask>0]=warped[mask>0];coverage|=mask;interior|=cv2.erode(mask,np.ones((7,7),np.uint8))
    return result,interior>0,coverage>0


def test_mesh_validation_identity_disabled_and_no_input_mutation():
    data=mesh();before=copy.deepcopy(data);assert normalize(data)==data and data==before and active(data)
    assert not active(identity()) and not chain(identity()) and not chain(dict(data,enabled=False))
    for change in [dict(x=float('nan'),y=.5),dict(x=2,y=.5),dict(x=-.4,y=-.4)]:
        bad=copy.deepcopy(data);bad['points'][4]=change
        with pytest.raises(ValueError):normalize(bad)
    with pytest.raises(ValueError):normalize(dict(points=data['points'][:8]))


def test_actual_sampler_matches_independent_mesh_and_transparent_border(tmp_path):
    w,h=160,90;yy,xx=np.indices((h,w));image=np.stack([xx*255//w,yy*255//h,np.full_like(xx,120)],axis=-1).astype('uint8');data=mesh()
    graph=tmp_path/'mesh.ffgraph';graph.write_text('[0:v]'+','.join(chain(data))+'[v]')
    output=subprocess.run([resolve_ffmpeg(),'-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','160x90','-i','pipe:0','-filter_complex_script',str(graph),'-map','[v]','-frames:v','1','-pix_fmt','rgba','-f','rawvideo','pipe:1'],input=image.tobytes(),capture_output=True,check=True,timeout=30)
    actual=np.frombuffer(output.stdout,dtype=np.uint8).reshape(h,w,4);reference,inside,covered=oracle(image,data)
    assert np.mean(np.abs(actual[inside,:3].astype(float)-reference[inside].astype(float)))<1
    assert actual[3,3,3]==0 and np.min(actual[inside,3])==255
    assert actual[45,99,0]<150 and actual[45,99,0]>100 # moved centre samples original middle


@pytest.fixture()
def media(tmp_path):
    w,h=320,180;yy,xx=np.indices((h,w));image=np.stack([xx*255//w,yy*255//h,40+180*((xx//20+yy//20)%2)],axis=-1).astype('uint8')
    image[::30]=245;image[:,::40]=245
    png=tmp_path/'grid.png';cv2.imwrite(str(png),cv2.cvtColor(image,cv2.COLOR_RGB2BGR));video=tmp_path/'grid.mkv';blue=tmp_path/'blue.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-y','-loop','1','-i',str(png),'-t','2','-r','30','-c:v','ffv1',str(video)],capture_output=True,check=True,timeout=30)
    run([resolve_ffmpeg(),'-v','error','-y','-f','lavfi','-i','color=blue:s=320x180:r=30:d=2','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(blue)])
    return dict(image=image,png=png,video=video,blue=blue)


def setup(suite,media):
    pid=suite.create_project(ProjectCreate(name='Warp mesh',width=854,height=480,fps=30))['projectId'];bottom=suite.add_local_file(pid,media['blue']);top=suite.add_local_file(pid,media['video'])
    p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=bottom['assetId']));bid=p['clips'][0]['clipId']
    suite.patch_clip(pid,bid,ClipPatch(expectedRevision=p['revision'],volume=.25))
    p=suite.add_track(pid,TrackCreate(expectedRevision=suite.get_project(pid)['revision'],kind='video',name='Warp'));tid=p['tracks'][-1]['trackId']
    # Track ordering includes audio/text lanes, locate the new named video lane.
    tid=next(t['trackId'] for t in p['tracks'] if t['name']=='Warp')
    p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='video',trackId=tid,assetId=top['assetId']));cid=next(c['clipId'] for c in p['clips'] if c['trackId']==tid)
    return pid,cid,bid,tid


def export(suite,pid,folder):
    wait_job(suite,suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],compatibilityPreset='tvbox480',outputDir=str(folder)))['jobId'])
    return next(folder.glob('*.mp4'))


def decode(path):
    return np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,480,854,3)


def test_core_history_attribute_copy_clear_and_locked_track(tmp_path,media):
    suite=create_suite(tmp_path/'suite');ctl=TimelineController(suite)
    try:
        pid,cid,bid,tid=setup(suite,media);ctl.setProjectId(pid);ctl.selectClip(cid)
        assert ctl.warp.begin();assert ctl.warp.setPoint(4,.62,.45);draft=copy.deepcopy(ctl.warp._data)
        metadata=suite.get_project(pid);metadata['name']='Warp renamed';suite._save_project(metadata)
        assert ctl.warp.apply()
        assert suite.get_project(pid)['clips'][1]['warp']==draft
        assert ctl.undoLast()['ok'] and not next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid).get('warp')
        assert ctl.redoLast()['ok']
        assert ctl.pasteClipAttributes(cid,[bid],['transform'])
        p=suite.get_project(pid);assert all(c['warp']==draft for c in p['clips'])
        assert ctl.warp.begin();assert ctl.warp.setPoint(4,.55,.45);assert ctl.warp.apply()
        p=suite.get_project(pid);assert next(c for c in p['clips'] if c['clipId']==bid)['warp']==draft
        suite.patch_track(pid,tid,TrackPatch(expectedRevision=p['revision'],locked=True));before=suite.get_project(pid)
        with pytest.raises(EditorSuiteError) as refused:suite.patch_clip(pid,cid,ClipPatch(expectedRevision=before['revision'],clearWarp=True))
        assert refused.value.code=='TRACK_LOCKED'
        assert suite.get_project(pid)==before
        suite.patch_track(pid,tid,TrackPatch(expectedRevision=before['revision'],locked=False));ctl.refresh();ctl.selectClip(cid)
        assert ctl.warp.remove();assert not next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid).get('warp')
        assert ctl.pasteClipAttributes(cid,[bid],['transform']);assert not next(c for c in suite.get_project(pid)['clips'] if c['clipId']==bid).get('warp')
    finally:ctl.sourceFrames.shutdown();shutdown_suite(suite)


def test_encoded_layers_preview_disabled_history_and_independent_reference(tmp_path,media):
    suite=create_suite(tmp_path/'suite');ctl=TimelineController(suite)
    try:
        pid,cid,bid,tid=setup(suite,media);ctl.setProjectId(pid);ctl.selectClip(cid);assert ctl.warp.begin()
        for index,p in enumerate(mesh()['points']):assert ctl.warp.setPoint(index,p['x'],p['y'])
        assert ctl.warp.apply();warped=export(suite,pid,tmp_path/'warped')
        preview=wait_job(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['result']['preview']
        retained=tmp_path/'preview-retained.mp4';retained.write_bytes((suite._preview_dir(pid)/preview['filename']).read_bytes())
        original=np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(media['video']),'-vf','format=rgba,scale=854:480:force_original_aspect_ratio=decrease,pad=854:480:(ow-iw)/2:(oh-ih)/2:black@0,setsar=1','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(480,854,3)
        reference,interior,coverage=oracle(original,mesh(),background=(0,0,255));actual=decode(warped);pre=decode(retained)
        assert len(actual)==len(pre)==60
        error=float(np.mean((actual[0,interior].astype(float)-reference[interior].astype(float))**2));psnr=float(10*np.log10(255**2/error));assert psnr>28,psnr
        assert np.mean(np.abs(actual[0].astype(float)-pre[0].astype(float)))<5
        assert np.mean(actual[0,~cv2.dilate(coverage.astype('uint8'),np.ones((5,5),np.uint8)).astype(bool),2])>245
        assert ctl.warp.begin();ctl.warp.setEnabled(False);assert ctl.warp.apply();disabled=export(suite,pid,tmp_path/'disabled')
        assert not active(next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['warp'])
        assert ctl.undoLast()['ok'];assert next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['warp']==mesh()
        assert ctl.redoLast()['ok']
        reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips']==suite.get_project(pid)['clips']
        finally:shutdown_suite(reopened)
        for path in [warped,retained,disabled]:
            pcm=np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4');freq=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))];assert abs(freq-660)<1
            assert .019<float(np.sqrt(np.mean(pcm[:90000]**2)))<.025
            run([resolve_ffmpeg(),'-v','error','-xerror','-i',str(path),'-f','null','-'])
        (tmp_path/'mesh-media-proof.json').write_text(json.dumps(dict(referencePsnrDb=psnr,retained=[dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in [warped,retained,disabled]]),indent=2))
    finally:ctl.sourceFrames.shutdown();shutdown_suite(suite)


def test_overlay_static_and_keyframed_paths_keep_same_mesh_alpha(tmp_path,media):
    suite=create_suite(tmp_path/'suite')
    try:
        pid=suite.create_project(ProjectCreate(name='Overlay Warp',width=854,height=480,fps=30))['projectId'];bg=suite.add_local_file(pid,media['blue']);asset=suite.add_local_file(pid,media['png'])
        p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=bg['assetId']))
        p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='overlay',assetId=asset['assetId'],duration=2));cid=next(c['clipId'] for c in p['clips'] if c['track']=='overlay')
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],warp=mesh(),overlayScale=.6,overlayX=.2,overlayY=.3));static=export(suite,pid,tmp_path/'static')
        p=suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],keyframes=dict(opacity=[dict(t=0,v=1),dict(t=2,v=1)])));animated=export(suite,pid,tmp_path/'animated')
        a,b=decode(static),decode(animated);assert len(a)==len(b)==60
        assert np.mean(np.abs(a[20].astype(float)-b[20].astype(float)))<3
        assert a[0,20,20,2]>245 and np.mean(a[0,160:260,250:350,:2])>40
    finally:shutdown_suite(suite)


def test_qml_numeric_mesh_and_stale_context_refuse(stage,media):
    suite=stage['suite'];pid,cid,bid,tid=setup(suite,media);ctl=stage['timelineController'];ctl.setProjectId(pid);ctl.selectClip(cid)
    def click(name):assert QMetaObject.invokeMethod(stage['win'].findChild(QObject,name),'clicked',Qt.DirectConnection)
    click('warpBegin');assert ctl.warp.ready
    stage['win'].findChild(QObject,'warpPointX').setProperty('text','0.62');stage['win'].findChild(QObject,'warpPointY').setProperty('text','0.45');click('warpSetPoint');click('warpApply')
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)['warp']['points'][4]==dict(x=.62,y=.45)
    click('warpBegin');before=suite.get_project(pid);assert not ctl.warp.setPoint(4,-.4,-.4);assert suite.get_project(pid)==before
    ctl.selectClip(bid);assert not ctl.warp.ready and not ctl.warp.apply()
    assert not [w for w in stage['warnings'] if 'WarpPanel' in w],stage['warnings'];ctl.sourceFrames.shutdown()
