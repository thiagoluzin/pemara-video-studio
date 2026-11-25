"""Audio preset chain ownership, compatibility and usable controller identity."""
import copy
import pytest
from editor_core.presets import Preset,PRESETS,apply_preset,validate_preset,preset_from_json,preset_to_json
from desktop.controllers.timeline_controller import TimelineController

def chain():return [{'id':'saved','type':'low_pass','params':{'frequencia':900,'polo':2},'enabled':False}]

def test_audio_effect_preset_roundtrip_preserves_parameters_order_and_disabled_state():
    raw={'pvsPreset':1,'id':'audio-stack','label':'Audio','kind':'audio','campos':{'audioEffects':chain()}}
    parsed=validate_preset(raw);assert parsed['ok'],parsed
    reopened=preset_from_json(preset_to_json(parsed['preset']));assert reopened['ok']
    assert reopened['preset'].campos==parsed['preset'].campos
    assert reopened['preset'].campos['audioEffects'][0]['params']['frequencia']==900
    assert reopened['preset'].campos['audioEffects'][0]['enabled'] is False

def test_audio_preset_appends_with_independent_ids_and_does_not_mutate_template_or_existing_chain():
    preset=Preset('audio-stack','Audio','audio',{'audioEffects':chain()},builtin=False)
    before=copy.deepcopy(preset.campos);existing=chain();patch=apply_preset(preset,atual={'audioEffects':existing},modo='acrescentar')
    assert len(patch['audioEffects'])==2 and len({e['id'] for e in patch['audioEffects']})==2
    assert patch['audioEffects'][0]['id']==existing[0]['id']
    patch['audioEffects'][1]['params']['frequencia']=2000
    assert preset.campos==before and existing==chain()

def test_audio_preset_append_refuses_overflow_instead_of_dropping_filters():
    from editor_core.audio_registry import MAX_AUDIO_EFFECTS
    preset=Preset('audio-stack','Audio','audio',{'audioEffects':chain()})
    with pytest.raises(ValueError,match='limite'):
        apply_preset(preset,atual={'audioEffects':chain()*MAX_AUDIO_EFFECTS},modo='acrescentar')

def test_volume_only_legacy_audio_presets_remain_exact_and_keep_existing_chain():
    expected=dict(PRESETS['audio_fundo'].campos)
    assert apply_preset(PRESETS['audio_fundo'],atual={'audioEffects':chain()})==expected
    with pytest.raises(ValueError):apply_preset(PRESETS['audio_fundo'],modo='acrescentar')

def test_legacy_audio_effects_receive_stable_editable_ids_without_writing_on_read():
    clip={'clipId':'legacy-audio','audioEffects':[{'type':'low_pass','params':{'frequencia':900}},{'type':'low_pass','params':{'frequencia':1800}}]};before=copy.deepcopy(clip)
    first=TimelineController._audio_do_clipe(clip);second=TimelineController._audio_do_clipe(clip)
    assert first==second and len({e['id'] for e in first})==2 and clip==before

def test_unknown_audio_effect_import_warns_and_keeps_only_applicable_filters():
    raw={'pvsPreset':1,'label':'Future','kind':'audio','campos':{'audioEffects':[*chain(),{'type':'future-filter'}]}}
    result=validate_preset(raw);assert result['ok'] and result['avisos']
    assert len(result['preset'].campos['audioEffects'])==1


def test_discrete_audio_poles_have_core_owned_step_and_match_existing_dsp_integer_value():
    from editor_core.audio_registry import audio_effect_specs,normalize_audio_values
    low=next(e for e in audio_effect_specs() if e['id']=='low_pass')
    assert next(p for p in low['params'] if p['key']=='polo')['step']==1
    assert normalize_audio_values('low_pass',{'polo':1.9})['polo']==1


@pytest.mark.ffmpeg
@pytest.mark.parametrize('mode',['effect','variant'])
def test_limiter_keeps_declared_ceiling_and_sample_positions(mode):
    import shutil,subprocess
    import numpy as np
    from editor_core.audio_registry import build_audio_effect
    from engines.audio.filters import build_af
    source=np.zeros(4800,dtype='<f4');positions=np.array([0,960,2400,4799]);source[positions]=.5
    effect=build_audio_effect('limiter',{'teto':.2,'ataque':5}) if mode=='effect' else build_af([{'op':'limit'}])
    process=subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','f32le','-ar','48000','-ac','1','-i','pipe:0','-af',effect,'-f','f32le','pipe:1'],input=source.tobytes(),capture_output=True,timeout=15)
    assert process.returncode==0,process.stderr
    actual=np.frombuffer(process.stdout,dtype='<f4');assert len(actual)==len(source)
    assert np.array_equal(np.flatnonzero(abs(actual)>.1),positions)
    assert max(abs(actual))<=(.2001 if mode=='effect' else .5001)

@pytest.mark.ffmpeg
def test_caption_audio_mix_does_not_amplify_or_delay_the_two_source_signal(tmp_path):
    import wave
    import numpy as np
    from app.bootstrap import create_suite,shutdown_suite
    from editor_suite import ProjectCreate,ClipCreate
    suite=create_suite(tmp_path/'data')
    try:
        pid=suite.create_project(ProjectCreate(name='Caption audio'))['projectId'];positions=np.array([0,1600,8000,15999])
        samples=np.full(16000,.1,dtype=float);samples[positions]=.3
        pcm=np.round(samples*32767).astype('<i2')
        for index,track in enumerate(('voice','music')):
            path=tmp_path/f'source-{index}.wav'
            with wave.open(str(path),'wb') as output:output.setnchannels(1);output.setsampwidth(2);output.setframerate(16000);output.writeframes(pcm.tobytes())
            aid=suite.add_local_file(pid,path)['assetId'];suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track=track,assetId=aid,sourceStart=0,sourceEnd=1))
        project=suite.get_project(pid);job=suite._create_job(pid,'captions','Audio preparation only');target=tmp_path/'prepared.wav'
        assert suite._prepare_caption_audio(job['jobId'],project,{'source':'project'},target)
        with wave.open(str(target),'rb') as output:actual=np.frombuffer(output.readframes(output.getnframes()),dtype='<i2').astype(float)/32768
        assert len(actual)==16000 and np.array_equal(np.flatnonzero(actual>.5),positions)
        assert abs(float(np.median(actual))-.2)<.0003
    finally:shutdown_suite(suite)
