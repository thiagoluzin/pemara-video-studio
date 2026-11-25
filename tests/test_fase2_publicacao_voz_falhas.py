"""V04.05 — falha induzida na publicação atômica de voz.

ENOSPC é provocado no arquivo WAV (não apenas no save do projeto) e o
conflito de contexto é provocado pela API pública de sequências do editor.
A síntese é PCM privado: nenhuma destas provas avalia qualidade de voz.
"""
import errno
from types import SimpleNamespace

import pytest

from editor_core import voice_output
from tests import test_voice_publication as _voice_publication
from tests.test_voice_publication import start, terminal  # noqa: F401


@pytest.fixture
def stage(voice_stage):
    return voice_stage


voice_stage = _voice_publication.stage


@pytest.mark.parametrize('add', [True, False])
def test_enospc_na_escrita_do_wav_nao_publica_asset(stage, monkeypatch, add):
    suite, pid, _ = stage
    before = suite._project_path(pid).read_bytes()

    def no_space(_source, destination, *_args, **_kwargs):
        destination.write(b'RIFF')  # arquivo parcial real, precisa ser removido
        raise OSError(errno.ENOSPC, 'Disco cheio durante a publicação da voz')

    monkeypatch.setattr(voice_output.shutil, 'copyfileobj', no_space)
    job = start(stage, add=add)
    state = terminal(suite, job['jobId'])
    assert state['status'] == 'failed'
    assert suite._project_path(pid).read_bytes() == before
    assert not suite.get_project(pid)['assets'] and not suite.get_project(pid)['clips']
    assert not list((suite._project_dir(pid) / 'media').glob('*.wav'))


def test_troca_de_sequencia_durante_a_sintese_bloqueia_a_publicacao(stage, monkeypatch):
    from editor_suite import SequenceCreate, SequenceOpen

    suite, pid, _ = stage
    provider = suite._elevenlabs_provider()

    def synthesize(**kwargs):
        project = suite.get_project(pid)
        created = suite.create_sequence(pid, SequenceCreate(
            expectedRevision=project['revision'], name='Sequência concorrente'))
        target = next(s['sequenceId'] for s in created['sequences']
                      if s['sequenceId'] != project['activeSequenceId'])
        suite.open_sequence(pid, SequenceOpen(
            expectedRevision=created['revision'], sequenceId=target))
        return provider.synthesize(**kwargs)

    monkeypatch.setattr(suite, '_elevenlabs_provider', lambda: SimpleNamespace(synthesize=synthesize))
    before = suite._project_path(pid).read_bytes()
    job = start(stage, add=True)
    state = terminal(suite, job['jobId'])
    assert state['status'] == 'failed'
    assert state['error']['code'] == 'VOICE_PUBLICATION_STALE'
    assert suite._project_path(pid).read_bytes() != before  # a troca do usuário sobreviveu
    assert not suite.get_project(pid)['assets'] and not suite.get_project(pid)['clips']
    assert not list((suite._project_dir(pid) / 'media').glob('*.wav'))
