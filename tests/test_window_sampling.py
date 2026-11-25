"""Retained-clock source lookup is lazy and matches dense sampled lookup."""
from bisect import bisect_left
from fractions import Fraction
import math

import pytest

from editor_core.frame_sampling import FrameSampleMap,IndexedFrameSampleMap
from editor_core.video_sampling import ensure_sampling_window,stretch_sampling_window
from editor_core.timeline import TimelineMixin
from editor_core.render_graph import build_video_graph


class Index:
    time_base=Fraction(1,1000)
    def __init__(self,pts):self.pts=pts;self.count=len(pts)
    def lower_bound(self,point):return bisect_left(self.pts,point)
    def pts_at(self,ordinal):
        if not 0<=ordinal<self.count:raise ValueError('Ordinal fora da fonte.')
        return self.pts[ordinal]


@pytest.mark.parametrize('mode',['cut-rate','reverse-extended','freeze'])
def test_dense_and_lazy_maps_retain_the_same_source_identity(mode):
    pts=tuple(Fraction(round(i*1000/30),1000) for i in range(120) if i%5!=2)
    c=dict(track='video',sourceStart=.2,sourceEnd=3.8,duration=3.6,speed=1.3,
           reverse=mode=='reverse-extended',freeze=mode=='freeze')
    ensure_sampling_window(c)
    if mode=='cut-rate':
        TimelineMixin._trim_source_window(None,c,.816666,1.8)
        stretch_sampling_window(c,1.25);c['speed']*=1.25
    elif mode=='reverse-extended':TimelineMixin._trim_source_window(None,c,-.1,3.6/1.3+.1)
    dense=FrameSampleMap.from_clip(c,pts,source_time_base=Index.time_base,output_fps=30,source_duration=4)
    lazy=IndexedFrameSampleMap.from_clip(c,Index(pts),output_fps=30,source_duration=4)
    for i in range(math.ceil(lazy.output_duration*30)):
        point=Fraction(i,30)
        if point<lazy.output_duration:assert dense.source_pts_at(point)==lazy.source_pts_at(point)


def test_retained_map_requires_physical_duration_instead_of_guessing_eof():
    c=dict(track='video',sourceStart=0,sourceEnd=1,duration=1,speed=1);ensure_sampling_window(c)
    with pytest.raises(ValueError,match='duração física'):
        IndexedFrameSampleMap.from_clip(c,Index((Fraction(0),Fraction(1,2))),output_fps=30)


def test_lazy_lookup_does_not_materialize_a_large_frame_list():
    class LargeIndex:
        time_base=Fraction(1,30000);count=10_000_000;reads=0
        def lower_bound(self,point):return min(self.count,max(0,math.ceil(point*30)))
        def pts_at(self,ordinal):
            self.reads+=1
            assert 0<=ordinal<self.count
            return Fraction(ordinal,30)
    index=LargeIndex();c=dict(track='video',sourceStart=100000,sourceEnd=100010,duration=10,speed=1)
    ensure_sampling_window(c);TimelineMixin._trim_source_window(None,c,.5,8)
    lazy=IndexedFrameSampleMap.from_clip(c,index,output_fps=30,source_duration=index.count/30)
    assert lazy.source_ordinal_at(2)==3_000_075
    assert index.reads<100 and len(lazy.spans)==1


@pytest.mark.parametrize('speed',[1.0000005,1.00000004])
def test_plain_map_applies_the_same_near_unity_retime_as_video(speed):
    pts=(Fraction(0),Fraction(105,100),Fraction(12,10))
    c=dict(sourceStart=0,sourceEnd=2,duration=2,speed=speed)
    dense=FrameSampleMap.from_clip(c,pts,source_time_base=Fraction(1,1000000),output_fps=30)
    index=Index(pts);index.time_base=Fraction(1,1000000)
    lazy=IndexedFrameSampleMap.from_clip(c,index,output_fps=30)
    assert dense.source_pts_at(Fraction(31,30))==Fraction(105,100)
    assert lazy.source_pts_at(Fraction(31,30))==Fraction(105,100)


def test_retimed_window_keeps_its_last_frame_quota_at_eof():
    c=dict(track='video',sourceStart=.2,sourceEnd=2.8,duration=2.6,speed=1)
    ensure_sampling_window(c);TimelineMixin._trim_source_window(None,c,.816666,2.6)
    factor=1.783334/1.2;stretch_sampling_window(c,factor);c['speed']=factor
    graph,_,_=build_video_graph([dict(c,input=0,sourceLimit=3)],854,480,30)
    assert 'eof_action=pass' in ';'.join(graph)
    assert 'trim=start_frame=25:end_frame=61' in ';'.join(graph)
