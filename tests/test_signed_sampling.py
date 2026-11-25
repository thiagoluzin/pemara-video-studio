"""A negative sampling clock is valid; local trim frame ordinals stay positive."""
import math

import pytest

from editor_suite import ProjectCreate,ClipCreate,ClipRateStretch
from editor_core.video_sampling import ensure_sampling_window,sampling_window
from editor_core.render_graph import build_video_graph
from editor_core.edit_commands import EditCommandManager,TemporalEditCommand
from copilot.task_groups import get_history
from tests.test_sequences import suite as shared_suite,_inject_asset

suite=shared_suite


@pytest.mark.parametrize('fps',[24,30,30000/1001])
def test_extend_slow_fragment_into_negative_sampling_origin(suite,fps):
    pid=suite.create_project(ProjectCreate(name='signed sampling',fps=fps))['projectId']
    _inject_asset(suite,pid,'samplemedia','video',4)
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',
        assetId='samplemedia',sourceStart=.5,sourceEnd=3))
    p=suite._load_project(pid);c=p['clips'][0];cid=c['clipId'];ensure_sampling_window(c)
    suite._trim_source_window(c,.8,1.8);c['timelineStart']=1.5
    c.update(suite._normalize_clip(p,c));suite._save_project(p)
    suite.rate_stretch(pid,cid,ClipRateStretch(expectedRevision=suite.get_project(pid)['revision'],targetDuration=2))
    before=suite._load_project(pid);manager=EditCommandManager(suite,get_history(suite))
    manager.execute(pid,TemporalEditCommand(clip_id=cid,mode='extend',edge='start',value=.1))
    after=suite._load_project(pid);c=after['clips'][0];w=sampling_window(c)
    assert w.offset+w.start/w.rate==pytest.approx(-.6)
    first,last,offset=w.frame_bounds(fps)
    assert first==math.ceil(-.6*fps-1e-7) and last is not None and offset>=0
    filters,_,_=build_video_graph([dict(c,input=0,sourceLimit=4)],320,240,fps)
    graph=';'.join(filters)
    assert f'start_time={first/fps:.17g}' in graph
    assert f'trim=start_frame=0:end_frame={last-first}' in graph
    assert c['sourceStart']==.6 and c['sourceEnd']==2.3
    manager.undo(pid);assert suite._load_project(pid)['clips']==before['clips']
    manager.redo(pid);assert suite._load_project(pid)['clips']==after['clips']
