"""V02.04 — OOM/timeout reais no worker offline de voz e recuperação limpa.

Nenhum teste usa CUDA, microfone ou modelo neural: a falha é induzida em
processos filhos reais e no guard de memória que o editor usa em produção.
"""
import sys

import pytest

from editor_core import voice_cpu
from editor_core.common import EditorSuiteError
from editor_suite import EditorSuite


@pytest.fixture
def suite(tmp_path):
    instance = EditorSuite(tmp_path / 'suite')
    yield instance
    instance.shutdown()


def _job(suite):
    return suite._create_job('', 'voice-conversion', 'Sonda de robustez do worker')['jobId']


def test_timeout_real_mata_o_filho_e_libera_o_slot(suite):
    job_id = _job(suite)
    child = [sys.executable, '-c', 'import time; time.sleep(30)']
    with pytest.raises(EditorSuiteError) as error:
        suite._voice_conversion_process(job_id, child, timeout=1)
    assert error.value.code == 'VOICE_CONVERSION_TIMEOUT'
    assert job_id not in suite.job_service.processes
    # O mesmo job volta a aceitar um processo: não ficou preso ao filho morto.
    assert suite._voice_conversion_process(
        job_id, [sys.executable, '-c', 'print("ready")'], timeout=5) == {'ok': True}


def test_oom_real_no_guard_de_cpu_mata_o_filho_e_recupera(suite, monkeypatch):
    job_id = _job(suite)
    monkeypatch.setattr(voice_cpu, 'available_ram_gb', lambda: 1.0)
    child = [sys.executable, '-c', 'import time; time.sleep(30)']
    with pytest.raises(EditorSuiteError) as error:
        suite._voice_conversion_process(job_id, child, timeout=8, cpu=True)
    assert error.value.code == 'VOICE_CPU_MEMORY'
    assert 'RAM' in str(error.value)
    assert job_id not in suite.job_service.processes
    # Com RAM normal, o guard não elimina a próxima inferência.
    monkeypatch.setattr(voice_cpu, 'available_ram_gb', lambda: 16.0)
    assert suite._voice_conversion_process(
        job_id, [sys.executable, '-c', 'print("ready")'], timeout=5, cpu=True) == {'ok': True}


def test_worker_falho_limpa_job_slot_e_diretorio(suite, monkeypatch):
    job_id = _job(suite)
    suite._voice_gpu_job_id = job_id
    work = suite.runtime_root / job_id

    def timeout(*_args, **_kwargs):
        raise EditorSuiteError('VOICE_CONVERSION_TIMEOUT', 'Timeout induzido na inferência.', 504)

    monkeypatch.setattr(suite, '_voice_conversion_process', timeout)
    data = {'captured': {'conversionRange': [0, 1], 'sourceAudioStream': 0},
            'device': 'cpu', 'input': '', 'reference': '', 'runtime': {}}
    suite._voice_conversion_worker(job_id, 'projeto-fake', data)

    job = suite.get_job(job_id)
    assert job['status'] == 'failed' and job['error']['code'] == 'VOICE_CONVERSION_TIMEOUT'
    assert suite._voice_gpu_job_id == ''
    assert not work.exists()
    assert job_id not in suite.job_service.processes
