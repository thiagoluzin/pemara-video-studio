"""Alignment samples a local pose and translates curves without changing time."""
import copy
import pytest
from tests.test_source_action_scope import suite as shared_suite,seed
from editor_core.common import ClipPatch,EditorSuiteError
from editor_core.keyframes import value_at
suite=shared_suite


@pytest.mark.parametrize('reason',['parent','source-track'])
@pytest.mark.parametrize('fields',[{'volume':.25},{'muted':True},{'effects':[{'type':'brightness','value':.1}]}])
def test_common_patch_respects_source_locks(suite,reason,fields):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid)
        if reason=='parent':p['compositionGroups'][0]['parent']['locked']=True
        else:next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['locked']=True
        suite._save_project(p);before=suite._project_path(pid).read_bytes()
        with pytest.raises(EditorSuiteError):suite.patch_clip(pid,ids[0],ClipPatch(expectedRevision=suite.get_project(pid)['revision'],**fields))
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


@pytest.mark.parametrize('reverse,root,local',[(False,.5,1),(True,2,44/30)])
def test_keyframe_panel_reads_source_local_time(suite,reverse,root,local):
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['reverse']=reverse;suite._save_project(p);t.refresh();t.selectClip(ids[0]);t.setPlayhead(root)
        assert t.keyframeTime()==pytest.approx(local)
    finally:t.deleteLater()


@pytest.mark.parametrize('reverse,root,local',[(False,.5,1),(True,2,44/30)])
def test_align_translates_whole_bezier_at_source_pose(suite,reverse,root,local):
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent']['reverse']=reverse
        p['clips'][0]['keyframes']={'x':[dict(t=0,v=.1,type='bezier',out=.2),dict(t=2,v=.9,type='linear',**{'in':-.1})], 'volume':[dict(t=0,v=.3,type='linear')]}
        p['clips'][0]=suite._normalize_clip(p,{},existing=p['clips'][0]);suite._save_project(p);t.refresh();t.selectClip(ids[0]);t.setPlayhead(root);before=suite._load_project(pid)
        old=copy.deepcopy(before['clips'][0]['keyframes']);delta=.5-value_at(old['x'],local)
        assert t.alignSelection('horizontal','center');after=suite._load_project(pid);new=after['clips'][0]['keyframes']
        assert value_at(new['x'],local)==pytest.approx(.5)
        for at in (0,.3,.7,1.3,2):assert value_at(new['x'],at)-value_at(old['x'],at)==pytest.approx(delta)
        assert [(k['t'],k.get('type'),k.get('in'),k.get('out')) for k in new['x']]==[(k['t'],k.get('type'),k.get('in'),k.get('out')) for k in old['x']]
        assert new['volume']==old['volume'] and after['revision']==before['revision']+1
        assert t.undoLast()['ok'] and suite._load_project(pid)['clips']==before['clips']
        assert t.redoLast()['ok'] and suite._load_project(pid)['clips']==after['clips']
    finally:t.deleteLater()


@pytest.mark.parametrize('mode,expected',[('left',-.25),('center',0),('right',.25)])
def test_video_alignment_moves_the_actual_frame_transform(suite,mode,expected):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);p['clips'][0]['visualTransform']={'scale':.5,'x':.15};p['clips'][0]=suite._normalize_clip(p,{},existing=p['clips'][0]);suite._save_project(p);t.refresh();t.selectClip(ids[0]);t.setPlayhead(.5)
        assert t.alignSelection('horizontal',mode)
        assert suite._load_project(pid)['clips'][0]['visualTransform']['x']==pytest.approx(expected)
    finally:t.deleteLater()



def test_unlock_stays_available_and_stale_pose_alignment_never_writes(suite):
    from editor_core.edit_commands import AlignClipsCommand
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid);p['clips'][0]['locked']=True
        next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='overlay')['locked']=True
        suite._save_project(p);rev=suite.get_project(pid)['revision']
        q=suite.patch_clip(pid,ids[0],ClipPatch(expectedRevision=rev,locked=False))
        assert not next(c for c in q['clips'] if c['clipId']==ids[0])['locked']
        before=suite._project_path(pid).read_bytes()
        assert not t._execute(AlignClipsCommand(clip_ids=ids,observed_revision=rev,at_seconds=.25))
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_curve_that_cannot_translate_within_domain_refuses_atomically(suite):
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid);p['clips'][0]['keyframes']={'x':[dict(t=0,v=-1,type='linear'),dict(t=2,v=2,type='linear')]}
        suite._save_project(p);t.refresh();t.selectClip(ids[0]);t.setPlayhead(0)
        before=suite._project_path(pid).read_bytes();assert not t.alignSelection('horizontal','right')
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


@pytest.mark.parametrize('scoped',[False,True])
def test_patch_cannot_move_to_a_locked_destination(suite,scoped):
    pid,t,ids=seed(suite)
    try:
        p=suite._load_project(pid);tracks=p['compositionGroups'][0]['sequence']['tracks'] if scoped else p['tracks']
        if not scoped:
            p['clips'][0].pop('compositionGroupIds')
        lane=copy.deepcopy(next(x for x in tracks if x['trackId']=='video'));lane.update(trackId='other-video',index=len(tracks),locked=True);tracks.append(lane)
        suite._save_project(p);before=suite._project_path(pid).read_bytes()
        with pytest.raises(EditorSuiteError):suite.patch_clip(pid,ids[0],ClipPatch(expectedRevision=suite.get_project(pid)['revision'],trackId='other-video'))
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()



def test_panel_keeps_exact_sample_pose_for_hold_keys(suite):
    pid,t,ids=seed(suite,True)
    try:
        p=suite._load_project(pid);p['compositionGroups'][0]['parent'].update(sourceStart=.2,sourceEnd=1.8,duration=1.6,reverse=True)
        suite._save_project(p);t.refresh();t.selectClip(ids[0]);t.setProperty('keyframeProp','x');t.setPlayhead(.2)
        expected=47/30
        assert t.keyframeTime()==expected
        assert t.property('keyframeGraph')['tempoNoClipe']==expected
    finally:t.deleteLater()
