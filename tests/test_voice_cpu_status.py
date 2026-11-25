"""Low-memory CPU readiness remains a readable state rather than a crash."""
from types import SimpleNamespace
import pytest
from editor_core.voice import VoiceMixin
from editor_core import voice_cpu,omnivoice_runtime,voice_conversion_runtime


@pytest.mark.parametrize('free,clone,conversion',[(5,False,False),(9,False,True),(12,True,True)])
def test_workspace_reports_cpu_memory_admission_without_attribute_error(monkeypatch,free,clone,conversion):
    monkeypatch.setattr(omnivoice_runtime,'runtime_status',lambda:dict(ready=True,message='ready'))
    monkeypatch.setattr(voice_conversion_runtime,'runtime_status',lambda:dict(ready=True,message='ready'))
    monkeypatch.setattr(omnivoice_runtime,'load_runtime',lambda:{'cpuFallback':{'minimumFreeRamGb':10}})
    monkeypatch.setattr(voice_conversion_runtime,'load_runtime',lambda:{'cpuFallback':{'minimumFreeRamGb':6}})
    monkeypatch.setattr(voice_cpu,'available_ram_gb',lambda:free)
    service=SimpleNamespace(_voice_device_status=lambda runtime:dict(available=False,state='unavailable',cpuAvailable=True,cudaAvailable=False),
                            list_voice_profiles=lambda:[],_system_voices=lambda **kwargs:[])
    state=VoiceMixin.voice_workspace_state(service)
    assert state['cloneReady']==clone and state['conversionReady']==conversion
    if not clone:assert 'RAM' in state['cloneMessage']
    if not conversion:assert 'RAM' in state['conversionMessage']
