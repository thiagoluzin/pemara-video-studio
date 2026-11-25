"""Audio positions use output samples, independently of source sample rate."""
import subprocess

import numpy as np
import pytest

from app.bootstrap import resolve_ffmpeg
from editor_core.render_graph import delay_audio


@pytest.mark.parametrize('native_rate',[44100,48000,96000])
def test_fractional_delay_places_first_sample_on_the_mix_clock(native_rate):
    filters,labels=delay_audio(['0:a'],[.586421])
    assert 'adelay=28148S:all=1' in filters[0]
    result=subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i',
        f'aevalsrc=0.25:s={native_rate}:d=0.01','-filter_complex',';'.join(filters),
        '-map',f'[{labels[0]}]','-ar','48000','-f','f32le','pipe:1'],capture_output=True,
        timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert result.returncode==0 and not result.stderr,result.stderr
    audio=np.frombuffer(result.stdout,dtype='<f4')
    assert np.all(audio[:28148]==0)
    assert abs(float(audio[28148])-.25)<.001


def test_submillisecond_delay_is_not_discarded():
    filters,_=delay_audio(['source'],[.000125])
    assert 'adelay=6S:all=1' in filters[0]


def test_zero_delay_is_still_a_noop():
    assert delay_audio(['source'],[0])==([],['source'])


def test_fractional_delay_positions_all_six_channels():
    filters,labels=delay_audio(['0:a'],[.586421])
    result=subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i',
        'aevalsrc=0.1|0.2|0.3|0.4|0.5|0.6:s=48000:c=5.1:d=0.01',
        '-filter_complex',';'.join(filters),'-map',f'[{labels[0]}]','-ar','48000','-f','f32le','pipe:1'],
        capture_output=True,timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert result.returncode==0 and not result.stderr,result.stderr
    audio=np.frombuffer(result.stdout,dtype='<f4').reshape(-1,6)
    assert np.all(audio[:28148]==0)
    assert np.allclose(audio[28148],[.1,.2,.3,.4,.5,.6],atol=1e-6)
