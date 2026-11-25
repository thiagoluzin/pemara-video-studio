"""Rolling follows the displayed root cut, including reversed/ramped ancestors."""
import copy
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from copilot.task_groups import get_history
from tests.test_generated_proxy_audio import bilingual as shared_bilingual

suite=shared_suite
bilingual=shared_bilingual


@pytest.mark.parametrize('component',['video','voice'])
def test_reverse_roll_extends_both_linked_members_with_one_constant_rate_representation(bilingual,component):
    from editor_core.common import SourceAVAssembly,SequenceNest,ClipPatch
    from editor_core.group_composition import mapped_flatten_group
    from editor_core.av_links import validate_project
    from desktop.controllers.timeline_controller import TimelineController
    core,pid,asset,_=bilingual
    for start in (0,.6):
        core.assemble_source_av(pid,SourceAVAssembly(expectedRevision=core.get_project(pid)['revision'],assetId=asset['assetId'],
            audioTrackId='voice',audioStream=1,sourceStart=.4,sourceEnd=1,atSeconds=start))
    p=core.get_project(pid);p=core.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[c['clipId'] for c in p['clips']]))
    core.patch_clip(pid,p['clips'][0]['clipId'],ClipPatch(expectedRevision=p['revision'],sourceStart=.1,sourceEnd=1.1,reverse=True))
    p=core._load_project(pid);parent=p['clips'][0];child=next(s for s in p['sequences'] if s['sequenceId']==parent['sequenceId'])
    group,members=mapped_flatten_group(child,parent);p['compositionGroups']=[group];p['clips']=members;core._save_project(p)
    timeline=TimelineController(core);timeline.setProjectId(pid)
    try:
        cid=next(c['clipId'] for c in members if c['track']==component and c['timelineStart']==.6)
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
        captured=timeline.beginCompositionRollDialog(cid,row['viewId'],model['contextToken']);assert captured['ok']
        assert timeline.applyTemporalEdit(captured['token'],.1,'end')
        after=core._load_project(pid);validate_project(after)
        for c in after['clips']:
            assert not c.get('speedRamp')
            if c['timelineStart']==0:assert c['sourceEnd']==.9
            else:assert c['timelineStart']==.5 and c['sourceStart']==.3
        assert after['compositionGroups']==p['compositionGroups'] and get_history(core).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and core._load_project(pid)['clips']==members
        assert timeline.redoLast().get('ok') and core._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('mode,delta,cut', [('forward',.25,2.25),('reverse',.25,1.75),('ramp',.25,2.5),('ramp',-.75,.75)])
def test_root_roll_keeps_parent_duration_and_chooses_physical_neighbor(suite,mode,delta,cut):
    pid,timeline,cid=fixture(suite,mode)
    try:
        before=suite._load_project(pid)
        if mode=='reverse':cid=next(c['clipId'] for c in before['clips'] if c['clipId']!=cid)
        model=timeline.compositionMemberViews(cid);row=max((r for r in model['views'] if r['clipId']==cid),key=lambda r:r['timelineEnd'])
        old_end=row['timelineEnd'];old_duration=timeline.duration
        capture=timeline.beginCompositionRollDialog(cid,row['viewId'],model['contextToken']);assert capture['ok']
        assert timeline.applyTemporalEdit(capture['token'],delta,'end')
        after=suite._load_project(pid);clips=sorted(after['clips'],key=lambda c:c['timelineStart'])
        assert clips[0]['sourceEnd']==pytest.approx(cut) and clips[1]['sourceStart']==pytest.approx(cut)
        assert clips[1]['timelineStart']==pytest.approx(cut)
        assert after['compositionGroups']==before['compositionGroups'] and timeline.duration==old_duration
        rows=timeline.compositionMemberViews(cid)['views'];new_end=max(r['timelineEnd'] for r in rows if r['clipId']==cid)
        assert new_end==pytest.approx(old_end+delta,abs=1e-6)
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:timeline.deleteLater()


@pytest.mark.parametrize('reason',['neighbor-lock','stale','cancel','selection','invalid','too-far','crop','freeze'])
def test_root_roll_refusals_preserve_disk_and_history(suite,reason):
    pid,timeline,cid=fixture(suite,'freeze' if reason=='freeze' else 'forward')
    try:
        p=suite._load_project(pid);other=next(c['clipId'] for c in p['clips'] if c['clipId']!=cid)
        if reason=='neighbor-lock':
            next(c for c in p['clips'] if c['clipId']==other)['locked']=True;suite._save_project(p);timeline.refresh()
        if reason=='crop':cid=other
        model=timeline.compositionMemberViews(cid);row=next(r for r in model['views'] if r['clipId']==cid)
        capture=timeline.beginCompositionRollDialog(cid,row['viewId'],model['contextToken'])
        if reason in ('crop','freeze'):assert not capture['ok']
        else:
            assert capture['ok']
            if reason=='cancel':timeline.endTemporalEdit(capture['token'])
            elif reason=='selection':timeline.selectClip(other)
            elif reason=='stale':
                p=suite._load_project(pid);p['name']='external';suite._save_project(p)
        before=suite._project_path(pid).read_bytes();history=copy.deepcopy(get_history(suite).states(pid))
        if capture['ok']:assert not timeline.applyTemporalEdit(capture['token'],float('nan') if reason=='invalid' else 100 if reason=='too-far' else .25,'end')
        assert suite._project_path(pid).read_bytes()==before and get_history(suite).states(pid)==history
    finally:timeline.deleteLater()
