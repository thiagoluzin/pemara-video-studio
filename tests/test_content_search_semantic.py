"""Busca semantica: a consulta e entendida e as parafrases entram sozinhas.

A parte literal nao muda: todos os termos da consulta precisam aparecer no
texto. A parte semantica e um acrescimo marcado em `match`, que nunca
displace a literal e nunca mexe no tempo de abertura do trecho.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for caminho in (ROOT, ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from editor_suite import EditorSuite  # noqa: E402
from editor_core.common import ProjectCreate  # noqa: E402
from editor_core.content_index import fingerprint  # noqa: E402

PALAVRAS = {
    "speech": [{"text": "Amanhã vamos gravar uma nova história, com emoção e clareza.",
                "words": [{"text": "Amanhã", "start": 20.0, "end": 20.4},
                          {"text": "história,", "start": 24.3, "end": 25.1}]}],
    "scene": [{"text": "Um apresentador fala diretamente para a câmera em um estúdio, com microfone de mesa"}],
    "ocr": [{"text": "PEMARA TESTE"}],
    "sound": [{"text": "Speech fala voz conversa"}],
}


@pytest.fixture()
def biblioteca(tmp_path):
    """Projeto com um indice pequeno e realista (fala, cena, texto e som)."""
    suite = EditorSuite(root=tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="Semantica", width=1920, height=1080, fps=30))
    pid = projeto["projectId"]
    pasta = suite._project_dir(pid)
    (pasta / "media").mkdir(parents=True, exist_ok=True)
    (pasta / "media" / "fonte.mp4").write_bytes(b"0" * 64)
    asset = {"assetId": "b" * 32, "name": "fonte.mp4", "kind": "video",
             "relativePath": "media/fonte.mp4", "duration": 120.0, "hasAudio": True}
    projeto["assets"] = [asset]
    (pasta / "project.json").write_text(json.dumps(projeto), encoding="utf-8")
    rows = []
    for ordem, (kind, itens) in enumerate(PALAVRAS.items()):
        for item in itens:
            linha = {"id": f"{ordem:024x}", "kind": kind, "start": 20.0, "end": 30.0,
                     "text": item["text"]}
            if "words" in item:
                linha["words"] = item["words"]
            if kind == "scene":
                linha["feature"] = [0.2, 0.4, 0.6]
                linha["hash"] = "0" * 64
            rows.append(linha)
    indice = {"key": {"source": fingerprint(*suite.asset_path(pid, asset["assetId"])),
                       "settings": {"audioStream": 0, "visionModel": "modelo-local"}, "schema": 1},
              "assetId": asset["assetId"], "complete": True, "rows": rows,
              "completedChunks": 1, "centroids": []}
    suite._index_path(pid, asset["assetId"]).write_text(json.dumps(indice), encoding="utf-8")
    return suite, pid, asset


def _por_texto(resultados, trecho):
    return [r for r in resultados if trecho in r["text"]]


def test_busca_literal_permanece_literal(biblioteca):
    suite, pid, _asset = biblioteca
    achados = suite.content_search(pid, "história", "speech")
    assert len(achados) == 1
    assert achados[0]["match"] == "literal"
    # A palavra casa ajusta o inicio para a palavra, como antes.
    assert achados[0]["start"] == 24.3


def test_carga_inicial_tem_limite_compativel_sem_mudar_busca_literal(biblioteca, monkeypatch):
    import io
    import editor_core.content_index as content_index
    suite, _pid, _asset = biblioteca
    limits = []
    def response(request, timeout):
        limits.append(timeout)
        return io.BytesIO(json.dumps({'response': '{"termos":["refeição","fogão"]}'}).encode())
    monkeypatch.setattr(content_index.urllib.request, 'urlopen', response)
    assert suite._semantic_terms('local-model', 'pessoa cozinhando') == ['refeicao', 'fogao']
    assert limits == [180]


def test_parafrase_entra_como_acrescimo_marcado(biblioteca, monkeypatch):
    suite, pid, _asset = biblioteca
    monkeypatch.setattr(suite, "_semantic_terms",
                        lambda modelo, consulta, limite=12: ["gravacao", "amanha", "registro"])
    assert suite.content_search(pid, "gravação de amanhã", "speech") == [], \
        "a busca literal exige todos os termos; nao deve achar por accident"
    achados = suite.content_search(pid, "gravação de amanhã", "speech", semantic=True)
    assert len(achados) == 1
    assert achados[0]["match"] == "semantica"
    assert achados[0]["text"].startswith("Amanhã")
    # O trecho abre no tempo do registro, sem o ajuste de palavra.
    assert achados[0]["start"] == 20.0
    assert "gravacao" in achados[0]["expanded"] or "amanha" in achados[0]["expanded"]


def test_literal_vem_antes_da_semantica(biblioteca, monkeypatch):
    suite, pid, _asset = biblioteca
    monkeypatch.setattr(suite, "_semantic_terms",
                        lambda modelo, consulta, limite=12: ["apresentador", "camera", "microfone"])
    achados = suite.content_search(pid, "história", "all", semantic=True)
    assert achados
    assert achados[0]["match"] == "literal"
    assert achados[0]["text"].startswith("Amanhã")
    semantica = [r for r in achados if r["match"] == "semantica"]
    assert semantica and semantica[0]["text"].startswith("Um apresentador")
    literais = [r for r in achados if r["match"] == "literal"]
    assert achados.index(literais[0]) < achados.index(semantica[0])


def test_radical_casa_gravacao_com_gravar(biblioteca, monkeypatch):
    suite, pid, _asset = biblioteca
    monkeypatch.setattr(suite, "_semantic_terms", lambda modelo, consulta, limite=12: ["gravacao"])
    achados = suite.content_search(pid, "registro de amanhã", "speech", semantic=True)
    assert achados, "o radical de 'gravacao' deveria casar com 'gravar'"
    assert achados[0]["match"] == "semantica"


def test_semantica_sem_modelo_ou_sem_termos_nao_quebra(biblioteca, monkeypatch):
    suite, pid, _asset = biblioteca
    monkeypatch.setattr(suite, "_semantic_terms", lambda modelo, consulta, limite=12: [])
    assert suite.content_search(pid, "gravação de amanhã", "speech", semantic=True) == []
    monkeypatch.setattr(suite, "_semantic_model", lambda project: "")
    monkeypatch.setattr(suite, "_semantic_terms", lambda modelo, consulta, limite=12: ["gravacao"])
    assert suite.content_search(pid, "gravação de amanhã", "speech", semantic=True) == []
    assert suite.content_search(pid, "história", "speech"), "a busca literal segue valendo"


def test_termos_da_consulta_nao_viram_resultado_duplicado(biblioteca, monkeypatch):
    suite, pid, _asset = biblioteca
    monkeypatch.setattr(suite, "_semantic_terms", lambda modelo, consulta, limite=12: ["historia"])
    achados = suite.content_search(pid, "história", "speech", semantic=True)
    assert len(achados) == 1 and achados[0]["match"] == "literal"


def test_resultado_semantico_continua_abrindo_no_tempo_correto(biblioteca, monkeypatch):
    suite, pid, asset = biblioteca
    monkeypatch.setattr(suite, "_semantic_terms", lambda modelo, consulta, limite=12: ["apresentador"])
    achados = suite.content_search(pid, "quem fala para a câmera", "scene", semantic=True)
    assert achados and achados[0]["match"] == "semantica"
    registro = suite.content_row(pid, asset["assetId"], achados[0]["id"])
    assert registro is not None
    assert registro["start"] == achados[0]["start"] == 20.0


def test_transporte_recuperado_tenta_mesma_consulta_e_cacheia_sucesso(monkeypatch):
    import io
    from editor_core.content_index import ContentIndexMixin
    suite = ContentIndexMixin()
    suite.ollama_url = 'http://127.0.0.1:11434'
    calls = []

    def transport(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OSError('offline')
        return io.BytesIO(json.dumps({'response': json.dumps({'termos': ['automovel']})}).encode())

    monkeypatch.setattr('urllib.request.urlopen', transport)
    assert suite._semantic_terms('modelo', 'carro') == []
    assert suite._semantic_terms('modelo', 'carro') == ['automovel']
    assert suite._semantic_terms('modelo', 'carro') == ['automovel']
    assert len(calls) == 2


def _wait_search(predicate):
    import time
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert predicate()


@pytest.mark.parametrize('action', ['publish', 'query', 'project', 'revision', 'cancel', 'shutdown', 'similar'])
def test_semantica_nao_bloqueia_e_descarta_retorno_obsoleto(action):
    import threading
    from PySide6.QtCore import QObject, Signal, QTimer
    from desktop.controllers.content_search_controller import ContentSearchController

    started = threading.Event()
    release = threading.Event()
    calls = []

    class Suite:
        revision = 1

        def get_project(self, pid):
            return {'revision': self.revision}

        def list_jobs(self, pid):
            return []

        def similar_content(self, *args):
            return [{'text': 'similar'}]

        def content_search(self, pid, query, kind, limit, semantic=False):
            if not semantic:
                return [{'text': 'literal-' + query}]
            calls.append(query)
            started.set()
            assert release.wait(3)
            return [{'text': 'semantic-' + query}]

    class Media(QObject):
        projectChanged = Signal()

        def __init__(self):
            super().__init__()
            self._suite = Suite()
            self._project_id = 'first'

    media = Media()
    ctl = ContentSearchController(media)
    ticks = []
    timer = QTimer()
    timer.setInterval(5)
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start()
    try:
        assert ctl.searchSemantic('old', 'all', True)
        assert ctl.results == [{'text': 'literal-old'}]
        _wait_search(lambda: started.is_set() and len(ticks) >= 2)
        assert ctl.searching and not release.is_set()
        if action == 'query':
            ctl.searchSemantic('discard', 'all', True)
            ctl.searchSemantic('new', 'all', True)
        elif action == 'project':
            media._project_id = 'second'
            media.projectChanged.emit()
        elif action == 'revision':
            media._suite.revision = 2
        elif action == 'cancel':
            ctl.cancelSearch()
        elif action == 'shutdown':
            ctl.shutdown()
        elif action == 'similar':
            ctl.similar('asset', 0)
        release.set()
        _wait_search(lambda: not ctl._worker_active and ctl._pending_search is None)
        expected = {'publish': 'semantic-old', 'query': 'semantic-new',
                    'revision': 'literal-old', 'cancel': 'literal-old',
                    'shutdown': 'literal-old', 'similar': 'similar'}
        if action == 'project':
            assert ctl.results == []
        else:
            assert ctl.results[0]['text'] == expected[action]
        assert not ctl.searching
        if action == 'query':
            assert calls == ['old', 'new']
    finally:
        release.set()
        timer.stop()
        ctl.shutdown()
        _wait_search(lambda: not ctl._worker_active)
