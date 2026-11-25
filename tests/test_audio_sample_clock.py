"""Read automation uses emitted sample time, regardless of incoming timestamps."""
import subprocess
import numpy as np
import pytest
from app.bootstrap import resolve_ffmpeg
from editor_core.audio_automation import volume_filter
from editor_core.keyframes import value_at


@pytest.mark.parametrize('rate,channels',[(44100,1),(48000,2)])
@pytest.mark.parametrize('kind',['linear','hold-next','bezier'])
def test_read_curve_matches_independent_samples_after_timestamp_jump(rate,channels,kind):
    count=round(.08*rate);times=np.arange(count)/rate
    x=np.stack([.1*np.sin(2*np.pi*(660+220*c)*times) for c in range(channels)],axis=1).astype('<f4')
    points=[dict(t=.01,v=.2,type=kind,out=.35),dict(t=.06,v=.8,type='linear',**{'in':-.15})]
    curve=volume_filter(points)
    # Shift the first PTS and jump again at a block boundary. Sample order is unchanged.
    graph=r"asetpts=N/SR/TB+5/TB+if(gte(N\,1024)\,3/TB\,0),"+curve
    command=[str(resolve_ffmpeg()),'-v','error','-f','f32le','-ar',str(rate),'-ac',str(channels),'-i','pipe:0',
        '-af',graph,'-f','f32le','pipe:1']
    p=subprocess.run(command,input=x.tobytes(),capture_output=True,timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert p.returncode==0 and not p.stderr.strip(),p.stderr
    actual=np.frombuffer(p.stdout,dtype='<f4').reshape(-1,channels)
    gain=np.array([value_at(points,float(t)) for t in times]);expected=x*gain[:,None]
    assert actual.shape==expected.shape
    assert float(np.max(np.abs(actual-expected)))<2e-8


from tests.test_preview_dependencies import setup_plan as shared_setup_plan,plan
setup_plan=shared_setup_plan


def test_read_clock_migrates_both_cache_identities(setup_plan,monkeypatch):
    import editor_core.preview_cache as cache
    import desktop.controllers.preview_controller as preview
    from types import SimpleNamespace
    project=dict(projectId='project',revision=1,assets=[])
    instance=SimpleNamespace(_divisor=1,_high_quality=True,_region_only=False)
    current=plan(setup_plan);identity=preview.PreviewController._fingerprint(instance,project)
    monkeypatch.setattr(cache,'CACHE_VERSION',40);monkeypatch.setattr(preview,'RENDER_CACHE_VERSION',34)
    previous=plan(setup_plan);old_identity=preview.PreviewController._fingerprint(instance,project)
    assert identity!=old_identity and all(a['key']!=b['key'] for a,b in zip(current,previous,strict=True))
