"""Independent chains share one clock while each internal fade keeps its own samples."""
import pytest
from editor_core.render_graph import has_free_overlap,clip_chain_timing,build_video_graph,transition_chain_ranges
from editor_core.group_composition import sequence_source_clock
from editor_core.composition_views import project_composition_members


def scene(offset=0,composed=False):
    return [dict(input=i,kind='video',track='video',trackId='video',clipId=str(i),timelineStart=offset+t,
                 sourceStart=0,sourceEnd=d,duration=d,speed=1,
                 **(dict(transitionIn={'type':'fade','duration':.5},**({'transitionClock':'composed'} if composed else {})) if i==2 else {}))
            for i,(t,d) in enumerate([(0,5),(1,2),(3,2)])]


@pytest.mark.parametrize('offset',[0,2])
@pytest.mark.parametrize('composed',[False,True])
def test_mixed_clock_preserves_free_start_and_internal_transition_alignment(offset,composed):
    clips=scene(offset,composed)
    assert transition_chain_ranges(clips)==[(0,1),(1,3)] and has_free_overlap(clips)
    joins,total=clip_chain_timing(clips)
    assert joins==[(0,0),(1,1),(3,3.5) if composed else (2.5,3)]
    assert total==offset+5
    assert sequence_source_clock(dict(clips=clips,tracks=[dict(kind='video',trackId='video')])).duration==total
    filters,label,actual=build_video_graph(clips,320,240,30)
    assert label and actual==total and any('xfade=transition=fade:duration=0.500000' in f for f in filters)


def test_later_independent_fade_chain_does_not_concatenate_after_the_overlapped_stream():
    clips=scene();clips[1].update(timelineStart=7);clips[2].update(timelineStart=9)
    # Extra independent clip overlaps only the first, so the later fade must stay at7.
    extra=dict(clips[0],input=3,clipId='extra',timelineStart=1,duration=2,sourceEnd=2)
    clips=[clips[0],extra,*clips[1:]]
    joins,total=clip_chain_timing(clips)
    assert joins==[(0,0),(1,1),(7,7),(8.5,9)] and total==10.5


def test_single_fade_chain_keeps_legacy_concat_and_has_no_free_overlap():
    clips=scene()[1:]
    assert not has_free_overlap(clips) and transition_chain_ranges(clips)==[(0,2)]
    assert clip_chain_timing(clips)==([(0,0),(1.5,2)],4.5)


def test_mapped_contributors_keep_the_underlay_and_both_sides_of_the_internal_fade():
    from tests.test_composition_views import project
    p=project(dict(sourceStart=0,sourceEnd=5,duration=5))
    p['compositionGroups'][0]['sourceCanvasDuration']=5
    a,b=p['clips'];a.update(timelineStart=10,duration=5,sourceStart=5,sourceEnd=10)
    b.update(timelineStart=11,duration=2,sourceStart=20,sourceEnd=22);b.pop('transitionIn');b.pop('transitionClock')
    c=dict(b,clipId='c',assetId='real-c',timelineStart=13,sourceStart=24,sourceEnd=26,transitionIn={'type':'fade','duration':.5})
    p['clips'].append(c);model=project_composition_members(p,'g');views={v.member_id:v for v in model.views}
    assert (model.output_start,model.output_end)==(10,15)
    assert [(views[k].output_start,views[k].output_end) for k in ('a','b','c')]==[(10,15),(11,13),(12.5,14.5)]
    assert not any(v.held_contributor for v in model.views)


def test_composed_rgb_source_is_not_subsampled_before_the_output_color_matrix():
    clips=[dict(scene()[0],composedSource=True)]
    filters,_,_=build_video_graph(clips,320,240,30)
    assert any('format=rgba' in f for f in filters)
    assert not any('format=yuv420p' in f for f in filters)
