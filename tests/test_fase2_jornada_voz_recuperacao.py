"""V04.06 — falha no meio da jornada offline de voz e recuperação.

A jornada real já possui recibos próprios; aqui a lacuna era a falha
interrompendo o percurso. A síntese é PCM privado e o FFmpeg é o do projeto:
não há CUDA, microfone nem aceite auditivo nesta prova.
"""
import subprocess
import sys

import pytest

from desktop.controllers.voice_controller import VoiceController
from tests import test_voice_publication as _voice_publication
from tests.test_voice_publication import start, terminal  # noqa: F401


@pytest.fixture
def stage(voice_stage):
    return voice_stage


voice_stage = _voice_publication.stage


def test_falha_na_normalizacao_e_recuperacao_por_replay(stage, monkeypatch, tmp_path):
    suite, pid, _ = stage
    spawn = suite.start_process
    attempts = []

    def normalize_com_falha(job_id, factory, command, **kwargs):
        if (factory is subprocess.Popen and command and command[0] == suite.ffmpeg
                and not attempts):
            attempts.append('falha-induzida')
            failing = [sys.executable, '-c',
                       'import sys;sys.stderr.write("falha de disco induzida");sys.exit(9)']
            return spawn(job_id, subprocess.Popen, failing, **kwargs)
        return spawn(job_id, factory, command, **kwargs)

    monkeypatch.setattr(suite, 'start_process', normalize_com_falha)
    before = suite._project_path(pid).read_bytes()
    failed_job = start(stage, add=True)
    failed = terminal(suite, failed_job['jobId'])
    assert failed['status'] == 'failed'
    assert failed['error']['code'] == 'VOICE_POSTPROCESS_FAILED'
    assert suite._project_path(pid).read_bytes() == before
    assert not suite.get_project(pid)['assets'] and not suite.get_project(pid)['clips']
    assert not list((suite._project_dir(pid) / 'media').glob('*.wav'))

    # A interface recebe o erro e volta ao estado ocioso — não fica presa.
    controller = VoiceController(suite)
    errors = []
    controller.errorOccurred.connect(lambda message: errors.append(message))
    controller._project_id = pid
    controller._job_project = pid
    controller._job = failed
    controller._poll_job()
    assert errors and not controller.busy
    controller.recording.shutdown()

    # O pedido capturado é repetido pelo tipo correto, sem nova interface.
    retry = suite.retry_job(pid, failed_job['jobId'])
    assert retry['jobId'] != failed_job['jobId'] and retry['replayOf'] == failed_job['jobId']
    done = terminal(suite, retry['jobId'])
    assert done['status'] == 'completed', done
    asset = done['result']['asset']
    path, _ = suite.asset_path(pid, asset['assetId'])
    assert asset['assetId'] in {a['assetId'] for a in suite.get_project(pid)['assets']}
    assert suite._probe(path)['duration'] > 0
    assert suite.get_project(pid)['clips'][0]['assetId'] == asset['assetId']

    exported = tmp_path / 'narracao_recuperada.wav'
    suite.save_voice_audio(pid, asset['assetId'], exported)
    assert exported.stat().st_size > 44 and exported.read_bytes()[:4] == b'RIFF'


def test_falha_no_motor_de_conversao_preserva_o_contexto(stage, monkeypatch):
    """A metade conversão da jornada também falha sem sujar o projeto."""
    suite, pid, _ = stage
    data = {'captured': {'conversionRange': [0, 1], 'sourceAudioStream': 0},
            'device': 'cpu', 'input': '', 'reference': '', 'runtime': {}}

    def motor_indisponivel(*_args, **_kwargs):
        raise RuntimeError('O motor offline desapareceu no meio da conversão.')

    monkeypatch.setattr(suite, '_voice_conversion_process', motor_indisponivel)
    before = suite._project_path(pid).read_bytes()
    job = suite._create_job(pid, 'voice-conversion', 'Conversão interrompida')
    suite._voice_conversion_worker(job['jobId'], pid, data)
    state = terminal(suite, job['jobId'])
    assert state['status'] == 'failed'
    assert state['error']['code'] == 'VOICE_CONVERSION_FAILED'
    assert suite._project_path(pid).read_bytes() == before
    assert not suite.get_project(pid)['assets'] and not suite.get_project(pid)['clips']
