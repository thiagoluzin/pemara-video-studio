"""Frame-accurate affine curves with independent pixel references."""
from pathlib import Path
import subprocess
import numpy as np
import pytest
from editor_core.render_graph import build_video_track_layers
from editor_core.keyframes import value_at,normalize_keyframes

W,H=96,64

def render(tmp_path,keyframes,transform=None,fps=30,frames=30):
    layers=[[dict(input=0,duration=1,timelineStart=0,sourceStart=0,speed=1)],
        [dict(input=1,duration=1,timelineStart=0,sourceStart=0,speed=1,keyframes=keyframes,visualTransform=transform)]]
    filters,label,_=build_video_track_layers(layers,W,H,fps,[])
    graph=Path(tmp_path)/'animation.ffgraph';graph.write_text(';'.join(filters),encoding='utf-8')
    args=['D:/Pemara_editor/bin/ffmpeg.exe','-v','error','-filter_complex_threads','1']
    for color in ('blue','red'):args+=['-f','lavfi','-i',f'color={color}:s={W}x{H}:r={fps}:d=1']
    args+=['-filter_complex_script',str(graph),'-map','['+label+']','-frames:v',str(frames),'-pix_fmt','rgb24','-f','rawvideo','-']
    process=subprocess.run(args,capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0,process.stderr.decode(errors='replace')[-2500:]
    assert len(process.stdout)==frames*W*H*3
    return np.frombuffer(process.stdout,np.uint8).reshape(frames,H,W,3)

@pytest.mark.parametrize('kind',['linear','hold','hold-next','bezier','ease-in','ease-out','ease-in-out','auto-bezier','continuous-bezier'])
def test_opacity_matches_editor_on_actual_frame_pts(tmp_path,kind):
    kf=normalize_keyframes(dict(opacity=[dict(t=0,v=.1,type=kind,out=.2),dict(t=.5,v=.8,type=kind,**{'in':-.2}),dict(t=1,v=.3)]))
    image=render(tmp_path,kf)
    expected=np.array([value_at(kf['opacity'],n/30) for n in range(30)])
    actual=image[:,32,48,0]/255
    assert np.max(np.abs(actual-expected))<.02,(actual,expected)


def test_consecutive_60fps_opacity_pulse_is_not_averaged(tmp_path):
    kf=dict(opacity=[dict(t=0,v=0),dict(t=round(1/60,6),v=1),dict(t=round(2/60,6),v=0)])
    image=render(tmp_path,kf,fps=60,frames=4)
    assert image[0,32,48,0]<4 and image[1,32,48,0]>245 and image[2,32,48,0]<4


def test_xy_scale_rotation_crop_use_inverse_mapping_with_alpha(tmp_path):
    # Red left half survives crop, scale .5 and clockwise90: it becomes top
    # half of the centred 32x48 rectangle, translated24pixels to the right.
    kf=dict(x=[dict(t=0,v=.25)],y=[dict(t=0,v=0)],scale=[dict(t=0,v=.5)],rotation=[dict(t=0,v=90)],opacity=[dict(t=0,v=.5)])
    image=render(tmp_path,kf,dict(right=.5),frames=1)[0]
    assert image[15,72,0]>115 and image[15,72,2]>115
    assert image[40,72,2]>245 and image[40,72,0]<5
    assert image[15,40,2]>245

@pytest.fixture
def project(tmp_path):
    import json
    from PySide6.QtGui import QGuiApplication
    from app.bootstrap import create_suite,shutdown_suite
    from editor_core.common import ProjectCreate,ClipCreate
    QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='ANIMATION'))['projectId']
    file=suite.projects_root/pid/'project.json';data=json.loads(file.read_bytes())
    data.setdefault('assets',[]).append(dict(assetId='videoanim01',kind='video',duration=2,hasAudio=True,name='v.mkv'))
    file.write_text(json.dumps(data),encoding='utf-8')
    for start in (0,3):suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId='videoanim01',timelineStart=start))
    yield suite,pid
    shutdown_suite(suite)


