"""ROOT is chronological; a source view must follow the Program clock map."""
import copy
import uuid
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.group_composition import composition_context,sequence_source_clock
from editor_core.composition_views import composition_view_model,composition_view_point,composition_member_clock_point,resolve_composition_view
from editor_core.render_graph import to_output_time
from editor_core.temporal_map import ClipTimeMap

suite=shared_suite


def seed(suite,mode='forward',long=False):
    pid,t,_=fixture(suite,mode);p=suite._load_project(pid);g=p['compositionGroups'][0]
    lane=copy.deepcopy(next(x for x in p['tracks'] if x['trackId']=='video'))
    lane.update(trackId='clock_v2',name='Clock V2',index=len(p['tracks']));p['tracks'].append(lane)
    g['parent']['trackId']='clock_v2'
    if long:g['sourceCanvasDuration']=8;g['parent'].update(sourceEnd=5.5,duration=5)
    for start in (0,2):
        c=copy.deepcopy(p['clips'][0]);c.update(clipId=uuid.uuid4().hex,timelineStart=start,sourceStart=start,sourceEnd=start+2,duration=2)
        c.pop('compositionGroupIds',None)
        if start:c['transitionIn']=dict(type='fade',duration=.3)
        p['clips'].append(suite._normalize_clip(p,{},existing=c))
    suite._save_project(p);t.refresh();return pid,t,g['groupId']


@pytest.mark.parametrize('mode,point',[('forward',2.5),('reverse',2.5),('ramp',2.01)])
def test_upper_composition_view_and_point_follow_program_across_root_cut(suite,mode,point):
    pid,t,gid=seed(suite,mode)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0];members=[c for c in p['clips'] if c.get('compositionGroupIds')]
        _child,parent=composition_context(g,members);clock=sequence_source_clock(p)
        expected=ClipTimeMap.from_clip(parent).source_at(to_output_time(point,clock.time_map))
        model=composition_view_model(p,gid);rows=[v for v in model['views'] if v['timelineStart']<=point<v['timelineEnd']]
        assert len(rows)==1
        row=rows[0];read=composition_view_point(p,gid,row['viewId'],point,model['contextToken'])
        assert read['sourceTime']==pytest.approx(expected,abs=1e-7)
        view=resolve_composition_view(p,gid,row['viewId'],model['contextToken'])
        assert composition_member_clock_point(p,view,point)['memberOutputTime']==pytest.approx(read['memberOutputTime'],abs=1e-7)
        assert row['programEnd']>row['programStart']
    finally:t.deleteLater()


def test_split_uses_visible_frame_and_history_without_changing_root_fade(suite):
    pid,t,gid=seed(suite)
    try:
        p=suite._load_project(pid);model=composition_view_model(p,gid)
        row=next(v for v in model['views'] if v['timelineStart']<=2.5<v['timelineEnd'])
        root_before=copy.deepcopy([c for c in p['clips'] if not c.get('compositionGroupIds')])
        assert t.splitCompositionView(row['clipId'],row['viewId'],2.5,model['contextToken'])
        after=suite._load_project(pid);head=next(c for c in after['clips'] if c['clipId']==row['clipId'])
        assert head['sourceEnd']==pytest.approx(2.7)
        assert [c for c in after['clips'] if not c.get('compositionGroupIds')]==root_before
        assert t.undoLast().get('ok') and suite._load_project(pid)['compositionGroups']==p['compositionGroups']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


def test_owner_and_transport_include_upper_layer_tail_on_chronological_clock(suite):
    pid,t,gid=seed(suite,long=True)
    try:
        owner=next(g for g in t.compositionOwners if g['groupId']==gid)
        assert owner['timelineStart']==0 and owner['timelineEnd']==pytest.approx(5.3)
        assert owner['outputDuration']==5 and t.duration==pytest.approx(5.3)
        assert suite.get_project(pid)['duration']==pytest.approx(5)
    finally:t.deleteLater()


def test_copy_merges_program_aliases_but_keeps_the_selected_source(suite):
    pid,t,gid=seed(suite)
    try:
        p=suite._load_project(pid);cid=max((c for c in p['clips'] if c.get('compositionGroupIds')),key=lambda c:c['timelineStart'])['clipId']
        original=composition_view_model(p,gid);assert len([v for v in original['views'] if v['clipId']==cid])==2
        t.selectClip(cid);assert t.copySelected() and t.pasteAt(5)
        after=suite._load_project(pid);new=next(g for g in after['compositionGroups'] if g['groupId']!=gid)
        model=composition_view_model(after,new['groupId'])
        assert (model['timelineStart'],model['timelineEnd'])==pytest.approx((5,6.5))
        assert (model['programStart'],model['programEnd'])==pytest.approx((4.7,6.2))
        assert len(model['views'])==1 and model['views'][0]['sourceStart']==2 and model['views'][0]['sourceEnd']==3.5
    finally:t.deleteLater()


