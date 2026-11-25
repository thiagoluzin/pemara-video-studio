"""Physical-frame bounds for held images; small FFV1 sources, no screen/audio."""
import subprocess
import shutil
from fractions import Fraction

import pytest

from tests.test_sequences import suite as shared_suite, _pid, _inject_asset
from editor_core.common import ClipCreate, ClipSlip, EditorSuiteError
from editor_core.frame_index import BoundedFrameProbe, FrameProbeError
from editor_core.trim_ops import _frozen_source_start

suite = shared_suite


@pytest.fixture()
def frozen(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, 'freeze01', 'video', 10)
    path = suite._project_dir(pid)/'sparse.mkv'
    subprocess.run([suite.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'testsrc2=size=64x48:rate=30:duration=10', '-vf',
        'select=eq(n\\,0)+eq(n\\,30)+eq(n\\,270)+eq(n\\,295)',
        '-fps_mode', 'passthrough', '-c:v', 'ffv1', str(path)],
        check=True, timeout=30, capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW)
    p = suite._load_project(pid)
    p['assets'][0]['relativePath'] = path.name
    suite._save_project(p)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video',
        assetId='freeze01', sourceStart=0, sourceEnd=2, freeze=True))
    return suite, pid, p['clips'][0]['clipId'], path


@pytest.mark.parametrize('delta,expected', [(8.5,8.5),(100,9.833),(-100,0)])
def test_hold_duration_is_not_source_consumption(frozen, delta, expected):
    suite,pid,cid,path = frozen
    before = suite._load_project(pid)
    p = suite.slip_clip(pid,cid,ClipSlip(expectedRevision=before['revision'],delta=delta))['project']
    clip = p['clips'][0]
    assert clip['sourceStart'] == expected
    assert clip['sourceEnd'] == round(expected+2,6) and clip['duration'] == 2
    assert p['revision'] == before['revision']+1
    assert {k:v for k,v in clip.items() if k not in ('sourceStart','sourceEnd')} == {
        k:v for k,v in before['clips'][0].items() if k not in ('sourceStart','sourceEnd')}
    observed = BoundedFrameProbe(suite.ffprobe).read(path,Fraction(str(expected)),Fraction(str(expected))+1)
    assert any(p >= Fraction(str(expected)) for p in observed.decoder_pts)


def test_failed_frame_probe_does_not_write(frozen,monkeypatch):
    suite,pid,cid,_ = frozen
    path = suite._project_path(pid); before = path.read_bytes()
    def fail(*args,**kwargs):
        raise FrameProbeError('unit injected read failure')
    monkeypatch.setattr(BoundedFrameProbe,'read',fail)
    with pytest.raises(EditorSuiteError) as err:
        suite.slip_clip(pid,cid,ClipSlip(expectedRevision=suite.get_project(pid)['revision'],delta=100))
    assert err.value.code == 'SLIP_FRAME_UNAVAILABLE' and path.read_bytes() == before


def test_source_quantization_never_rounds_past_eof(frozen):
    suite,pid,cid,_ = frozen
    p = suite._load_project(pid); clip = p['clips'][0]
    assert _frozen_source_start(suite,p,clip,10,10) == 9.833


def test_mapped_frozen_member_slip_preserves_hold_and_shared_history(frozen):
    from tests.test_composition_view_edits import fixture
    from copilot.task_groups import get_history
    suite,_,_,source = frozen
    pid,timeline,cid = fixture(suite,'child-freeze')
    try:
        p = suite._load_project(pid)
        path = suite._project_dir(pid)/'physical.mkv'
        shutil.copy2(source,path)
        p['assets'][0]['relativePath'] = path.name
        suite._save_project(p);timeline.refresh()
        before = suite._load_project(pid)
        views = timeline.compositionMemberViews(cid)
        row = next(v for v in views['views'] if v['clipId']==cid)
        captured = timeline.beginCompositionSlipDialog(cid,row['viewId'],views['contextToken'])
        assert captured['ok']
        assert timeline.slipSelected(8.5,captured['targetId'],captured['token'])
        changed = suite._load_project(pid)
        clip = next(c for c in changed['clips'] if c['clipId']==cid)
        assert (clip['sourceStart'],clip['sourceEnd'],clip['duration']) == (8.5,10.5,2)
        assert changed['compositionGroups']==before['compositionGroups']
        assert changed['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==changed['clips']
    finally:
        timeline.deleteLater()