def test_video_graph_controls_share_history_and_preserve_audio_property(project):
    from desktop.controllers.timeline_controller import TimelineController
    from editor_core.common import ClipPatch
    suite,pid=project;c=suite.get_project(pid)['clips'][0];cid=c['clipId']
    suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],visualTransform=dict(x=.25,opacity=.7),keyframes=dict(volume=[dict(t=0,v=.3)])))
    ctl=TimelineController(suite);ctl.setProjectId(pid);ctl.selectClip(cid)
    assert ctl.property('keyframeProp')=='volume'
    ctl.setProperty('keyframeProp','opacity')
    assert ctl.property('keyframeProp')=='opacity'
    assert ctl.property('keyframeGraph')['animavel']
    assert ctl.property('keyframeGraph')['estatico']==pytest.approx(.7)
    assert ctl.toggleKeyframe(0)
    before=len(ctl.historyStack());assert ctl.addKeyframe(1,.2)
    assert len(ctl.historyStack())==before+1
    assert ctl.undoLast()
    stored=next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)
    assert len(stored['keyframes']['opacity'])==1 and stored['keyframes']['volume'][0]['v']==.3


def test_copy_rate_stretch_split_preserve_curve_and_independent_audio(project):
    from editor_core.common import ClipPatch,ClipPasteAttributes,ClipRateStretch,ClipSplit,ClipRemoveAttributes
    suite,pid=project
    def current():return suite.get_project(pid)
    def rev():return current()['revision']
    src,target=current()['clips'];sid=src['clipId'];tid=target['clipId']
    curve=[dict(t=0,v=.1,type='bezier',out=.3),dict(t=2,v=.9,**{'in':-.2})]
    suite.patch_clip(pid,sid,ClipPatch(expectedRevision=rev(),visualTransform=dict(x=.2),keyframes=dict(opacity=curve,volume=[dict(t=0,v=.1)])))
    suite.patch_clip(pid,tid,ClipPatch(expectedRevision=rev(),keyframes=dict(volume=[dict(t=0,v=.8)])))
    suite.paste_clip_attributes(pid,ClipPasteAttributes(expectedRevision=rev(),sourceClipId=sid,targetClipIds=[tid],groups=['transform']))
    target=next(c for c in current()['clips'] if c['clipId']==tid)
    assert target['visualTransform']['x']==.2 and target['keyframes']['volume'][0]['v']==.8
    reference=target['keyframes']['opacity']
    suite.rate_stretch(pid,tid,ClipRateStretch(expectedRevision=rev(),targetDuration=1))
    target=next(c for c in current()['clips'] if c['clipId']==tid)
    for n in range(21):assert value_at(target['keyframes']['opacity'],n/20)==pytest.approx(value_at(reference,n/10),abs=2e-6)
    suite.split_clip(pid,tid,ClipSplit(expectedRevision=rev(),atSeconds=3.5))
    pieces=sorted([c for c in current()['clips'] if c['timelineStart']>=3],key=lambda c:c['timelineStart'])
    assert len(pieces)==2
    for c in pieces:
        offset=c['timelineStart']-3
        for t in (0,.125,.25,.5):
            assert value_at(c['keyframes']['opacity'],t)==pytest.approx(value_at(reference,2*(offset+t)),abs=2e-6)
    cid=pieces[0]['clipId'];suite.remove_attributes(pid,cid,ClipRemoveAttributes(expectedRevision=rev(),groups=['transform']))
    cleaned=next(c for c in current()['clips'] if c['clipId']==cid)
    assert not cleaned.get('visualTransform') and set(cleaned['keyframes'])=={'volume'}
    assert cleaned['keyframes']['volume'][0]['v']==.8


