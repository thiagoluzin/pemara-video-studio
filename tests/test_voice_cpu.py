"""CPU fallback requires genuine retained generation proof and live admission."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from editor_core.common import EditorSuiteError
from editor_core.omnivoice_runtime import load_runtime
from editor_core import voice_cpu
from editor_core.omnivoice_adapter import gpu_admission
ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def runtime(monkeypatch):
    path=ROOT/'artifacts/voice_cpu_20261102/candidate-config.json'
    monkeypatch.setenv('PVS_OMNIVOICE_CONFIG',str(path));return load_runtime()


def service(state):
    return SimpleNamespace(_voice_device_status=lambda _:state,_voice_gpu_job_id='',_free_vram_gb=lambda:8)


def test_cpu_requires_retained_real_worker_proof(runtime,monkeypatch):
    assert runtime['cpuFallback'] and runtime['cpuFallback']['minimumFreeRamGb']==10
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:12)
    result=gpu_admission(service(dict(available=False,state='unavailable',cpuAvailable=True,cudaAvailable=False)),{'runtime':runtime})
    assert result['device']=='cpu' and result['ready']


@pytest.mark.parametrize('missing',['worker','report','output'])
def test_tampered_cpu_proof_does_not_disable_valid_gpu_runtime(runtime,monkeypatch,tmp_path,missing):
    cfg=json.loads(Path(runtime['configPath']).read_text());entry=cfg['cpuFallback']
    if missing=='worker':entry['workerPath']=str(tmp_path/'missing.py')
    if missing=='report':entry['validationReportPath']=str(tmp_path/'missing.json')
    if missing=='output':
        report=json.loads(Path(entry['validationReportPath']).read_text());report['outputPath']=str(tmp_path/'missing.wav')
        path=tmp_path/'report.json';path.write_text(json.dumps(report));entry['validationReportPath']=str(path);entry['validationReportPathSha256']=voice_cpu.sha(path)
    config=tmp_path/'config.json';config.write_text(json.dumps(cfg));monkeypatch.setenv('PVS_OMNIVOICE_CONFIG',str(config))
    result=load_runtime();assert result['cpuFallback'] is None and result['cpuFallbackError']
    gpu=gpu_admission(service(dict(available=True,state='available')),{'runtime':result});assert gpu['device']=='cuda:0'


@pytest.mark.parametrize('device',[dict(available=False,state='checking',reason='checking'),dict(available=False,state='unavailable',cpuAvailable=True,cudaAvailable=None,reason='unknown'),dict(available=False,state='unavailable',cpuAvailable=False,cudaAvailable=False,reason='unavailable')])
def test_cpu_never_ready_by_files_alone(runtime,device,monkeypatch):
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:12)
    with pytest.raises(EditorSuiteError) as error:
        gpu_admission(service(device),{'runtime':runtime})
    assert error.value.code in ('VOICE_DEVICE_CHECKING','VOICE_DEVICE_UNAVAILABLE')


def test_cpu_memory_and_busy_admission(runtime,monkeypatch):
    state=dict(available=False,state='unavailable',cpuAvailable=True,cudaAvailable=False)
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:9)
    with pytest.raises(EditorSuiteError) as error:gpu_admission(service(state),{'runtime':runtime})
    assert error.value.code=='VOICE_CPU_MEMORY'
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:12);s=service(state);s._voice_gpu_job_id='other';s.get_job=lambda _:dict(status='running')
    with pytest.raises(EditorSuiteError) as error:gpu_admission(s,{'runtime':runtime})
    assert error.value.code=='VOICE_GPU_BUSY'


def test_cpu_memory_guard_terminates_only_its_owned_process(monkeypatch):
    import threading
    event=threading.Event()
    class Process:
        def poll(self):return None
        def kill(self):event.set()
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:1)
    guard=voice_cpu.CpuMemoryGuard(Process())
    try:assert event.wait(3) and guard.reason
    finally:guard.close()
    assert not guard.thread.is_alive()
