"""Reviewed media operations keep concrete lanes, relations and curve phase."""
import hashlib,subprocess
import pytest
from PySide6.QtGui import QGuiApplication
from editor_suite import (EditorSuite,ProjectCreate,ClipCreate,ClipPatch,ClipReorder,TrackCreate,
    TrackPatch,SourceAVAssembly,SequenceNest,AssistantAction,AssistantApply,EditorSuiteError)
from desktop.controllers.copilot_controller import CopilotController
from copilot.task_groups import get_history
from editor_core.keyframes import value_at

@pytest.fixture(scope='module')
def source(tmp_path_factory):
    from app.bootstrap import resolve_ffmpeg
    root=tmp_path_factory.mktemp('assistant-media');path=root/'Dual.mkv';ff=resolve_ffmpeg()
    subprocess.run([str(ff),'-v','error','-f','lavfi','-i',"color=red:s=854x480:r=30:d=3,drawbox=w=iw:h=ih:color=blue:t=fill:enable='gte(t,1)*lt(t,2)',drawbox=w=iw:h=ih:color=green:t=fill:enable='gte(t,2)'",'-f','lavfi','-i','sine=frequency=440:duration=3','-f','lavfi','-i','sine=frequency=660:duration=3','-map','0:v','-map','1:a','-map','2:a','-metadata:s:a:0','language=eng','-metadata:s:a:1','language=por','-c:v','ffv1','-c:a','pcm_s16le',str(path)],check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    yield path

@pytest.fixture
def scene(tmp_path,source):
    QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='Media',width=854,height=480,fps=30))['projectId'];asset=suite.add_local_file(pid,source)['assetId']
    yield suite,pid,asset
    suite.shutdown()

def rev(suite,pid):return suite.get_project(pid)['revision']

def reviewed(suite,pid,actions):
    job=suite._create_job(pid,'assistant','Deterministic media plan')
    packet=dict(proposalId=job['jobId'],sourceRevision=rev(suite,pid),actions=actions)
    suite._update_job(job['jobId'],status='completed',result=dict(sourceRevision=packet['sourceRevision'],proposal=dict(actions=actions)))
    return packet

def execute(suite,pid,actions):
    controller=CopilotController(suite);controller.setProjectId(pid);controller._proposal=reviewed(suite,pid,actions)
    errors=[];controller.errorOccurred.connect(errors.append)
    assert controller.applyProposal(),errors
    return suite.get_project(pid)

def lanes(scene):
    suite,pid,aid=scene
    for start in (0,1):suite.add_clip(pid,ClipCreate(expectedRevision=rev(suite,pid),track='video',assetId=aid,sourceStart=start,sourceEnd=start+1,timelineStart=start))
    p=suite.add_track(pid,TrackCreate(expectedRevision=rev(suite,pid),kind='video'));tid=next(t['trackId'] for t in p['tracks'] if t['kind']=='video' and t['trackId']!='video')
    p=suite.add_clip(pid,ClipCreate(expectedRevision=rev(suite,pid),track='video',trackId=tid,assetId=aid,sourceStart=2,sourceEnd=3,timelineStart=5))
    return p,[c['clipId'] for c in p['clips'] if c['trackId']=='video'],tid

KINDS=['rename_project','add_text','trim_clip','move_clip','set_volume','delete_clip','split_clip',
       'set_speed','add_transition','clear_transition','set_effect','clear_effects','reorder_clip']

