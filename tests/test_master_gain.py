"""The final safety limiter preserves quiet gain and the declared .95 ceiling."""
import shutil
import subprocess
import numpy as np
import pytest
from editor_core.render_graph import mix_audio, build_submix_graph
from editor_core.submix import MASTER, normalize_submixes

pytestmark=pytest.mark.ffmpeg


def graph(mode):
    if mode=='single':return mix_audio(['0:a'])
    if mode=='mix':return ['[0:a]asplit=2[a][b]',*mix_audio(['a','b'])]
    nodes,label=build_submix_graph([('0:a',MASTER)],normalize_submixes([]))
    return [*nodes,f'[{label}]anull[aout]']


@pytest.mark.parametrize('mode',['single','mix','master'])
@pytest.mark.parametrize('peak',[.1,1.2])
def test_safety_limiter_does_not_apply_makeup_gain(mode,peak):
    ff=shutil.which('ffmpeg')
    assert ff, 'FFmpeg is required for the real output proof'
    wave=(peak*np.sin(2*np.pi*440*np.arange(48000)/48000)).astype('<f4')
    source=np.column_stack([wave,wave]).astype('<f4')
    result=subprocess.run([ff,'-v','error','-f','f32le','-ar','48000','-ac','2','-i','pipe:0',
        '-filter_complex',';'.join(graph(mode)),'-map','[aout]','-f','f32le','pipe:1'],
        input=source.tobytes(),capture_output=True,timeout=20)
    assert result.returncode==0 and not result.stderr,result.stderr
    actual=np.frombuffer(result.stdout,dtype='<f4').reshape(-1,2)
    assert actual.shape==source.shape
    if peak<.95:
        np.testing.assert_allclose(actual,source,rtol=1e-5,atol=1e-6)
    else:
        assert .93<float(np.max(np.abs(actual)))<=.95001