@pytest.mark.parametrize('second',[False,True])
def test_root_incoming_is_not_reassociated_on_partial_copy(suite,second):
    from editor_core.render_graph import normalize_transition
    pid,t,_=fixture(suite)
    try:
        p=suite._load_project(pid);g=p['compositionGroups'][0]
        g['timelineOrigin']=2;g['parent']['timelineStart']=2;g['parent']['transitionIn']=normalize_transition(dict(type='fade',duration=.3))
        for c in p['clips']:c['timelineStart']+=2
        bg=copy.deepcopy(p['clips'][0]);bg.update(clipId=uuid.uuid4().hex,timelineStart=0);bg.pop('compositionGroupIds')
        p['clips'].append(bg);suite._save_project(p);t.refresh()
        cid=(max if second else min)((c for c in p['clips'] if c.get('compositionGroupIds')),key=lambda c:c['timelineStart'])['clipId']
        t.selectClip(cid);disk=suite._project_path(pid).read_bytes()
        assert t.copySelected()
        assert suite._project_path(pid).read_bytes()==disk
        if second:
            assert t.pasteAt(6)
            q=suite._load_project(pid);new=next(a for a in q['compositionGroups'] if a['groupId']!=g['groupId'])
            assert not new['parent'].get('transitionIn')
            model=composition_view_model(q,new['groupId']);assert (model['timelineStart'],model['timelineEnd'])==pytest.approx((6,7.5))
        else:
            assert t.pasteAt(6)
            q=suite._load_project(pid);new=next(a for a in q['compositionGroups'] if a['groupId']!=g['groupId'])
            model=composition_view_model(q,new['groupId'])
            assert (model['timelineStart'],model['timelineEnd'])==pytest.approx((6,7.5))
            assert len(model['views'])==1
            assert len(new['sequence']['compositionGroups'])==1
            assert new['sequence']['compositionGroups'][0]['parent']['transitionIn']
            assert not new['parent']['transitionIn']
            originals=(p['clips'],p['compositionGroups'])
            assert t.undoLast().get('ok')
            undo=suite._load_project(pid);assert (undo['clips'],undo['compositionGroups'])==originals
            assert t.redoLast().get('ok')
            redo=suite._load_project(pid);assert (redo['clips'],redo['compositionGroups'])==(q['clips'],q['compositionGroups'])
    finally:t.deleteLater()


def test_move_across_root_alias_keeps_grabbed_frame_and_undo(suite):
    pid,t,gid=seed(suite)
    try:
        p=suite._load_project(pid);model=composition_view_model(p,gid)
        cid=max((c for c in p['clips'] if c.get('compositionGroupIds')),key=lambda c:c['timelineStart'])['clipId']
        row=next(v for v in model['views'] if v['clipId']==cid and v['timelineStart']<=1.8<v['timelineEnd'])
        t.selectClip(cid);t.setSnapEnabled(False)
        assert t.compositionDragBegin(cid,row['viewId'],model['contextToken'],'move',1.8)
        disk=suite._project_path(pid).read_bytes();t.dragTo(row['timelineStart']+.4)
        assert suite._project_path(pid).read_bytes()==disk and t.dragCommit()
        after=suite._load_project(pid);clip=next(c for c in after['clips'] if c['clipId']==cid)
        assert clip['timelineStart']==pytest.approx(2.1)
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==p['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


def test_drop_uses_program_position_of_requested_root_alias(suite):
    from tests.test_composition_source_drop import target
    pid,t,gid=seed(suite)
    try:
        row=target(suite,pid,t);plan=t.previewAssetDrop(row['trackId'],'drop_new',2.2)
        assert plan['valid'],plan
        assert (plan['timelineStart'],plan['duration'])==pytest.approx((2.2,.4))
        assert t.commitAssetDrop(plan)
        p=suite._load_project(pid);clip=next(c for c in p['clips'] if c['assetId']=='drop_new')
        assert clip['timelineStart']==pytest.approx(2.4)
        view=next(v for v in composition_view_model(p,gid)['views'] if v['clipId']==clip['clipId'] and abs(v['timelineStart']-2.2)<1e-7)
        assert (view['programStart'],view['programEnd'])==pytest.approx((1.9,2.3))
    finally:t.deleteLater()


def test_exact_root_breakpoint_uses_program_branch_even_from_left_view(suite):
    pid,t,gid=seed(suite)
    try:
        p=suite._load_project(pid);model=composition_view_model(p,gid)
        row=next(v for v in model['views'] if abs(v['timelineEnd']-2)<1e-7)
        point=t.compositionViewPoint(row['clipId'],row['viewId'],2,model['contextToken'])
        assert point['ok'] and point['sourceTime']==pytest.approx(2.2)
        assert t.splitCompositionView(row['clipId'],row['viewId'],2,model['contextToken'])
        head=next(c for c in suite._load_project(pid)['clips'] if c['clipId']==row['clipId'])
        assert head['sourceEnd']==pytest.approx(2.2)
        root_before=[c for c in p['clips'] if not c.get('compositionGroupIds')]
        root_after=[c for c in suite._load_project(pid)['clips'] if not c.get('compositionGroupIds')]
        assert root_after==root_before
    finally:t.deleteLater()
