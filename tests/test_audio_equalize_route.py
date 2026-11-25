"""Registered EQ must change frequency response, preserve headroom and explicit audio ordinal."""
import hashlib
import json
import subprocess

import numpy as np
import pytest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_suite import EditorSuite, ProjectCreate, EditorSuiteError
from copilot.tool_router import call
from engines.audio.filters import build_af, validate_ops


@pytest.fixture()
def studio(tmp_path):
    suite = EditorSuite(tmp_path / 'studio', ffmpeg=resolve_ffmpeg(), ffprobe=resolve_ffprobe())
    try:
        yield suite, suite.create_project(ProjectCreate(name='EQ por banda'))['projectId'], tmp_path
    finally:
        shutdown_suite(suite)


def decoded(path):
    raw = subprocess.run([resolve_ffmpeg(), '-v', 'error', '-i', str(path), '-ac', '1', '-ar', '48000',
        '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    pcm = np.frombuffer(raw, dtype='<f4')
    assert np.isfinite(pcm).all()
    return pcm


def spectral_ratio(pcm):
    sample = pcm[24000:120000]
    spectrum = np.abs(np.fft.rfft(sample))
    return float(20 * np.log10(spectrum[880] / spectrum[8000]))


def make_source(path, amplitude=.025):
    subprocess.run([resolve_ffmpeg(), '-v', 'error', '-y', '-f', 'lavfi', '-i',
        f'aevalsrc={amplitude}*sin(2*PI*440*t)+{amplitude}*sin(2*PI*4000*t):s=48000:d=3',
        str(path)], check=True, timeout=30)


@pytest.mark.parametrize('gain', [6, -6])
def test_equalize_changes_selected_band_not_global_loudness(studio, gain):
    suite, pid, tmp_path = studio
    source = tmp_path / 'two_tones.wav'
    make_source(source)
    before_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    aid = suite.add_local_file(pid, source)['assetId']
    bands = [{'frequencyHz': 440, 'gainDb': gain, 'q': 4}]
    result = call(suite, pid, 'audio.equalize', {'assetId': aid, 'bands': bands})
    variant = result['asset']
    target = suite.asset_path(pid, variant['assetId'])[0]
    delta = spectral_ratio(decoded(target)) - spectral_ratio(decoded(source))
    assert abs(delta - gain) < .15, delta
    assert variant['audioOps'] == [{'op': 'equalize', 'bands': [{**bands[0]}]}]
    assert '[equalize]' in variant['name'] and '[normalize]' not in variant['name']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before_hash


def test_equalize_float_wav_preserves_headroom_before_clip_gain(studio):
    suite, pid, tmp_path = studio
    source = tmp_path / 'headroom.wav'
    make_source(source, .3)
    aid = suite.add_local_file(pid, source)['assetId']
    variant = call(suite, pid, 'audio.equalize', {'assetId': aid,
        'bands': [{'frequencyHz': 440, 'gainDb': 18, 'q': 4}]})['asset']
    target = suite.asset_path(pid, variant['assetId'])[0]
    pcm = decoded(target)
    assert np.abs(pcm).max() > 2
    probe = json.loads(subprocess.run([resolve_ffprobe(), '-v', 'error', '-show_streams', '-of', 'json',
        str(target)], check=True, capture_output=True, timeout=30).stdout)
    assert probe['streams'][0]['codec_name'] == 'pcm_f32le'


@pytest.mark.parametrize('bands', [None, [], [{'frequencyHz': 440}],
    [{'frequencyHz': True, 'gainDb': 6}], [{'frequencyHz': 440, 'gainDb': '6'}],
    [{'frequencyHz': 440, 'gainDb': float('nan')}], [{'frequencyHz': 440, 'gainDb': 25}],
    [{'frequencyHz': 440, 'gainDb': 6, 'q': 0}], [{'frequencyHz': 440, 'gainDb': 6, 'filter': 'evil'}]])
def test_invalid_eq_is_refused_before_any_file_or_project_write(studio, bands):
    suite, pid, tmp_path = studio
    source = tmp_path / 'valid.wav'
    make_source(source)
    aid = suite.add_local_file(pid, source)['assetId']
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    files = set(path.parent.joinpath('media').iterdir())
    with pytest.raises(EditorSuiteError) as exc:
        call(suite, pid, 'audio.equalize', {'assetId': aid, 'bands': bands})
    assert exc.value.code == 'INVALID_AUDIO_EQ'
    assert path.read_bytes() == before and set(path.parent.joinpath('media').iterdir()) == files


def test_multiple_bands_and_limit_compose_without_hidden_normalization():
    ops = validate_ops([{'op': 'equalize', 'bands': [{'frequencyHz': 440, 'gainDb': 6},
        {'frequencyHz': 4000, 'gainDb': -3, 'q': 2}]}, {'op': 'limit'}])
    filt = build_af(ops)
    assert filt.count('equalizer=') == 2 and 'alimiter=' in filt and 'loudnorm' not in filt


@pytest.mark.parametrize('tool,args', [('audio.normalize', {}), ('audio.apply_role', {'role': 'music'}),
    ('audio.equalize', {'bands': [{'frequencyHz': 880, 'gainDb': 6, 'q': 4}]})])
def test_audio_tool_processing_preserves_explicit_second_stream(studio, tool, args):
    suite, pid, tmp_path = studio
    source = tmp_path / 'dual.mkv'
    subprocess.run([resolve_ffmpeg(), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=3',
        '-f', 'lavfi', '-i', 'sine=frequency=880:duration=3', '-f', 'lavfi', '-i', 'color=red:s=64x64:r=5:d=3',
        '-map', '2:v', '-map', '0:a', '-map', '1:a', '-c:v', 'libx264', '-c:a', 'pcm_s16le', str(source)],
        check=True, timeout=30)
    aid = suite.add_local_file(pid, source)['assetId']
    result = call(suite, pid, tool, {**args, 'assetId': aid, 'audioStream': 1})['asset']
    pcm = decoded(suite.asset_path(pid, result['assetId'])[0])[24000:120000]
    peak = np.abs(np.fft.rfft(pcm)).argmax() * 48000 / len(pcm)
    assert abs(peak - 880) < 2
    assert result['sourceAudioStream'] == 1


def test_audio_tool_analysis_preserves_explicit_stream(studio):
    suite, pid, tmp_path = studio
    source = tmp_path / 'analysis.mkv'
    subprocess.run([resolve_ffmpeg(), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=3',
        '-f', 'lavfi', '-i', "sine=frequency=880:duration=3,volume=0:enable='lt(t,1.2)'",
        '-f', 'lavfi', '-i', 'color=red:s=64x64:r=5:d=3', '-map', '2:v', '-map', '0:a', '-map', '1:a',
        '-c:v', 'libx264', '-c:a', 'pcm_s16le', str(source)], check=True, timeout=30)
    aid = suite.add_local_file(pid, source)['assetId']
    analysis = call(suite, pid, 'audio.detect_silence', {'assetId': aid, 'audioStream': 1})['analysis']
    assert analysis['audioStream'] == 1 and len(analysis['silences']) == 1
    assert abs(analysis['silences'][0]['end'] - 1.2) < .05