@pytest.mark.parametrize('kind',KINDS)
def test_every_reviewed_legacy_action_applies_and_undo_redo_preserves_other_lane(scene,source,kind):
    suite,pid,_=scene;p,ids,tid=lanes(scene);cid=ids[0]
    if kind=='clear_transition':p=suite.patch_clip(pid,ids[1],ClipPatch(expectedRevision=p['revision'],transitionIn=dict(type='fade',duration=.2)))
    if kind=='clear_effects':p=suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],effects=[dict(type='brightness',value=.1)]))
    actions={
        'rename_project':dict(name='Reviewed media'), 'add_text':dict(text='Texto',start=.2,duration=.5),
        'trim_clip':dict(clipId=cid,start=.25,end=.75),'move_clip':dict(clipId=ids[1],order=0),
        'set_volume':dict(clipId=cid,volume=.25),'delete_clip':dict(clipId=cid),
        'split_clip':dict(clipId=cid,atSeconds=.5),'set_speed':dict(clipId=cid,speed=2),
        'add_transition':dict(clipId=ids[1],transitionType='fade',transitionDuration=.2),
        'clear_transition':dict(clipId=ids[1]),'set_effect':dict(clipId=cid,effectType='brightness',effectValue=.1),
        'clear_effects':dict(clipId=cid),'reorder_clip':dict(clipId=ids[1],order=0)}
    before=suite.get_project(pid);source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    after=execute(suite,pid,[dict(type=kind,**actions[kind])]);assert after['revision']==before['revision']+1
    def independent_lane(p):return {k:v for k,v in next(c for c in p['clips'] if c['trackId']==tid).items() if k!='order'}
    assert independent_lane(after)==independent_lane(before)  # order is globally derived after insert/delete.
    target=next((c for c in after['clips'] if c['clipId']==cid),None)
    if kind=='rename_project':assert after['name']=='Reviewed media'
    elif kind=='add_text':assert any(c.get('text')=='Texto' and c['duration']==.5 for c in after['clips'])
    elif kind=='trim_clip':assert (target['sourceStart'],target['sourceEnd'])==(.25,.75)
    elif kind in ('move_clip','reorder_clip'):assert next(c for c in after['clips'] if c['clipId']==ids[1])['timelineStart']==0 and target['timelineStart']==1
    elif kind=='set_volume':assert target['volume']==.25
    elif kind=='delete_clip':assert target is None
    elif kind=='split_clip':assert len(after['clips'])==4 and target['sourceEnd']==.5
    elif kind=='set_speed':assert target['speed']==2
    elif kind=='add_transition':
        transition=next(c for c in after['clips'] if c['clipId']==ids[1])['transitionIn']
        assert transition['type']=='cross_dissolve' and transition['duration']==.2
    elif kind=='clear_transition':assert not next(c for c in after['clips'] if c['clipId']==ids[1]).get('transitionIn')
    elif kind=='set_effect':assert target['effects'][0]['type']=='brightness' and target['effects'][0]['value']==.1
    elif kind=='clear_effects':assert not target['effects']
    history=get_history(suite);assert len(history._undo[pid])==1
    history.undo(suite,pid);restored=suite.get_project(pid);assert restored['clips']==before['clips'] and restored['name']==before['name']
    history.redo(suite,pid);redone=suite.get_project(pid);assert redone['clips']==after['clips'] and redone['name']==after['name']
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash

def test_locked_unrelated_lane_does_not_block_reorder(scene):
    suite,pid,_=scene;p,ids,tid=lanes(scene);suite.patch_track(pid,tid,TrackPatch(expectedRevision=p['revision'],locked=True))
    p=execute(suite,pid,[dict(type='reorder_clip',clipId=ids[1],order=0)])
    assert next(c for c in p['clips'] if c['trackId']==tid)['timelineStart']==5

def paired(scene):
    suite,pid,aid=scene
    for start in (0,1):suite.assemble_source_av(pid,SourceAVAssembly(expectedRevision=rev(suite,pid),assetId=aid,audioTrackId='voice',audioStream=1,sourceStart=start,sourceEnd=start+1,atSeconds=start))
    return suite.get_project(pid)

def test_pair_reorder_moves_both_members_and_public_endpoint_uses_same_rule(scene):
    suite,pid,_=scene;before=paired(scene);target=next(c for c in before['clips'] if c['track']=='video' and c['timelineStart']==1)
    after=execute(suite,pid,[dict(type='reorder_clip',clipId=target['clipId'],order=0)])
    for c in after['clips']:assert c['timelineStart']==(0 if c['sourceStart']==1 else 1) and c['audioStream']==1
    get_history(suite).undo(suite,pid);p=suite.get_project(pid);assert p['clips']==before['clips']
    p=suite.reorder_clips(pid,ClipReorder(expectedRevision=p['revision'],clipIds=[target['clipId']]))
    assert p['clips']==after['clips']

