"""Root-clock edges edit the canonical member, not a projected fragment."""
import copy

import pytest

from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.composition_views import (composition_member_clock_point,editable_composition_view,
    composition_view_model,project_composition_members)
from editor_core.edit_commands import EditCommandManager,TrimCompositionViewCommand
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('mode,edge,root,expected_start,expected_duration',[
    ('forward','end',1,0,1.5),
    ('forward','start',.25,.75,1.25),
    ('reverse','end',2.5,1,1),
    ('reverse','start',2,0,1.5),
    ('ramp','end',.8,0,1.6),
    ('child-freeze','end',1,0,1.5),
])
def test_trim_in_root_clock_preserves_owner_and_shared_history(suite,mode,edge,root,expected_start,expected_duration):
    pid,timeline,cid=fixture(suite,mode)
    try:
        before=suite._load_project(pid);model=timeline.compositionMemberViews(cid)
        view=next(v for v in model['views'] if v['clipId']==cid)
        captured=timeline.beginCompositionTrimDialog(cid,view['viewId'],model['contextToken']);assert captured['ok']
        assert timeline.applyTemporalEdit(captured['token'],root,edge)
        after=suite._load_project(pid);clip=next(c for c in after['clips'] if c['clipId']==cid)
        assert clip['timelineStart']==pytest.approx(expected_start)
        from editor_core.render_graph import clip_output_duration
        assert clip_output_duration(clip)==pytest.approx(expected_duration)
        assert clip['frameSamplingWindow']['timing']['sourceStart']==0
        assert after['compositionGroups']==before['compositionGroups']
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['parent-lock','track-lock','stale','cancel','freeze'])
def test_trim_refusals_do_not_write(suite,reason):
    pid,timeline,cid=fixture(suite,'freeze' if reason=='freeze' else 'forward')
    try:
        if reason in ('parent-lock','track-lock'):
            p=suite._load_project(pid)
            if reason=='parent-lock':p['compositionGroups'][0]['parent']['locked']=True
            else:p['tracks'][0]['locked']=True
            suite._save_project(p);timeline.refresh()
        model=timeline.compositionMemberViews(cid);view=model['views'][0]
        captured=timeline.beginCompositionTrimDialog(view['clipId'],view['viewId'],model['contextToken'])
        if reason in ('parent-lock','track-lock','freeze'):assert not captured['ok']
        else:
            assert captured['ok']
            if reason=='cancel':timeline.endTemporalEdit(captured['token'])
            else:
                p=suite._load_project(pid);p['name']='new revision';suite._save_project(p)
            before=suite._load_project(pid);history=copy.deepcopy(get_history(suite).states(pid))
            assert not timeline.applyTemporalEdit(captured['token'],1,'end')
            assert suite._load_project(pid)==before and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()


@pytest.mark.parametrize('levels',[2,8])
def test_nested_parent_locks_and_root_clock_use_each_owners_definitions(suite,levels):
    # Construct a separate owner chain: no flattened root lookup of inner IDs.
    metadata={'tracks':[dict(trackId='v',kind='video')],'settings':dict(fps=30)};groups=[]
    for level in range(levels):
        group=dict(groupId=f'g{level}',timelineOrigin=10 if level==levels-1 else 0,windowMode='mapped',
            parent=dict(sourceStart=0,sourceEnd=2,duration=2,reverse=True,speed=2 if level==levels-1 else 1,trackId='v'),
            sequence=metadata)
        groups.append(group);metadata=dict(tracks=[dict(trackId='v',kind='video')],settings=dict(fps=30),compositionGroups=[group])
    project=dict(projectId='unit',activeSequenceId='unit',revision=1,tracks=[dict(trackId='v',kind='video')],
        compositionGroups=[groups[-1]],clips=[dict(clipId='member',assetId='media',timelineStart=10,
            track='video',trackId='v',sourceStart=5,sourceEnd=7,duration=2,compositionGroupIds=[g['groupId'] for g in groups])])
    model=composition_view_model(project,groups[-1]['groupId']);row=model['views'][0]
    view=editable_composition_view(suite,project,groups[-1]['groupId'],row['viewId'],model['contextToken'])
    for root in (10,10.25,10.75,11):
        point=composition_member_clock_point(project,view,root)
        assert point['memberOutputTime']==pytest.approx(view.member_time_at(root))
        assert point['reverseEdge']==bool(levels%2)
    groups[0]['parent']['locked']=True
    model=composition_view_model(project,groups[-1]['groupId'])
    with pytest.raises(Exception,match='travada'):
        editable_composition_view(suite,project,groups[-1]['groupId'],row['viewId'],model['contextToken'])


def test_root_edge_crosses_a_rate_knot_instead_of_extrapolating_the_visible_fragment(suite):
    pid,timeline,cid=fixture(suite,'ramp')
    try:
        project=suite._load_project(pid);model=timeline.compositionMemberViews(cid)
        row=next(v for v in model['views'] if v['clipId']==cid)
        view=next(v for v in project_composition_members(project,model['groupId']).views if v.view_id==row['viewId'])
        point=composition_member_clock_point(project,view,.8)
        assert point['memberOutputTime']==pytest.approx(1.6)
        EditCommandManager(suite,get_history(suite)).execute(pid,TrimCompositionViewCommand(
            group_id=model['groupId'],view_id=row['viewId'],context_token=model['contextToken'],at_seconds=.8))
        assert next(c for c in suite._load_project(pid)['clips'] if c['clipId']==cid)['sourceEnd']==1.6
    finally:timeline.deleteLater()


def test_noop_edge_does_not_persist_a_new_sampling_envelope_or_history(suite):
    pid,timeline,cid=fixture(suite)
    try:
        before=suite._project_path(pid).read_bytes();model=timeline.compositionMemberViews(cid)
        row=next(v for v in model['views'] if v['clipId']==cid)
        capture=timeline.beginCompositionTrimDialog(cid,row['viewId'],model['contextToken']);assert capture['ok']
        assert timeline.applyTemporalEdit(capture['token'],1.5,'end')
        assert suite._project_path(pid).read_bytes()==before
        assert get_history(suite).states(pid)['index']==0
    finally:timeline.deleteLater()
