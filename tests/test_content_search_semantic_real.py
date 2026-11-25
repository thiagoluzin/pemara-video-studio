"""Busca semantica no indice real, com o modelo local e parafrases conhecidas.

Ensaio de aceite: exige `PVS_ENSAIO=1`, le a inferencia retida da entrega de
16/10 (sem refazer inferencia) e grava o recibo da rodada em pasta nova.
Sem tela, sem microfone e sem audio.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import time
import urllib.request

import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest

from editor_core.content_index import fingerprint, runtime
from tests.test_commands_desktop import stage as stage, evaluate

BASE = Path('D:/Pemara_editor/artifacts/final_delivery_20261016')
pytestmark = pytest.mark.skipif(not BASE.exists(),
                                reason='Recibos da entrega de 16/10 ausentes no disco.')


def _ollama_disponivel(url='http://127.0.0.1:11434') -> bool:
    try:
        with urllib.request.urlopen(url + '/api/tags', timeout=5):
            return True
    except Exception:
        return False


def wait(predicate, seconds=420):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        QTest.qWait(30)
    assert predicate(), 'O indice local nao terminou na janela aceita'


def test_parafrases_encontram_o_registro_e_o_literal_continua(stage, tmp_path, ensaio):
    if not _ollama_disponivel():
        pytest.skip('O modelo local (Ollama) nao esta em 127.0.0.1:11434.')
    suite = stage['suite']
    media = stage['mediaController']
    ctl = media.contentSearch
    # Mesma entrada retida da entrega de 16/10: sem refazer ASR nem analise.
    previous = BASE / 'profile-index-r2/pytest/test_real_content_index_search0/editor_suite'
    project_path = next((previous / 'projects').glob('*/project.json'))
    project = json.loads(project_path.read_bytes())
    pid = project['projectId']
    asset = project['assets'][0]
    shutil.copytree(project_path.parent, suite.projects_root / pid)
    original = BASE / 'index-path-r2/source.mp4'
    source, asset = suite.asset_path(pid, asset['assetId'])
    config = runtime()
    settings = {key: True for key in ('speech', 'sounds', 'scenes', 'ocr', 'speakers')}
    settings.update(audioStream=0, sampleSeconds=4, visionModel=config['visionModel'],
                    runtime=config['workerSha256'] + config['modelSignature'])
    request_path = next((previous / 'runtime').glob('*/request.json'))
    request = json.loads(request_path.read_bytes())
    analysis = json.loads((request_path.parent / 'analysis.json').read_bytes())
    checkpoint = {'key': {'source': fingerprint(source, asset), 'settings': settings, 'schema': 1},
                  'assetId': asset['assetId'], 'complete': False, 'rows': [], 'completedChunks': 0,
                  'centroids': [], 'current': {'number': 0, 'segments': request['segments'],
                                               'analysis': analysis, 'frames': {}}}
    suite._index_path(pid, asset['assetId'], 'pending.json').write_text(json.dumps(checkpoint), encoding='utf-8')
    assert stage['projectController'].openProject(pid)
    assert ctl.startIndex([asset['assetId']], {'speech': True, 'sounds': True, 'speakers': True,
                                               'scenes': True, 'ocr': True, 'sampleSeconds': 4}, False)
    wait(lambda: not ctl.busy)
    assert ctl.status == 'completed', ctl.message
    index = json.loads(suite._index_path(pid, asset['assetId']).read_bytes())
    falas = [r for r in index['rows'] if r['kind'] == 'speech']
    assert falas, 'o indice real nao tem fala'

    # 1. Literal: "nova história" esta na fala e abre na palavra.
    achados = suite.content_search(pid, 'nova história', 'speech')
    assert achados, 'a busca literal parou de achar a fala'
    literal = achados[0]
    assert literal['match'] == 'literal'
    assert literal['text'].startswith('Amanhã')
    # O ajuste de palavra leva ao primeiro termo da consulta ("nova", 5,04 s).
    assert literal['start'] == pytest.approx(5.04, abs=0.01), literal['start']

    # 2. Paráfrase: "gravação de amanhã" nao casa literalmente e precisa
    #    aparecer pela expansão de termos do modelo local.
    assert suite.content_search(pid, 'gravação de amanhã', 'speech') == [], \
        'a consulta nao deveria casar literalmente com todos os termos'
    inicio = time.monotonic()
    parafrase = suite.content_search(pid, 'gravação de amanhã', 'speech', semantic=True)
    segundos = time.monotonic() - inicio
    assert parafrase, 'a parafrase nao encontrou a fala'
    assert parafrase[0]['match'] == 'semantica'
    assert parafrase[0]['text'].startswith('Amanhã')
    assert parafrase[0]['start'] == pytest.approx(3.88, abs=0.01), 'o trecho deve abrir no inicio da fala'

    # 3. A parafrase nao desloca a literal: a literal continua primeiro.
    juntos = suite.content_search(pid, 'nova história', 'speech', semantic=True)
    assert juntos[0]['match'] == 'literal'

    # 4. Descricao de cena: a literal acha "fundo vermelho"; a parafrase
    #    "placa vermelha com letras brancas" so aparece pela semantica.
    assert suite.content_search(pid, 'fundo vermelho', 'scene'), 'a literal de cena falhou'
    assert suite.content_search(pid, 'fundo vermelho', 'scene')[0]['match'] == 'literal'
    assert suite.content_search(pid, 'placa vermelha com letras brancas', 'scene') == [], \
        'a parafrase de cena casaria literalmente'
    cena = suite.content_search(pid, 'placa vermelha com letras brancas', 'scene', semantic=True)
    assert cena and cena[0]['match'] == 'semantica', 'a parafrase de cena nao encontrou a descricao'
    assert 'vermelho' in cena[0]['text']

    # 5. Som: a fala detectada e achada por "alguem conversando".
    assert suite.content_search(pid, 'alguém conversando', 'sound') == [], \
        'a parafrase de som casaria literalmente'
    som = suite.content_search(pid, 'alguém conversando', 'sound', semantic=True)
    assert som and som[0]['match'] == 'semantica', 'a parafrase de som nao encontrou o rotulo'
    assert 'Speech' in som[0]['text'] or 'fala' in som[0]['text']

    # 6. O registro continua legivel e abre no tempo certo pelo controlador.
    assert suite.content_row(pid, asset['assetId'], parafrase[0]['id']) is not None
    assert ctl.searchSemantic('nova história', 'speech', False)
    assert ctl.results and ctl.openResult(0), ctl.message
    wait(lambda: evaluate(stage, 'abaMonitor') == 1, 10)
    monitor = stage['win'].findChild(QObject, 'sourceMonitor')
    assert monitor.property('assetId') == asset['assetId']
    assert abs(monitor.property('sourceIn') - literal['start']) < .001

    resultado = {
        'status': 'semantic_search_passed',
        'indexedRows': len(index['rows']),
        'kinds': sorted({r['kind'] for r in index['rows']}),
        'literal': {'query': 'nova história', 'match': literal['match'],
                    'start': literal['start'], 'text': literal['text'][:120]},
        'paraphrase': {'query': 'gravação de amanhã', 'match': parafrase[0]['match'],
                       'start': parafrase[0]['start'], 'expanded': parafrase[0].get('expanded'),
                       'text': parafrase[0]['text'][:120]},
        'paraphrase_seconds': round(segundos, 2),
        'literal_before_semantic': juntos[0]['match'] == 'literal',
        'scene_paraphrase': {'query': 'placa vermelha com letras brancas', 'match': cena[0]['match'],
                             'start': cena[0]['start'], 'expanded': cena[0].get('expanded')},
        'sound_paraphrase': {'query': 'alguém conversando', 'match': som[0]['match'],
                             'start': som[0]['start'], 'expanded': som[0].get('expanded')},
        'open_result_seconds': literal['start'],
        'physical_ui': False, 'audio_played': False, 'microphone_opened': False,
        'source_sha256': hashlib.sha256(original.read_bytes()).hexdigest(),
    }
    (ensaio / 'result.json').write_text(json.dumps(resultado, indent=2, ensure_ascii=False), encoding='utf-8')
