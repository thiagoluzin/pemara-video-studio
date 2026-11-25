"""Real alpha pixels, layer matte DAG and stored clip/track controls."""
from pathlib import Path
import subprocess
import shutil
import numpy as np
import pytest
from app.bootstrap import create_suite,shutdown_suite
from editor_core.common import ProjectCreate,TrackCreate,TrackPatch,EditorSuiteError
from editor_core.edit_commands import EditCommandManager,SetTrackFieldsCommand
from editor_core.mask_graph import normalize_mask,normalize_chroma_key,scale_mask
from editor_core.render_graph import build_video_track_layers
from editor_core.track_mattes import layer_mattes
from copilot.task_groups import TaskHistory

W,H=96,64


def spec(index,**extra):return dict(input=index,sourceStart=0,duration=1,timelineStart=0,speed=1,**extra)


def pixels(tmp_path,layers,sources,mattes=(),modes=(),frames=1):
    filters,label,_=build_video_track_layers(layers,W,H,30,[],matte_specs=mattes,blend_modes=modes)
    graph=Path(tmp_path)/'visual.ffgraph';graph.write_text(';'.join(filters),encoding='utf-8')
    args=[shutil.which('ffmpeg'),'-v','error','-filter_complex_threads','1']
    for source in sources:args.extend(['-f','lavfi','-i',source])
    args.extend(['-filter_complex_script',str(graph),'-map','['+label+']','-frames:v',str(frames),'-pix_fmt','rgb24','-f','rawvideo','-'])
    process=subprocess.run(args,capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0,process.stderr
    assert len(process.stdout)==frames*W*H*3
    return np.frombuffer(process.stdout,dtype=np.uint8).reshape(frames,H,W,3)


def color(value):return f'color={value}:s={W}x{H}:r=30:d=1'


def test_chroma_and_mask_intersect_instead_of_restoring_removed_green(tmp_path):
    top=spec(1,mask=dict(x=0,y=0,w=64,h=64),chromaKey=dict(color='0x00FF00',similarity=.1,blend=0,suppress=False))
    image=pixels(tmp_path,[[spec(0)],[top]],[color('blue'),color('0x00ff00')+',drawbox=x=20:y=20:w=20:h=20:color=red:t=fill'])[0]
    assert image[10,10,2]>245 and image[10,10,1]<5
    assert image[30,30,0]>245 and image[30,30,2]<5
    assert image[10,80,2]>245


@pytest.mark.parametrize('shape,inside,outside',[
    ('rectangle',(24,24),(70,50)),('ellipse',(24,24),(4,4)),
    ('pen',(24,20),(80,50)),('freehand',(24,20),(80,50))])
def test_four_manual_shapes_reveal_lower_track(tmp_path,shape,inside,outside):
    mask=dict(shape=shape,x=8,y=8,w=32,h=32,points=[(8,8),(48,8),(24,48)])
    image=pixels(tmp_path,[[spec(0)],[spec(1,mask=mask)]],[color('blue'),color('red')])[0]
    x,y=inside;assert image[y,x,0]>245
    x,y=outside;assert image[y,x,2]>245


@pytest.mark.parametrize('mode,invert',[('alpha',False),('luma',False),('luma',True)])
def test_track_matte_sources_are_consumed_and_preserve_native_alpha(tmp_path,mode,invert):
    source=color('black@0')+',format=rgba,drawbox=x=0:y=0:w=48:h=64:color=white@1:t=fill:replace=1' if mode=='alpha' else color('black')+',drawbox=x=0:y=0:w=48:h=64:color=white:t=fill'
    image=pixels(tmp_path,[[spec(0)],[spec(1)],[spec(2)]],[color('blue'),color('red'),source],mattes=[None,dict(sourceIndex=2,mode=mode,invert=invert),None])[0]
    left,right=image[20,20],image[20,70]
    assert (left[2]>245 and right[0]>245) if invert else (left[0]>245 and right[2]>245)


def test_matte_intersects_existing_target_mask_and_transparent_luma_is_zero(tmp_path):
    source=color('white@0')+',format=rgba,drawbox=x=0:y=0:w=48:h=64:color=white@1:t=fill:replace=1'
    image=pixels(tmp_path,[[spec(0)],[spec(1,mask=dict(x=0,y=0,w=24,h=64))],[spec(2)]],
        [color('blue'),color('red'),source],mattes=[None,dict(sourceIndex=2,mode='luma'),None])[0]
    assert image[20,10,0]>245 and image[20,36,2]>245 and image[20,70,2]>245


def test_one_matte_can_feed_two_targets_without_unconnected_outputs(tmp_path):
    configs=[None,dict(sourceIndex=3,mode='luma'),dict(sourceIndex=3,mode='alpha'),None]
    image=pixels(tmp_path,[[spec(0)],[spec(1)],[spec(2)],[spec(3)]],
        [color('blue'),color('red'),color('green'),color('white')],mattes=configs)[0]
    assert image[20,20,1]>100 and image[20,20,0]<5


def test_empty_inverted_matte_reveals_the_target(tmp_path):
    image=pixels(tmp_path,[[spec(0)],[spec(1)],[]],[color('blue'),color('red')],
        mattes=[None,dict(sourceIndex=2,mode='alpha',invert=True),None])[0]
    assert image[20,20,0]>245 and image[20,20,2]<5


def test_blend_splits_top_alpha_and_keeps_empty_gaps_transparent(tmp_path):
    top=spec(1);top.update(duration=.3,timelineStart=.2)
    image=pixels(tmp_path,[[spec(0)],[top]],[color('blue'),color('gray')],modes=['normal','multiply'],frames=30)
    assert image[10,20,20,0]<5 and 110<image[10,20,20,2]<145
    assert image[24,20,20,2]>245 and image[0,20,20,2]>245 and image[15,20,20,2]>245


def test_mask_space_matches_canvas_and_disable_is_persistent():
    mask=normalize_mask(dict(enabled=False,x=1000,y=500,w=2500,h=1000),3840,2160)
    assert mask['w']==2500 and not mask['enabled']
    scaled=scale_mask(mask,3840,2160,1920,1080)
    assert (scaled['x'],scaled['y'],scaled['w'],scaled['h'])==(500,250,1250,500)
    assert not normalize_chroma_key(dict(enabled=False))['enabled']


def test_upscale_keeps_feather_appearance_instead_of_reclamping_scaled_radius(tmp_path):
    from editor_core.mask_graph import mask_alpha_filters
    raw=dict(x=80,y=60,w=160,h=120,feather=100)
    centers=[]
    for w,h,mask in [(320,240,raw),(960,720,scale_mask(raw,320,240,960,720))]:
        graph=Path(tmp_path)/'feather.ffgraph';graph.write_text(';'.join(mask_alpha_filters(mask,w,h,out_label='[out]')),encoding='utf-8')
        output=subprocess.run([shutil.which('ffmpeg'),'-v','error','-filter_complex_threads','1','-filter_complex_script',str(graph),'-map','[out]','-frames:v','1','-pix_fmt','gray','-f','rawvideo','-'],capture_output=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW).stdout
        image=np.frombuffer(output,np.uint8).reshape(h,w);centers.append(int(image[h//2,w//2]))
    assert abs(centers[1]-centers[0])<=3,centers


def test_inverted_half_opacity_mask_has_zero_inside_and_half_alpha_outside(tmp_path):
    top=spec(1,mask=dict(x=0,y=0,w=48,h=64,invert=True,opacity=.5))
    image=pixels(tmp_path,[[spec(0)],[top]],[color('blue'),color('red')])[0]
    assert image[20,20,0]<2 and image[20,20,2]>245
    assert abs(int(image[20,70,0])-127)<4 and abs(int(image[20,70,2])-127)<4


def test_transform_moves_scales_and_fades_the_keyed_result_without_black_corners(tmp_path):
    top=spec(1,chromaKey=dict(color='0x00ff00',similarity=.1,blend=0,suppress=False),
        visualTransform=dict(rotation=90,opacity=.5))
    image=pixels(tmp_path,[[spec(0)],[top]],
        [color('blue'),color('0x00ff00')+',drawbox=x=24:y=16:w=48:h=32:color=red:t=fill'])[0]
    assert image[10,10,2]>245 and image[10,10,0]<5
    assert abs(int(image[30,48,0])-127)<4 and abs(int(image[30,48,2])-127)<4
    top['chromaKey']={};top['visualTransform']=dict(scale=.5,x=.125)
    image=pixels(tmp_path,[[spec(0)],[top]],[color('blue'),color('red')])[0]
    assert image[30,45,0]>245 and image[10,10,2]>245 and image[30,90,2]>245


def test_crop_does_not_recenter_or_zoom_the_remaining_picture(tmp_path):
    top=spec(1,visualTransform=dict(left=.25))
    image=pixels(tmp_path,[[spec(0)],[top]],[color('blue'),color('red')])[0]
    assert image[20,10,2]>245 and image[20,30,0]>245 and image[20,90,0]>245


def test_offset_layer_uses_clip_local_frames_instead_of_advancing_source_during_gap(tmp_path):
    source=f'color=red:s={W}x{H}:r=30:d=0.3[r];color=green:s={W}x{H}:r=30:d=0.7[g];[r][g]concat=n=2:v=1:a=0'
    top=spec(1);top.update(duration=.6,timelineStart=.4)
    image=pixels(tmp_path,[[spec(0)],[top]],[color('blue'),source],frames=30)
    assert image[15,20,20,0]>245 and image[15,20,20,1]<5
    assert image[24,20,20,1]>100 and image[24,20,20,0]<5


def test_matte_routes_use_shared_history_and_refuse_cycles_missing_sources_and_locked_tracks(tmp_path):
    suite=create_suite(tmp_path/'data');pid=suite.create_project(ProjectCreate(name='Matte'))['projectId']
    manager=EditCommandManager(suite,TaskHistory())
    try:
        project=suite.add_track(pid,TrackCreate(expectedRevision=suite.get_project(pid)['revision'],kind='video'))
        source=next(t['trackId'] for t in project['tracks'] if t['kind']=='video' and t['trackId']!='video')
        manager.execute(pid,SetTrackFieldsCommand(track_id='video',fields={'trackMatte':dict(sourceTrackId=source,mode='luma')}))
        assert layer_mattes([t for t in suite.get_project(pid)['tracks'] if t['kind']=='video'])[0]['sourceIndex']==1
        before=suite.get_project(pid)
        with pytest.raises(EditorSuiteError,match='ciclo'):
            suite.patch_track(pid,source,TrackPatch(expectedRevision=before['revision'],trackMatte=dict(sourceTrackId='video')))
        assert suite.get_project(pid)==before
        with pytest.raises(EditorSuiteError,match='referências'):
            suite.remove_track(pid,source,before['revision'])
        manager.undo(pid);assert not next(t for t in suite.get_project(pid)['tracks'] if t['trackId']=='video').get('trackMatte')
        manager.redo(pid);assert next(t for t in suite.get_project(pid)['tracks'] if t['trackId']=='video')['trackMatte']['sourceTrackId']==source
        revision=suite.get_project(pid)['revision']
        suite.patch_track(pid,'video',TrackPatch(expectedRevision=revision,locked=True))
        before=suite.get_project(pid)
        with pytest.raises(EditorSuiteError,match='Destrave'):
            suite.patch_track(pid,'video',TrackPatch(expectedRevision=before['revision'],clearTrackMatte=True))
        with pytest.raises(EditorSuiteError,match='não existe'):
            suite.patch_track(pid,source,TrackPatch(expectedRevision=before['revision'],trackMatte=dict(sourceTrackId='missing')))
        assert suite.get_project(pid)==before
    finally:shutdown_suite(suite)
