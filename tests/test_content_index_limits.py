"""Busca por conteudo acima do limite de linhas listadas (o defeito das 500 cenas).

Sem tela, microfone, midia real ou rede: o indice e semeado no disco e lido
pelo nucleo. A regressao e a listagem truncada recusando um resultado
valido ("A midia mudou ou foi removida") e a busca de cenas parecidas
usando so as primeiras 500 cenas do projeto.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from PySide6.QtCore import QObject, Signal  # noqa: E402

from editor_core.common import ProjectCreate  # noqa: E402
from editor_suite import EditorSuite  # noqa: E402
from editor_core.content_index import fingerprint  # noqa: E402

CENAS = 600


def _indice_com_cenas(suite, pid, asset, cenas=CENAS):
    """Semear `cenas` registros de cena no indice do asset."""
    rows = []
    for numero in range(cenas):
        rows.append({
            "id": f"{numero:024x}", "kind": "scene", "start": float(numero), "end": float(numero + 1),
            "text": f"cena {numero} descricao propria zebra{numero}",
            "feature": [numero / 1000, 0.5, 0.25], "hash": f"{numero % 2:064b}",
        })
    indice = {
        "key": {"source": fingerprint(*suite.asset_path(pid, asset["assetId"])),
                "settings": {"audioStream": 0}, "schema": 1},
        "assetId": asset["assetId"], "complete": True, "rows": rows,
        "completedChunks": 1, "centroids": [],
    }
    suite._index_path(pid, asset["assetId"]).write_text(json.dumps(indice), encoding="utf-8")
    return rows


class _Midia(QObject):
    """Media minima para o controlador de busca (sem janela)."""

    projectChanged = Signal()

    def __init__(self, suite, pid):
        super().__init__()
        self._suite = suite
        self._project_id = pid


@pytest.fixture()
def projeto(tmp_path):
    suite = EditorSuite(root=tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="Cenas", width=1920, height=1080, fps=30))
    pid = projeto["projectId"]
    pasta = suite._project_dir(pid)
    (pasta / "media" / "fonte.mp4").write_bytes(b"0" * 64)
    asset = {"assetId": "a" * 32, "name": "fonte.mp4", "kind": "video",
             "relativePath": "media/fonte.mp4", "duration": 600.0, "hasAudio": True}
    projeto["assets"] = [asset]
    (pasta / "project.json").write_text(json.dumps(projeto), encoding="utf-8")
    return suite, pid, asset


def test_resultado_alem_do_limite_e_encontrado_e_legivel(projeto):
    suite, pid, asset = projeto
    _indice_com_cenas(suite, pid, asset)
    busca = suite.content_search(pid, "zebra590", "scene")
    assert len(busca) == 1, "a cena alem do limite de listagem sumiu da busca"
    assert busca[0]["start"] == 590.0
    achado = suite.content_row(pid, asset["assetId"], busca[0]["id"])
    assert achado is not None, "o registro valido deixou de existir no indice"
    assert achado["assetId"] == asset["assetId"] and achado["id"] == busca[0]["id"]
    assert suite.content_row(pid, asset["assetId"], "inexistente") is None


def test_cenas_parecidas_usa_o_indice_inteiro(projeto):
    suite, pid, asset = projeto
    _indice_com_cenas(suite, pid, asset)
    parecidas = suite.similar_content(pid, asset["assetId"], 590.0)
    assert parecidas, "cenas parecidas ficaram vazias com mais de 500 cenas"
    assert parecidas[0]["score"] <= 1.0
    assert any(row["start"] > 500 for row in parecidas), \
        "a comparacao ignorou as cenas depois do limite de listagem"
    assert suite.content_row(pid, asset["assetId"], parecidas[0]["id"]) is not None
    assert all(row["assetId"] == asset["assetId"] for row in parecidas)


def test_listagem_limita_mas_o_indice_permite_ler_tudo(projeto):
    suite, pid, asset = projeto
    _indice_com_cenas(suite, pid, asset)
    assert len(suite.content_search(pid, "", "scene", 100)) == 100
    assert len(suite.content_search(pid, "", "scene", 500)) == 500
    assert len(suite.content_search(pid, "", "scene", 5000)) == CENAS


def test_indice_desatualizado_nao_e_legivel(projeto):
    """Midia mudada invalida o indice: o resultado e recusado, nao aberto."""
    suite, pid, asset = projeto
    _indice_com_cenas(suite, pid, asset)
    busca = suite.content_search(pid, "zebra590", "scene")
    assert busca
    media = suite._project_dir(pid) / "media" / "fonte.mp4"
    media.write_bytes(b"1" * 128)  # a midia mudou depois da indexacao
    assert suite.content_row(pid, asset["assetId"], busca[0]["id"]) is None
    assert suite.content_search(pid, "zebra590", "scene") == []
    assert suite.similar_content(pid, asset["assetId"], 590.0) == []


def test_abrir_resultado_alem_do_limite_nao_e_recusado(projeto):
    from desktop.controllers.content_search_controller import ContentSearchController

    suite, pid, asset = projeto
    _indice_com_cenas(suite, pid, asset)
    ctl = ContentSearchController(_Midia(suite, pid))
    assert ctl.search("zebra590", "scene")
    assert len(ctl.results) == 1
    assert ctl.openResult(0), ctl.message
    assert ctl.message == ""
    assert ctl.limit == 100
    ctl.more()
    assert ctl.limit == 600
    assert len(ctl.results) == 1
