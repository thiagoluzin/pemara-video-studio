"""Exact rendered envelope samples, independent of audio frame/block sizes."""
import json
import subprocess
import shutil
import numpy as np
import pytest

from editor_core.audio_automation import volume_filter, normalize_volume_points
from editor_core.keyframes import value_at


def apply(tmp_path,points,source,rate=48000):
    source=np.asarray(source,dtype='<f4')
    channels=1 if source.ndim==1 else source.shape[1]
    graph=tmp_path/'gain.ffgraph'
    graph.write_text('[0:a]'+volume_filter(points,len(source)/rate)+'[out]',encoding='utf-8')
    process=subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','f32le','-ar',str(rate),'-ac',str(channels),'-i','pipe:0',
        '-filter_complex_script',str(graph),'-map','[out]','-f','f32le','pipe:1'],input=source.tobytes(),capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0,process.stderr
    return np.frombuffer(process.stdout,dtype='<f4').reshape(source.shape)


@pytest.mark.ffmpeg
@pytest.mark.parametrize('kind',['linear','hold','hold-next','bezier','ease-in','ease-out','ease-in-out','auto-bezier','continuous-bezier'])
def test_each_interpolation_matches_core_at_every_sample_and_keeps_stereo(tmp_path,kind):
    points=[{'t':.013,'v':.1,'type':kind,'out':.4}, {'t':.103,'v':.8,'type':kind,'in':-.2}, {'t':.287,'v':.3,'type':'linear'}]
    source=np.tile([.25,-.5],(16000,1));actual=apply(tmp_path,points,source)
    normalized=normalize_volume_points(points)
    envelope=np.array([value_at(normalized,i/48000) for i in range(len(source))])
    expected=source*envelope[:,None]
    assert np.max(abs(actual-expected))<.000001


@pytest.mark.ffmpeg
def test_one_frame_60fps_pulse_survives_and_hold_has_no_early_ramp_or_block_delay(tmp_path):
    source=np.full(24000,.25)
    points=[{'t':0,'v':0},{'t':1/60,'v':1},{'t':2/60,'v':0},{'t':.5,'v':0}]
    actual=apply(tmp_path,points,source)
    assert actual[800]==pytest.approx(.25,abs=1e-7) and np.max(abs(actual[1600:]))<1e-7
    hold=[{'t':0,'v':0,'type':'hold'},{'t':.103,'v':1},{'t':.5,'v':1}]
    actual=apply(tmp_path,hold,source)
    assert np.max(abs(actual[:4944]))==0 and np.min(actual[4944:])==.25


@pytest.mark.ffmpeg
def test_one_point_retains_six_channels_and_exact_sample_count(tmp_path):
    source=np.tile([.1,.2,.3,.4,.5,.6],(2000,1))
    actual=apply(tmp_path,[{'t':.1,'v':.5}],source)
    assert np.max(abs(actual-source*.5))<1e-7


@pytest.mark.ffmpeg
def test_many_knots_use_balanced_expression_without_losing_last_segment(tmp_path):
    points=[{'t':i/2000,'v':(i%2)*.5,'type':'linear'} for i in range(601)]
    source=np.full(16000,.25)
    actual=apply(tmp_path,points,source)
    target=np.interp(np.arange(len(source))/48000,[p['t'] for p in points],[p['v'] for p in points])*.25
    assert np.max(abs(actual-target))<1e-7


def test_malformed_nonfinite_points_are_ignored_and_aliases_use_core_types():
    raw=json.loads('[{"t":0,"v":1,"type":"ease"},{"t":1,"v":0}]')
    assert normalize_volume_points(raw)[0]['type']=='ease-in-out'
    raw.extend([{'t':float('nan'),'v':1},{'t':1,'v':float('inf')},{'t':10**1000,'v':1}])
    assert len(normalize_volume_points(raw))==2


@pytest.mark.ffmpeg
@pytest.mark.parametrize('track_gain,automated,expected',[(0,True,0),(.25,True,.0025),(4,True,.04),(4,False,.16)])
def test_track_fader_is_independent_of_clip_automation_and_static_product_is_not_capped(tmp_path,track_gain,automated,expected):
    from editor_core.render_graph import build_audio_sources
    spec=dict(input=0,sourceStart=0,duration=.1,volume=4,trackVolume=track_gain)
    if automated:spec['volumeKeyframes']=[{'t':0,'v':1},{'t':.1,'v':1}]
    filters,labels=build_audio_sources([spec]);graph=tmp_path/'track.ffgraph';graph.write_text(';'.join(filters),encoding='utf-8')
    source=np.full(4800,.01,dtype='<f4')
    process=subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','f32le','-ar','48000','-ac','1','-i','pipe:0','-filter_complex_script',str(graph),'-map','['+labels[0]+']','-f','f32le','-'],input=source.tobytes(),capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0,process.stderr
    actual=np.frombuffer(process.stdout,dtype='<f4');assert len(actual)==len(source)
    assert np.max(abs(actual-expected))<1e-7
