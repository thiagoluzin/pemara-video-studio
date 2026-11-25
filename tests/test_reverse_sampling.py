"""Reverse extension retains its body clock and merges only outside handles."""
import pytest

from editor_core.video_sampling import ensure_sampling_window,sampling_window
from editor_core.timeline import TimelineMixin
from editor_core.reverse_sampling import expanded_reverse_input
from editor_core.render_graph import build_video_graph


@pytest.mark.parametrize('head,tail,branches',[(-.4,1.6/1.3,2),(0,2,2),(-.4,2,3)])
def test_reverse_expansion_keeps_the_original_trim_separate(head,tail,branches):
    c=dict(track='video',sourceStart=1.2,sourceEnd=2.8,duration=1.6,speed=1.3,reverse=True)
    ensure_sampling_window(c);TimelineMixin._trim_source_window(None,c,head,tail)
    w=sampling_window(c)
    filters,label=expanded_reverse_input(w,1.2,4,'0:v','test')
    graph=';'.join(filters)
    assert f'split={branches}' in graph
    assert 'trim=start=1.200000:duration=1.600000,reverse,settb=AVTB,setpts=PTS-STARTPTS' in graph
    assert f'interleave=nb_inputs={branches}:duration=longest[{label}]' in graph
    whole,_,_=build_video_graph([dict(c,input=0,sourceLimit=4,samplingReverseFirstPts=1.2)],320,240,30)
    whole=';'.join(whole)
    assert 'setpts=(PTS)/1.3' in whole and 'eof_action=pass' in whole
    assert 'tpad=stop_mode=clone:stop=' in whole


def test_reverse_expansion_does_not_invent_an_observed_pts():
    c=dict(track='video',sourceStart=1.2,sourceEnd=2.8,duration=1.6,speed=1.3,reverse=True)
    ensure_sampling_window(c);TimelineMixin._trim_source_window(None,c,-.4,1)
    with pytest.raises(ValueError,match='PTS original observado'):
        build_video_graph([dict(c,input=0,sourceLimit=4)],320,240,30)
