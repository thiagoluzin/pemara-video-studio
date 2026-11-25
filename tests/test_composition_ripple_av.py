"""Related audio follows inside the source without enabling its whole lane."""
import copy
import pytest
from tests.test_generated_proxy_audio import bilingual as bilingual
from tests.test_ripple_sync_scope import build
from editor_core.common import ClipCreate,ClipRipple,ClipRippleTrim
from editor_core.group_composition import mapped_flatten_group

pytestmark=pytest.mark.ffmpeg


@pytest.mark.parametrize('operation',['delete','trim','pair-trim'])
def test_source_pair_and_followers_stay_in_their_context(bilingual,operation):
    # Editing the pair directly targets both lanes; a forced follower alone
    # does not enable unrelated clips in its disabled partner lane.
    suite,pid,head,followers,unrelated,enabled,disabled=build(bilingual,operation!='pair-trim')
    p=suite._load_project(pid);child=dict(clips=copy.deepcopy(p['clips']),tracks=copy.deepcopy(p['tracks']),settings=copy.deepcopy(p['settings']))
    parent=dict(track='video',trackId='video',timelineStart=2,sourceStart=0,sourceEnd=5,duration=5,speed=1,volume=1)
    group,members=mapped_flatten_group(child,parent);p['clips']=members;p['compositionGroups']=[group];suite._save_project(p)
    asset=bilingual[2];before_ids={c['clipId'] for c in p['clips']}
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],sourceStart=0,sourceEnd=1,timelineStart=10))
    before=suite._load_project(pid);root=next(c for c in before['clips'] if c['clipId'] not in before_ids)
    revision=before['revision']
    if operation=='delete':suite.ripple_delete(pid,head,ClipRipple(expectedRevision=revision,useSyncLock=True));delta=-1
    elif operation=='trim':suite.ripple_trim(pid,head,ClipRippleTrim(expectedRevision=revision,edge='end',atSeconds=2.5,useSyncLock=True));delta=-.5
    else:
        target=next(c for c in before['clips'] if c['clipId'] in followers and c['track']=='video')['clipId']
        suite.ripple_trim(pid,target,ClipRippleTrim(expectedRevision=revision,edge='end',atSeconds=4.5,useSyncLock=True));delta=-.5
    q=suite._load_project(pid);old={c['clipId']:c for c in before['clips']};new={c['clipId']:c for c in q['clips']}
    assert new[root['clipId']]==root
    if operation=='pair-trim':
        assert new[unrelated]['timelineStart']==old[unrelated]['timelineStart']+delta
        assert {k:v for k,v in new[unrelated].items() if k!='timelineStart'}=={k:v for k,v in old[unrelated].items() if k!='timelineStart'}
    else:assert new[unrelated]==old[unrelated]
    assert new[disabled]==old[disabled]
    assert {new[cid]['timelineStart'] for cid in followers}=={4+(delta if operation!='pair-trim' else 0)}
    if operation=='pair-trim':assert {new[cid]['sourceEnd'] for cid in followers}=={.5}
    assert new[enabled]['timelineStart']==6+delta
    assert q['compositionGroups']==before['compositionGroups'] and q['revision']==revision+1
