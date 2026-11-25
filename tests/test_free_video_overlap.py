"""Free same-lane positions are layers, not an implicit append operation."""
import copy
import pytest
from editor_core.render_graph import has_free_overlap,clip_chain_timing,build_video_graph
from editor_core.group_composition import sequence_source_clock
from editor_core.composition_views import project_composition_members
from tests.test_composition_views import project
from tests.test_composition_owner import suite as shared_suite
from tests.test_composition_view_edits import fixture

suite=shared_suite


def specs(start=1,first_duration=3):
    return [dict(input=0,kind='video',track='video',trackId='video',clipId='a',timelineStart=0,sourceStart=0,sourceEnd=first_duration,duration=first_duration,speed=1),
            dict(input=1,kind='video',track='video',trackId='video',clipId='b',timelineStart=start,sourceStart=0,sourceEnd=3,duration=3,speed=1)]


@pytest.mark.parametrize('start,longest,expected',[(1,3,4),(0,3,3),(1,8,8),(3,3,6)])
def test_overlap_clock_keeps_requested_positions_and_the_longest_tail(start,longest,expected):
    clips=specs(start,longest);before=copy.deepcopy(clips)
    assert has_free_overlap(clips)==(start<longest)
    joins,total=clip_chain_timing(clips)
    assert total==expected and joins[1]==(start,start)
    assert sequence_source_clock(dict(clips=clips,tracks=[dict(trackId='video',kind='video')])).duration==expected
    filters,label,duration=build_video_graph(clips,320,240,30)
    assert duration==expected and label and filters and clips==before
    labels=[]
    import re
    for f in filters:
        labels.extend(re.findall(r'\[([^\[\]]+)\]$',f))
    assert len(labels)==len(set(labels))


def test_legacy_implicit_positions_and_explicit_transition_keep_their_existing_chain():
    clips=specs();clips[1]['transitionIn']={'type':'fade','duration':.5}
    assert not has_free_overlap(clips)
    implicit=[{k:v for k,v in c.items() if k!='timelineStart'} for c in specs()]
    assert not has_free_overlap(implicit) and clip_chain_timing(implicit)[1]==6


def test_composed_views_keep_both_overlapping_contributors_and_no_fabricated_hold():
    p=project(dict(sourceStart=0,sourceEnd=4,duration=4))
    p['compositionGroups'][0]['sourceCanvasDuration']=4
    p['clips'][0].update(timelineStart=10,sourceStart=5,sourceEnd=8,duration=3)
    p['clips'][1].update(timelineStart=11,sourceStart=20,sourceEnd=23,duration=3)
    p['clips'][1].pop('transitionIn');p['clips'][1].pop('transitionClock')
    model=project_composition_members(p,'g')
    assert (model.output_start,model.output_end)==(10,14)
    views={v.member_id:v for v in model.views}
    assert (views['a'].output_start,views['a'].output_end)==(10,13)
    assert (views['b'].output_start,views['b'].output_end)==(11,14)
    assert not any(v.held_contributor for v in model.views)


def test_pasted_owner_has_stable_priority_above_existing_owner_and_history_restores_it(suite):
    pid,timeline,_=fixture(suite)
    try:
        before=suite._load_project(pid);gid=before['compositionGroups'][0]['groupId'];assert timeline.selectComposition(gid)
        assert timeline.copySelected() and timeline.pasteAt(0)
        after=suite._load_project(pid);clone=next(g for g in after['compositionGroups'] if g['groupId']!=gid)
        assert clone['parent']['order']>int(before['compositionGroups'][0]['parent'].get('order') or 0)
        assert timeline.duration==3
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==before['compositionGroups']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['compositionGroups']==after['compositionGroups']
    finally:timeline.deleteLater()