def overlay_pixels(tmp_path,curves,start=0,scale=.5):
    from editor_core.overlay_graph import build_overlay_graph
    filters,label=build_overlay_graph([dict(input=1,start=start,end=start+1,x=0,y=.5,scale=scale,opacity=1,rotation=0,keyframes=curves)],'0:v',W,H,30)
    path=tmp_path/'overlay.ffgraph';path.write_text(';'.join(filters),encoding='utf-8')
    args=['D:/Pemara_editor/bin/ffmpeg.exe','-v','error','-filter_complex_threads','1','-f','lavfi','-i',f'color=blue:s={W}x{H}:r=30:d=2','-f','lavfi','-i',f'color=red:s={W}x{H}:r=30:d=2','-filter_complex_script',str(path),'-map','['+label+']','-frames:v','60','-pix_fmt','rgb24','-f','rawvideo','-']
    process=subprocess.run(args,capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0,process.stderr.decode(errors='replace')[-2500:]
    assert len(process.stdout)==60*W*H*3
    return np.frombuffer(process.stdout,np.uint8).reshape(60,H,W,3)


def test_overlay_animates_position_each_frame_instead_of_holding_midpoint(tmp_path):
    images=overlay_pixels(tmp_path,dict(x=[dict(t=0,v=0),dict(t=1,v=1)]))
    for n in (0,6,12,18,24):
        xs=np.flatnonzero(images[n,32,:,0]>200)
        expected=48*n/30
        assert len(xs)>=46 and abs(xs[0]-expected)<2 and abs(xs[-1]-(expected+47))<2
    assert images[30,32,72,0]<5


def test_overlay_opacity_uses_clip_relative_pts_and_end_exclusive(tmp_path):
    images=overlay_pixels(tmp_path,dict(opacity=[dict(t=0,v=0),dict(t=1,v=1)]),start=.5,scale=1)
    for n in (16,20,25,30,40,44):
        assert images[n,32,48,0]/255==pytest.approx(n/30-.5,abs=.02)
    assert images[14,32,48,0]<5 and images[15,32,48,0]<5 and images[45,32,48,0]<5


def test_graph_can_create_three_adjacent_60fps_transform_knots(project):
    import json
    from desktop.controllers.timeline_controller import TimelineController
    suite,pid=project;file=suite.projects_root/pid/'project.json';data=json.loads(file.read_bytes());data['settings']['fps']=60;file.write_text(json.dumps(data),encoding='utf-8')
    ctl=TimelineController(suite);ctl.setProjectId(pid);cid=suite.get_project(pid)['clips'][0]['clipId'];ctl.selectClip(cid)
    ctl.setProperty('keyframeProp','opacity')
    for t,v in ((0,0),(1/60,1),(2/60,0)):assert ctl.addKeyframe(t,v)
    stored=next(c for c in suite.get_project(pid)['clips'] if c['clipId']==cid)
    assert len(stored['keyframes']['opacity'])==3
    assert [p['v'] for p in stored['keyframes']['opacity']]==[0,1,0]


def test_all_five_properties_animate_together_against_inverse_affine_reference(tmp_path):
    curves={p:[dict(t=0,v=a),dict(t=1,v=b)] for p,a,b in [('x',0,.25),('y',0,.1),('scale',.25,.75),('rotation',0,90),('opacity',.2,.8)]}
    images=render(tmp_path,curves,dict(right=.5,bottom=.5))
    yy,xx=np.mgrid[:H,:W]
    for n in (0,5,10,15,20,25,29):
        t=n/30;angle=t*np.pi/2;scale=.25+.5*t
        x=xx-(W-1)/2-.25*t*W;y=yy-(H-1)/2-.1*t*H
        sx=(np.cos(angle)*x+np.sin(angle)*y)/scale+(W-1)/2
        sy=(-np.sin(angle)*x+np.cos(angle)*y)/scale+(H-1)/2
        inside=(sx>=0)&(sx<W/2)&(sy>=0)&(sy<H/2)
        edge=np.minimum.reduce([abs(sx),abs(sx-W/2),abs(sy),abs(sy-H/2)])<2
        alpha=inside*(.2+.6*t);expected=np.zeros((H,W,3));expected[:,:,0]=255*alpha;expected[:,:,2]=255*(1-alpha)
        error=abs(images[n].astype(float)-expected)[~edge]
        assert np.mean(error)<2 and np.percentile(error,99)<4,(n,np.mean(error),np.percentile(error,99))


@pytest.mark.parametrize('kind,at,values',[('hold',1,[.1,.9]),('hold-next',0,[.1,.9])])
def test_graph_draws_hold_discontinuities_at_the_exact_same_x(kind,at,values):
    from editor_core.keyframe_editor import sample_curve
    curve=sample_curve([dict(t=0,v=.1,type=kind),dict(t=1,v=.9)],2)
    jump=[p for p in curve if p['t']==at]
    assert [p['v'] for p in jump]==values
    assert jump[0]['x']==jump[1]['x']


def test_visual_parameters_are_available_before_opening_a_project(project):
    import json
    from desktop.controllers.timeline_controller import TimelineController
    suite,pid=project;ctl=TimelineController(suite)
    first={p['key']:p for p in ctl.visualParameterSpecs('mask')}
    assert first['w']['max']==1920 and first['h']['max']==1080
    file=suite.projects_root/pid/'project.json';data=json.loads(file.read_bytes());data['settings'].update(width=3840,height=2160);file.write_text(json.dumps(data),encoding='utf-8')
    ctl.setProjectId(pid);updated={p['key']:p for p in ctl.visualParameterSpecs('mask')}
    assert updated['w']['max']==3840 and updated['h']['max']==2160
