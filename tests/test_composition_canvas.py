"""A mapped source keeps its canvas when its live last contributor shrinks."""
import copy
import json

import pytest

from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.common import EditorSuiteError
from editor_core.group_composition import (composition_context,mapped_flatten_group,
    prepare_flatten_groups,sequence_source_clock,sequence_dependencies)
from editor_core.composition_views import project_composition_members
from copilot.task_groups import get_history

suite=shared_suite


@pytest.mark.parametrize('mode,edge,destination',[('forward','end',2),('reverse','start',1)])
def test_last_member_trim_preserves_parent_window_and_one_history(suite,mode,edge,destination):
    pid,timeline,_=fixture(suite,mode)
    try:
        before=suite._load_project(pid);cid=max(before['clips'],key=lambda c:c['timelineStart'])['clipId']
        timeline.selectClip(cid);model=timeline.compositionMemberViews(cid)
        row=next(v for v in model['views'] if v['clipId']==cid)
        capture=timeline.beginCompositionTrimDialog(cid,row['viewId'],model['contextToken']);assert capture['ok']
        assert timeline.applyTemporalEdit(capture['token'],destination,edge)
        after=suite._load_project(pid);last=next(c for c in after['clips'] if c['clipId']==cid)
        assert (last['sourceStart'],last['sourceEnd'],last['duration'])==(2,2.5,.5)
        assert after['compositionGroups']==before['compositionGroups']
        child,parent=composition_context(after['compositionGroups'][0],after['clips'])
        assert child['sourceCanvasDuration']==4 and sequence_source_clock(child).duration==4
        assert (parent['sourceStart'],parent['sourceEnd'])==(.5,3.5)
        assert timeline.compositionMemberViews(cid)['ok'] and suite._timeline_duration(after)==3
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


def test_legacy_valid_canvas_is_captured_on_read_without_writing(suite):
    pid,timeline,_=fixture(suite)
    try:
        path=suite._project_path(pid);raw=json.loads(path.read_text(encoding='utf-8'))
        for context in [raw,*raw['sequences']]:
            for group in context.get('compositionGroups') or []:group.pop('sourceCanvasDuration',None)
        path.write_text(json.dumps(raw),encoding='utf-8');before=path.read_bytes()
        loaded=suite._load_project(pid)
        assert loaded['compositionGroups'][0]['sourceCanvasDuration']==4 and path.read_bytes()==before
        assert suite._load_project(pid)==loaded and path.read_bytes()==before
        timeline.refresh();cid=max(loaded['clips'],key=lambda c:c['timelineStart'])['clipId']
        model=timeline.compositionMemberViews(cid);row=next(v for v in model['views'] if v['clipId']==cid)
        capture=timeline.beginCompositionTrimDialog(cid,row['viewId'],model['contextToken']);assert capture['ok']
        assert timeline.applyTemporalEdit(capture['token'],2,'end')
        saved=json.loads(path.read_text(encoding='utf-8'))
        assert saved['compositionGroups'][0]['sourceCanvasDuration']==4 and saved['revision']==raw['revision']+1
    finally:timeline.deleteLater()


def test_already_invalid_legacy_canvas_is_not_silently_reconstructed(suite):
    pid,timeline,_=fixture(suite)
    try:
        path=suite._project_path(pid);raw=json.loads(path.read_text(encoding='utf-8'))
        for context in [raw,*raw['sequences']]:
            for group in context.get('compositionGroups') or []:group.pop('sourceCanvasDuration',None)
        last=max(raw['clips'],key=lambda c:c['timelineStart']);last.update(sourceEnd=2.5,duration=.5)
        path.write_text(json.dumps(raw),encoding='utf-8');before=path.read_bytes()
        with pytest.raises(EditorSuiteError) as err:suite._load_project(pid)
        assert err.value.code=='TRIM_OUT_OF_RANGE' and path.read_bytes()==before
    finally:timeline.deleteLater()


@pytest.mark.parametrize('value',[-1,float('nan'),float('inf'),True,'4'])
def test_invalid_canvas_never_reaches_disk(suite,value):
    pid,timeline,_=fixture(suite)
    try:
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(suite.list_history(pid))
        project=suite._load_project(pid);project['compositionGroups'][0]['sourceCanvasDuration']=value
        with pytest.raises(EditorSuiteError) as err:suite._save_project(project)
        assert err.value.code=='COMPOSITION_CANVAS_INVALID'
        assert suite._project_path(pid).read_bytes()==before and suite.list_history(pid)==history
    finally:timeline.deleteLater()


def test_invalid_parent_window_is_refused_before_publication(suite):
    pid,timeline,_=fixture(suite)
    try:
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(suite.list_history(pid))
        project=suite._load_project(pid);project['compositionGroups'][0]['parent'].update(sourceEnd=20,duration=19.5)
        with pytest.raises(EditorSuiteError) as err:suite._save_project(project)
        assert err.value.code=='TRIM_OUT_OF_RANGE'
        assert suite._project_path(pid).read_bytes()==before and suite.list_history(pid)==history
    finally:timeline.deleteLater()


def test_empty_mapped_canvas_stays_in_render_plan_and_cache_dependencies(suite):
    pid,timeline,_=fixture(suite)
    try:
        project=suite._load_project(pid);project['clips']=[]
        saved=suite._save_project(project);prepared=prepare_flatten_groups(saved)
        assert len(prepared['clips'])==1 and prepared['clips'][0]['sourceEnd']==3.5
        sid=prepared['clips'][0]['sequenceId'];deps=sequence_dependencies(prepared)
        assert deps[sid]['sourceCanvasDuration']==4
        assert suite._timeline_duration(saved)==3
        child=next(s for s in prepared['sequences'] if s['sequenceId']==sid)
        assert not child['clips'] and sequence_source_clock(child).duration==4
    finally:timeline.deleteLater()


@pytest.mark.parametrize('levels',[2,8])
def test_nested_canvases_preserve_each_owners_duration_after_leaf_trim(levels):
    sequence=dict(clips=[dict(clipId='leaf',assetId='media',track='video',trackId='v',
        timelineStart=0,sourceStart=5,sourceEnd=7,duration=2)],
        tracks=[dict(trackId='v',kind='video')],settings=dict(fps=30))
    for _ in range(levels):
        group,members=mapped_flatten_group(sequence,dict(timelineStart=0,sourceStart=0,sourceEnd=2,duration=2))
        sequence=dict(clips=members,compositionGroups=[group],tracks=sequence['tracks'],settings=sequence['settings'])
    sequence['clips'][0].update(sourceEnd=6,duration=1)
    assert sequence_source_clock(sequence).duration==2
    view=project_composition_members(sequence,group['groupId'])
    assert view.output_end==2 and len(view.views)==1 and view.views[0].output_end==1
