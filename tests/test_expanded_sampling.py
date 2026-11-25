"""Extending the saved clock extrapolates endpoints without discarding identity."""
import copy

import pytest

from editor_core.timeline import TimelineMixin
from editor_core.temporal_map import ClipTimeMap
from editor_core.video_sampling import ensure_sampling_window,sampling_window,SamplingWindow,observed_forward_anchor
from editor_core.render_graph import build_video_graph


@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.parametrize('head,tail',[(-.4,1), (0,2.4),(-.4,2.4)])
def test_extended_map_keeps_original_anchor_and_endpoint_rates(reverse,head,tail):
    c=dict(track='video',sourceStart=2,sourceEnd=4,duration=2,speed=1,reverse=reverse,
           speedRamp=[dict(t=0,speed=2),dict(t=.2,speed=1)])
    base=ClipTimeMap.from_clip(c);ensure_sampling_window(c);original=copy.deepcopy(c['frameSamplingWindow']['timing'])
    TimelineMixin._trim_source_window(None,c,head,tail)
    w=sampling_window(c)
    assert w.timing==original and w.start==head and w.end==tail
    current=ClipTimeMap.from_clip(c)
    for t in (0,current.output_duration/2,current.output_duration):
        assert current.source_at(t)==pytest.approx(base.source_at(head+t,handles=True),abs=1e-6)
    expanded,lower=w.render_span()
    assert lower==min(0,head)
    assert ClipTimeMap.from_clip(expanded).output_duration==pytest.approx(max(base.output_duration,tail)-lower)
    filters,_,_=build_video_graph([dict(c,input=0,sourceLimit=8,samplingReverseFirstPts=2)],320,240,30)
    assert 'trim=start_frame=' in ';'.join(filters)
    TimelineMixin._trim_source_window(None,c,.1,current.output_duration-.1)
    assert sampling_window(c).timing==original


def test_forward_anchor_uses_observed_preroll_pts_after_timebase_rounding(monkeypatch):
    from fractions import Fraction
    from types import SimpleNamespace
    import editor_core.frame_index as module
    calls=[]
    class Probe:
        def __init__(self,ffprobe):
            assert ffprobe=='probe'
        def read(self,path,start,end):
            calls.append((path,start,end))
            return SimpleNamespace(time_base=Fraction(1,1000),
                decoder_pts=(Fraction(6,5),Fraction(1233,1000),Fraction(1267,1000)))
    monkeypatch.setattr(module,'BoundedFrameProbe',Probe)
    w=SamplingWindow(dict(sourceStart=1.2004,sourceEnd=2.8004,duration=1.6,speed=1.3),-.4,1,1.6/1.3)
    assert observed_forward_anchor('probe','source',w)==pytest.approx(1.2-.4*1.3)
    assert calls==[('source',1.2004,2.2004)]
