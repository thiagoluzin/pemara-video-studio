"""A linked follower does not enable unrelated clips in its disabled lane."""
import pytest

from editor_core.common import ClipCreate, ClipInsert, ClipOverwrite, ClipPatch, ClipRipple, ClipRippleTrim, GapRipple, SourceAVAssembly, TrackPatch
from tests.test_generated_proxy_audio import bilingual as bilingual

pytestmark=pytest.mark.ffmpeg


def build(bilingual, locked=False):
    suite,pid,asset,_=bilingual
    def add(track,start):
        before={clip['clipId'] for clip in suite.get_project(pid)['clips']}
        project=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track=track,assetId=asset['assetId'],mediaComponent='audio' if track!='video' else None,
            sourceStart=0,sourceEnd=1,timelineStart=start))
        return next(clip['clipId'] for clip in project['clips'] if clip['clipId'] not in before)
    head=add('video',0)
    before={clip['clipId'] for clip in suite.get_project(pid)['clips']}
    project=suite.assemble_source_av(pid,SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'],audioTrackId='voice',audioStream=1,sourceStart=0,sourceEnd=1,atSeconds=2))
    followers={clip['clipId'] for clip in project['clips'] if clip['clipId'] not in before}
    unrelated=add('voice',4)
    enabled=add('music',4)
    disabled=add('sfx',4)
    suite.patch_track(pid,'music',TrackPatch(expectedRevision=suite.get_project(pid)['revision'],syncLock=True))
    if locked:
        suite.patch_clip(pid,unrelated,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],locked=True))
    return suite,pid,head,followers,unrelated,enabled,disabled


@pytest.mark.parametrize('locked',[False,True])
@pytest.mark.parametrize('operation',['delete','gap','trim'])
def test_linked_ripple_follower_does_not_shift_unrelated_disabled_lane(bilingual,locked,operation):
    suite,pid,head,followers,unrelated,enabled,disabled=build(bilingual,locked)
    before={clip['clipId']:clip for clip in suite.get_project(pid)['clips']}
    revision=suite.get_project(pid)['revision']
    if operation=='delete':
        result=suite.ripple_delete(pid,head,ClipRipple(expectedRevision=revision,useSyncLock=True))
    elif operation=='gap':
        result=suite.ripple_delete_gap(pid,GapRipple(expectedRevision=revision,track='video',trackId='video',atSeconds=1.5,useSyncLock=True))
    else:
        result=suite.ripple_trim(pid,head,ClipRippleTrim(expectedRevision=revision,edge='end',atSeconds=.5,useSyncLock=True))
    actual={clip['clipId']:clip for clip in result['clips']}
    assert (head not in actual)==(operation=='delete')
    delta=.5 if operation=='trim' else 1
    assert {actual[identity]['timelineStart'] for identity in followers}=={2-delta}
    assert actual[enabled]['timelineStart']==4-delta
    assert actual[disabled]==before[disabled]
    assert actual[unrelated]==before[unrelated]


@pytest.mark.parametrize('locked', [False, True])
@pytest.mark.parametrize('operation', ['insert', 'overwrite'])
def test_source_edit_preserves_independent_partner_lane(bilingual, locked, operation):
    suite, pid, head, followers, unrelated, enabled, disabled = build(bilingual, locked)
    before = {c['clipId']: c for c in suite.get_project(pid)['clips']}
    revision = suite.get_project(pid)['revision']
    asset = before[head]['assetId']
    if operation == 'insert':
        result = suite.insert_clip(pid, ClipInsert(expectedRevision=revision, track='video',
            assetId=asset, sourceStart=0, sourceEnd=.5, atSeconds=2.5, useSyncLock=True))
        assert len([c for c in result['clips'] if c.get('avLinkId')]) == 4
        assert next(c for c in result['clips'] if c['clipId'] == enabled)['timelineStart'] == 4.5
    else:
        # Overwrite intersects the pair and an independent clip in its partner
        # lane; only the related audio must be overwritten.
        suite.patch_clip(pid, unrelated, ClipPatch(expectedRevision=revision, locked=False))
        suite.patch_clip(pid, unrelated, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], timelineStart=2.5))
        if locked:
            suite.patch_clip(pid, unrelated, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], locked=True))
        revision = suite.get_project(pid)['revision']
        before = {c['clipId']: c for c in suite.get_project(pid)['clips']}
        result = suite.overwrite_clip(pid, ClipOverwrite(expectedRevision=revision, track='video',
            assetId=asset, sourceStart=0, sourceEnd=.5, atSeconds=2.5))
        assert {c['sourceEnd'] for c in result['clips'] if c['clipId'] in followers} == {.5}
    actual = {c['clipId']: c for c in result['clips']}
    assert actual[unrelated] == before[unrelated]
    assert actual[disabled] == before[disabled]


@pytest.mark.parametrize('operation', ['insert', 'trim'])
def test_forced_partner_collision_refuses_without_writing(bilingual, operation):
    from editor_core.common import EditorSuiteError
    suite, pid, head, followers, unrelated, _, _ = build(bilingual)
    suite.patch_clip(pid, unrelated, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], timelineStart=3.2))
    before = suite.get_project(pid)
    with pytest.raises(EditorSuiteError) as error:
        if operation == 'insert':
            suite.insert_clip(pid, ClipInsert(expectedRevision=before['revision'], track='video',
                assetId=before['clips'][0]['assetId'], sourceStart=0, sourceEnd=.5, atSeconds=1, useSyncLock=True))
        else:
            suite.ripple_trim(pid, head, ClipRippleTrim(expectedRevision=before['revision'], edge='end', atSeconds=1.5, useSyncLock=True))
    assert error.value.code == 'RIPPLE_COLLISION'
    assert suite.get_project(pid) == before


def test_gap_closure_stops_before_stationary_partner_lane_clip(bilingual):
    suite, pid, head, followers, unrelated, _, _ = build(bilingual)
    suite.patch_clip(pid, unrelated, ClipPatch(expectedRevision=suite.get_project(pid)['revision'],
        timelineStart=1.5, sourceEnd=.3))
    before = {c['clipId']: c for c in suite.get_project(pid)['clips']}
    result = suite.ripple_delete(pid, head, ClipRipple(expectedRevision=suite.get_project(pid)['revision'], useSyncLock=True))
    actual = {c['clipId']: c for c in result['clips']}
    assert {actual[c]['timelineStart'] for c in followers} == {1.8}
    assert actual[unrelated] == before[unrelated]


def test_ripple_partner_scope_undo_redo_is_atomic(bilingual):
    from editor_core.edit_commands import EditCommandManager, RippleDeleteCommand
    from copilot.task_groups import get_history
    suite, pid, head, followers, unrelated, _, _ = build(bilingual, True)
    before = suite.get_project(pid)['clips']
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, RippleDeleteCommand(clip_id=head))
    after = suite.get_project(pid)['clips']
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == after