def test_partner_lock_refuses_entire_reorder_without_saving(scene):
    suite,pid,_=scene;p=paired(scene);audio=next(c for c in p['clips'] if c['track']=='voice' and c['timelineStart']==1)
    p=suite.patch_clip(pid,audio['clipId'],ClipPatch(expectedRevision=p['revision'],locked=True));target=next(c for c in p['clips'] if c['track']=='video' and c['timelineStart']==1)
    packet=reviewed(suite,pid,[dict(type='rename_project',name='No partial save'),dict(type='reorder_clip',clipId=target['clipId'],order=0)])
    before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:suite.apply_assistant_proposal(pid,AssistantApply(expectedRevision=packet['sourceRevision'],proposalId=packet['proposalId'],actions=[AssistantAction(**a) for a in packet['actions']]))
    assert exc.value.code=='CLIP_LOCKED' and suite._project_path(pid).read_bytes()==before

@pytest.mark.parametrize('context,expected_head',[('plain',.5),('reverse',.3),('ramp',.45),('nested',.5),('linked',.5)])
def test_trim_slices_curve_at_integrated_source_head_and_preserves_context(scene,context,expected_head):
    suite,pid,aid=scene
    if context=='linked':p=suite.assemble_source_av(pid,SourceAVAssembly(expectedRevision=rev(suite,pid),assetId=aid,audioTrackId='voice',audioStream=1,sourceStart=0,sourceEnd=3))
    else:p=suite.add_clip(pid,ClipCreate(expectedRevision=rev(suite,pid),track='video',assetId=aid,sourceStart=0,sourceEnd=3))
    cid=p['clips'][0]['clipId']
    if context=='nested':p=suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[cid]));cid=p['clips'][0]['clipId']
    curve=[dict(t=0,v=.2,type='linear'),dict(t=3,v=.8,type='linear')]
    for clip in p['clips']:
        p=suite.patch_clip(pid,clip['clipId'],ClipPatch(expectedRevision=rev(suite,pid),keyframes=dict(volume=curve),reverse=context=='reverse',speedRamp=[dict(t=0,speed=1),dict(t=1,speed=2)] if context=='ramp' else []))
    before=suite.get_project(pid);after=execute(suite,pid,[dict(type='trim_clip',clipId=cid,start=1.5,end=2.5)])
    for c in after['clips']:
        assert (c['sourceStart'],c['sourceEnd'])==(1.5,2.5)
        assert value_at(c['keyframes']['volume'],0)==pytest.approx(expected_head)
        assert c['timelineStart']==0
    get_history(suite).undo(suite,pid);assert suite.get_project(pid)['clips']==before['clips']

def test_trim_can_extend_to_real_source_handles_without_resetting_curve(scene):
    suite,pid,aid=scene;p=suite.add_clip(pid,ClipCreate(expectedRevision=rev(suite,pid),track='video',assetId=aid,sourceStart=1,sourceEnd=2))
    p=suite.patch_clip(pid,p['clips'][0]['clipId'],ClipPatch(expectedRevision=p['revision'],keyframes=dict(volume=[dict(t=0,v=.2,type='linear'),dict(t=1,v=.8,type='linear')])))
    cid=p['clips'][0]['clipId'];p=execute(suite,pid,[dict(type='trim_clip',clipId=cid,start=.5,end=2.5)]);c=p['clips'][0]
    assert c['duration']==2 and value_at(c['keyframes']['volume'],0)==pytest.approx(.2) and value_at(c['keyframes']['volume'],1)==pytest.approx(.5)

def test_mixed_lane_public_reorder_is_refused_without_save(scene):
    suite,pid,_=scene;p,ids,tid=lanes(scene);other=next(c['clipId'] for c in p['clips'] if c['trackId']==tid);before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:suite.reorder_clips(pid,ClipReorder(expectedRevision=p['revision'],clipIds=[ids[0],other]))
    assert exc.value.code=='MIXED_REORDER_TRACKS' and suite._project_path(pid).read_bytes()==before

def test_trim_outside_asset_refuses_earlier_rename_without_saving(scene):
    suite,pid,aid=scene;p=suite.add_clip(pid,ClipCreate(expectedRevision=rev(suite,pid),track='video',assetId=aid,sourceStart=0,sourceEnd=3))
    packet=reviewed(suite,pid,[dict(type='rename_project',name='No partial save'),dict(type='trim_clip',clipId=p['clips'][0]['clipId'],start=.5,end=4)])
    before=suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:suite.apply_assistant_proposal(pid,AssistantApply(expectedRevision=p['revision'],proposalId=packet['proposalId'],actions=[AssistantAction(**a) for a in packet['actions']]))
    assert exc.value.code=='INVALID_ASSISTANT_ACTION' and suite._project_path(pid).read_bytes()==before
