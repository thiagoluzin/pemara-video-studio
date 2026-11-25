"""Distinct CPU conversion acceptance and source-scope application invariants."""
import json,uuid
from pathlib import Path
import pytest
from editor_core.common import EditorSuiteError
from editor_core import voice_conversion_runtime,voice_cpu
from editor_core.audio_streams import media_source_key
from tests.test_source_action_scope import suite as shared_suite,seed
suite=shared_suite
ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def runtime(monkeypatch):
    monkeypatch.setenv('PVS_VOICE_CONVERSION_CONFIG',str(ROOT/'artifacts/conversion_cpu_20261102/candidate-config.json'))
    return voice_conversion_runtime.load_runtime()


def test_cpu_conversion_needs_own_real_signal_and_text_proof(runtime,monkeypatch):
    assert runtime['cpuFallback'] and runtime['cpuFallback']['minimumFreeRamGb']==6
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:8)
    result=voice_cpu.cpu_admission(runtime,dict(cpuAvailable=True,cudaAvailable=False));assert result['device']=='cpu'
    assert voice_cpu.cpu_admission(runtime,dict(cpuAvailable=True,cudaAvailable=None)) is None


def test_synthesis_cpu_proof_cannot_enable_conversion(runtime,monkeypatch,tmp_path):
    cfg=json.loads(Path(runtime['configPath']).read_text());proof=ROOT/'voice_workers/cpu-validation.json'
    cfg['cpuFallback'].update(validationPath=str(proof),validationSha256=voice_conversion_runtime.sha(proof))
    target=tmp_path/'config.json';target.write_text(json.dumps(cfg));monkeypatch.setenv('PVS_VOICE_CONVERSION_CONFIG',str(target))
    result=voice_conversion_runtime.load_runtime();assert result['cpuFallback'] is None and result['cpuFallbackError']


def test_conversion_cpu_memory_guard_is_independent_of_gpu_readiness(runtime,monkeypatch):
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:5)
    with pytest.raises(EditorSuiteError) as error:voice_cpu.cpu_admission(runtime,dict(cpuAvailable=True,cudaAvailable=False))
    assert error.value.code=='VOICE_CPU_MEMORY'


def converted_asset(suite,pid,cid):
    p=suite._load_project(pid);clip=next(c for c in p['clips'] if c['clipId']==cid);original=next(a for a in p['assets'] if a['assetId']==clip['assetId']);aid=uuid.uuid4().hex
    p['assets'].append(dict(assetId=aid,kind='audio',duration=10,hasAudio=True,source='voice-conversion',sourceAssetId=clip['assetId'],sourceMediaKey=media_source_key(original),sourceAudioStream=0,conversionClipId=cid,conversionSequenceId=p['activeSequenceId'],conversionClipAssetId=clip['assetId'],conversionRange=[clip.get('sourceStart',0),clip['sourceEnd']]))
    suite._save_project(p);return aid


@pytest.mark.parametrize('reason',['parent','source-track'])
def test_apply_converted_voice_respects_composition_locks(suite,reason):
    pid,t,ids=seed(suite)
    try:
        aid=converted_asset(suite,pid,ids[0]);p=suite._load_project(pid)
        if reason=='parent':p['compositionGroups'][0]['parent']['locked']=True
        else:next(x for x in p['compositionGroups'][0]['sequence']['tracks'] if x['trackId']=='video')['locked']=True
        suite._save_project(p);before=suite._project_path(pid).read_bytes()
        with pytest.raises(EditorSuiteError) as error:suite.apply_voice_conversion(pid,ids[0],aid,suite.get_project(pid)['revision'])
        assert error.value.code==('COMPOSITION_LOCKED' if reason=='parent' else 'TRACK_LOCKED')
        assert suite._project_path(pid).read_bytes()==before
    finally:t.deleteLater()


def test_converted_member_audio_lane_belongs_to_its_source(suite):
    from editor_core.av_links import relation
    from editor_core.composition_tracks import source_context
    pid,t,ids=seed(suite)
    try:
        aid=converted_asset(suite,pid,ids[0]);before=suite._load_project(pid);suite.apply_voice_conversion(pid,ids[0],aid,before['revision']);after=suite._load_project(pid)
        pair=relation(after,ids[0]);audio=next(c for c in pair if c['avLinkRole']=='audio');context=source_context(after,list(reversed(audio['compositionGroupIds'])))
        assert any(track['trackId']==audio['trackId'] for track in context['tracks'])
        assert after['tracks']==before['tracks']
        assert audio['timelineStart']==before['clips'][0]['timelineStart'] and audio['compositionGroupIds']==before['clips'][0]['compositionGroupIds']
    finally:t.deleteLater()
