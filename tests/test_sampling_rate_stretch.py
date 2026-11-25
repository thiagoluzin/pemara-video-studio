"""Rate stretch scales the sampling clock without rewriting hidden ramp rates."""
import copy
import pytest

from editor_suite import ProjectCreate,ClipCreate,ClipRateStretch,ClipSplit,ClipPatch
from editor_core.video_sampling import ensure_sampling_window,sampling_window
from editor_core.edit_commands import EditCommandManager,TemporalEditCommand
from editor_core.common import EditorSuiteError
from pydantic import ValidationError
from copilot.task_groups import get_history
from tests.test_sequences import suite as shared_suite,_inject_asset

suite=shared_suite


def prepared(suite, *, ramp=False, long=False):
    pid=suite.create_project(ProjectCreate(name='sampling rate'))['projectId']
    _inject_asset(suite,pid,'samplemedia','video',10000)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',
        assetId='samplemedia',sourceStart=0,sourceEnd=4000 if long else 10,
        speedRamp=[{'t':0,'speed':16},{'t':.25,'speed':1}] if ramp else []))
    raw=suite._load_project(pid);clip=raw['clips'][0];ensure_sampling_window(clip)
    suite._trim_source_window(clip,100 if long else .5,2000 if long else 1.5)
    clip['timelineStart']=100 if long else .5
    normalized=suite._normalize_clip(raw,clip)
    clip.clear();clip.update(normalized)
    suite._save_project(raw)
    return pid,clip['clipId']


@pytest.mark.parametrize('factor',[.5,2,16])
def test_rate_stretch_preserves_sampling_anchor_and_source_window(suite,factor):
    pid,cid=prepared(suite,ramp=True)
    before=suite._load_project(pid);old=before['clips'][0];window=sampling_window(old)
    suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=before['revision'],targetDuration=1/factor))
    after=suite._load_project(pid);clip=after['clips'][0];new=sampling_window(clip)
    assert after['revision']==before['revision']+1
    assert clip['sourceStart']==old['sourceStart'] and clip['sourceEnd']==old['sourceEnd']
    assert new.timing==window.timing and new.timing['speedRamp'][0]['speed']==16
    assert new.rate==factor and new.offset+new.start/new.rate==pytest.approx(.5)
    assert new.frame_bounds(30)[0]==15
    assert clip['speed']==factor


def test_long_rate_stretch_does_not_round_speed_or_target_clock(suite):
    pid,cid=prepared(suite,long=True);before=suite._load_project(pid)
    suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=before['revision'],targetDuration=1899.999))
    clip=suite._load_project(pid)['clips'][0];window=sampling_window(clip)
    assert clip['speed']==1900/1899.999
    assert (window.end-window.start)/window.rate==pytest.approx(1899.999,abs=1e-10)
    assert window.offset+window.start/window.rate==pytest.approx(100)


def test_cut_after_stretch_composes_the_original_sampling_window(suite):
    pid,cid=prepared(suite);p=suite._load_project(pid)
    suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=p['revision'],targetDuration=2))
    p=suite._load_project(pid);old=sampling_window(p['clips'][0])
    suite.split_clip(pid,cid,ClipSplit(expectedRevision=p['revision'],atSeconds=1.5))
    p=suite._load_project(pid);head,tail=p['clips'];a,b=sampling_window(head),sampling_window(tail)
    assert a.rate==b.rate==.5 and a.timing==b.timing==old.timing
    assert a.end==b.start==pytest.approx(1)
    assert a.frame_bounds(30)[1]==b.frame_bounds(30)[0]


def test_rate_stretch_shared_history_restores_the_sampling_clock(suite):
    pid,cid=prepared(suite);before=suite._load_project(pid)
    manager=EditCommandManager(suite,get_history(suite))
    manager.execute(pid,TemporalEditCommand(clip_id=cid,mode='rate_stretch',value=.75))
    after=suite._load_project(pid);sampling_window(after['clips'][0])
    assert get_history(suite).states(pid)['index']==1
    manager.undo(pid);assert suite._load_project(pid)['clips']==before['clips']
    manager.redo(pid);assert suite._load_project(pid)['clips']==after['clips']


def test_failed_rate_stretch_leaves_original_clock_and_project_untouched(suite):
    pid,cid=prepared(suite);before=suite._load_project(pid);history=copy.deepcopy(suite.list_history(pid))
    with pytest.raises((EditorSuiteError,ValidationError)):
        suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=before['revision'],targetDuration=.01))
    assert suite._load_project(pid)==before and suite.list_history(pid)==history


def test_plain_speed_patch_still_invalidates_the_old_sampling_envelope(suite):
    pid,cid=prepared(suite);before=suite._load_project(pid)
    suite.patch_clip(pid,cid,ClipPatch(expectedRevision=before['revision'],speed=2))
    assert 'frameSamplingWindow' not in suite._load_project(pid)['clips'][0]
