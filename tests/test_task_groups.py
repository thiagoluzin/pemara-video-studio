"""FASE 16: agrupamento de gesto continuo no historico de desfazer.

O defeito que este modulo tranca: `Slider.onMoved` dispara a cada passo do
arrasto, e cada passo virava um grupo. Medido antes da correcao, UM arrasto
do slider de volume (0.05 por passo, de 1.00 ate 0.00) criava **21 grupos**
e 21 gravacoes em disco — o usuario precisava de 21 CTRL+Z para voltar ao
comeco, e o resto do desfazer ficava soterrado.

Teste puro: `SuiteFalsa` no lugar do core (que grava em disco com `fsync`,
~127 ms por passo medidos) e relogio INJETADO no lugar de `time.monotonic`.
Nada de `sleep`, nada de FFmpeg, nada de Qt.
"""

from __future__ import annotations

import copy
import errno
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from copilot.task_groups import GESTO_SEGUNDOS, MAX_GROUPS, TaskHistory  # noqa: E402

PROJETO = "p1"


@pytest.mark.parametrize("operation", ["undo", "redo"])
@pytest.mark.parametrize("failure", ["partial_write", "fsync", "replace"])
def test_falha_real_de_gravacao_preserva_projeto_e_pilhas(tmp_path, monkeypatch, operation, failure):
    from app.bootstrap import create_suite, shutdown_suite
    from editor_core import common
    from editor_core.edit_commands import AddTextClipCommand, EditCommandManager
    from editor_suite import ProjectCreate

    suite = create_suite(tmp_path / "editor_suite")
    try:
        pid = suite.create_project(ProjectCreate(name="Persistência"))["projectId"]
        hist = TaskHistory()
        manager = EditCommandManager(suite, hist)
        manager.execute(pid, AddTextClipCommand(text="Último estado salvo"))
        if operation == "redo":
            manager.undo(pid)
        path = suite.projects_root / pid / "project.json"
        before = path.read_bytes()
        model = suite.get_edit_state(pid)
        stacks = copy.deepcopy((hist._undo, hist._redo))

        def partial(payload, handle, **kwargs):
            handle.write('{"interrompido":')
            raise OSError(errno.ENOSPC, "disk full")

        def full(*args):
            raise OSError(errno.ENOSPC, "disk full")

        def denied(*args):
            raise PermissionError(errno.EACCES, "denied")

        with monkeypatch.context() as patch:
            if failure == "partial_write":
                patch.setattr(common.json, "dump", partial)
            elif failure == "fsync":
                patch.setattr(common.os, "fsync", full)
            else:
                patch.setattr(common.os, "replace", denied)
                patch.setattr(common.time, "sleep", lambda _: None)
            with pytest.raises(OSError):
                getattr(manager, operation)(pid)
            assert path.read_bytes() == before
            assert suite.get_edit_state(pid) == model
            assert (hist._undo, hist._redo) == stacks
            assert not list(path.parent.glob(".project.json.*.tmp"))
        getattr(manager, operation)(pid)
        assert len(suite.get_project(pid)["clips"]) == (0 if operation == "undo" else 1)
    finally:
        shutdown_suite(suite)


class SuiteFalsa:
    """O minimo que `TaskHistory` usa: `get_project` + `restore_project`.

    Fiel nos dois pontos que importam para este teste:

    * `get_project` devolve COPIA — o historico guarda snapshot, nao
      referencia viva;
    * `restore_project` grava como revisao NOVA e so os CLIPES voltam, como
      no core. Por isso o valor ajustado mora dentro de um clipe: se o teste
      guardasse o valor no topo do projeto, o desfazer nao teria o que
      reverter e o teste passaria por acidente.
    """

    def __init__(self) -> None:
        self.projetos = {PROJETO: {"projectId": PROJETO, "revision": 1, "clips": []}}
        self.restauros = 0

    def get_project(self, project_id: str) -> dict:
        return copy.deepcopy(self.projetos[project_id])

    def restore_project(self, project_id: str, spec) -> dict:
        self.restauros += 1
        projeto = dict(self.projetos[project_id])
        projeto["clips"] = copy.deepcopy(spec.project["clips"])
        projeto["revision"] = int(projeto.get("revision") or 0) + 1
        self.projetos[project_id] = projeto
        return copy.deepcopy(projeto)

    # -- atalhos do teste ------------------------------------------------
    def _bump(self) -> None:
        projeto = self.projetos[PROJETO]
        projeto["revision"] = int(projeto.get("revision") or 0) + 1

    def cria_clipe(self, clip_id: str, **campos) -> None:
        self.projetos[PROJETO]["clips"].append({"clipId": clip_id, "volume": 1.0, **campos})
        self._bump()

    def ajusta(self, clip_id: str, **campos) -> None:
        """Simula uma mutacao real: mexe no clipe e bumpa a revisao.

        O `_save_project` do core bumpa SEMPRE, mesmo quando o valor
        gravado e igual ao anterior — e por isso que `commit` nao pode
        confiar so na revisao para saber se houve gesto.
        """
        for clipe in self.projetos[PROJETO]["clips"]:
            if clipe["clipId"] == clip_id:
                clipe.update(campos)
        self._bump()

    def valor(self, clip_id: str, campo: str = "volume"):
        for clipe in self.projetos[PROJETO]["clips"]:
            if clipe["clipId"] == clip_id:
                return clipe.get(campo)
        return None


class Relogio:
    """Relogio controlado: `avanca()` em vez de `sleep`."""

    def __init__(self, agora: float = 1000.0) -> None:
        self.agora = agora

    def __call__(self) -> float:
        return self.agora

    def avanca(self, segundos: float) -> None:
        self.agora += segundos


def _arrasto(hist, suite, relogio, chave, valores, clip_id="c1", rotulo="Volume do clipe"):
    """Reproduz um arrasto de slider: um commit por passo."""
    for valor in valores:
        before = hist.capture(suite, PROJETO)
        suite.ajusta(clip_id, volume=valor)
        hist.commit(suite, PROJETO, rotulo, before, chave)


def _passos(inicio=1.0, fim=0.0, passo=0.05):
    """Os valores que um arrasto de 0.05 em 0.05 percorre."""
    n = int(round((inicio - fim) / passo))
    return [round(inicio - passo * i, 4) for i in range(1, n + 1)]


def test_acao_discreta_e_um_grupo_cada():
    """Sem chave, cada commit e um grupo: nao ha o que fundir."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    for nome in ("A", "B", "C"):
        before = hist.capture(suite, PROJETO)
        suite.cria_clipe(nome)
        hist.commit(suite, PROJETO, "Adicionar a timeline", before)

    grupos = hist._undo[PROJETO]
    assert len(grupos) == 3
    assert [g["label"] for g in grupos] == ["Adicionar a timeline"] * 3
    assert all(g["coalesce"] is None for g in grupos)


def test_arrasto_de_21_passos_vira_um_grupo():
    """O numero medido no defeito: 21 passos -> 1 grupo."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    valores = _passos()
    assert len(valores) == 20

    _arrasto(hist, suite, relogio, "volume:c1", valores)

    grupos = hist._undo[PROJETO]
    assert len(grupos) == 1, f"um arrasto criou {len(grupos)} grupos"
    # Fica o `before` do PRIMEIRO passo (volume 1.0) e o `after` do ULTIMO
    # (0.0): o grupo cobre o gesto inteiro.
    assert grupos[0]["before"]["clips"][0]["volume"] == 1.0
    assert grupos[0]["after"]["clips"][0]["volume"] == 0.0


def test_um_desfazer_volta_ao_valor_de_antes_do_arrasto():
    """O que o usuario sente: um CTRL+Z, e o slider volta."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", _passos())
    assert suite.valor("c1") == 0.0

    hist.undo(suite, PROJETO)
    assert suite.valor("c1") == 1.0
    assert not hist.can_undo(PROJETO)
    assert suite.restauros == 1, "um CTRL+Z nao pode gravar varias vezes"


def test_pausa_longa_separa_dois_arrastos():
    """Pausa maior que a janela de gesto = gesto NOVO, nao continuacao."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9, 0.8])
    relogio.avanca(GESTO_SEGUNDOS + 0.1)
    _arrasto(hist, suite, relogio, "volume:c1", [0.7, 0.6])

    grupos = hist._undo[PROJETO]
    assert len(grupos) == 2
    assert grupos[0]["after"]["clips"][0]["volume"] == 0.8
    assert grupos[1]["after"]["clips"][0]["volume"] == 0.6


def test_alvos_diferentes_nao_se_fundem():
    """A chave carrega o alvo: dois clipes, dois grupos."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    suite.cria_clipe("c2")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9, 0.8], clip_id="c1")
    _arrasto(hist, suite, relogio, "volume:c2", [0.5, 0.4], clip_id="c2")

    grupos = hist._undo[PROJETO]
    assert len(grupos) == 2
    assert grupos[0]["coalesce"] == "volume:c1"
    assert grupos[1]["coalesce"] == "volume:c2"
    # E cada um reverte o SEU clipe.
    hist.undo(suite, PROJETO)
    assert suite.valor("c2") == 1.0
    assert suite.valor("c1") == 0.8


def test_campos_diferentes_do_mesmo_clipe_nao_se_fundem():
    """Sobreposicao: mexer em X e depois em opacidade sao dois gestos."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c9")
    _arrasto(hist, suite, relogio, "overlay:c9:overlayX", [0.2, 0.3])
    _arrasto(hist, suite, relogio, "overlay:c9:overlayOpacity", [0.8, 0.7])

    assert len(hist._undo[PROJETO]) == 2


def test_grupo_de_outra_chave_no_meio_corta_a_fusao():
    """Se outra acao entrou no meio, o arrasto seguinte e gesto novo."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9])

    before = hist.capture(suite, PROJETO)
    suite.cria_clipe("T1")
    hist.commit(suite, PROJETO, "Adicionar texto", before)

    _arrasto(hist, suite, relogio, "volume:c1", [0.8])
    assert len(hist._undo[PROJETO]) == 3


def test_desfazer_corta_o_agrupamento():
    """Depois de um CTRL+Z, mexer de novo e acao NOVA.

    O caso que exige a limpeza: desfazer um grupo de OUTRA chave deixa um
    grupo de slider no topo, ainda dentro da janela de gesto. Sem limpar a
    chave dele, o arrasto seguinte seria absorvido — e o `before` daquele
    grupo e de ANTES do primeiro arrasto, entao um unico CTRL+Z pularia
    dois gestos.
    """
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9])  # G1, chave volume:c1

    # Grupo discreto por cima, sem avancar o relogio: e o que deixa G1
    # exposto e ainda "recente" depois do desfazer.
    before = hist.capture(suite, PROJETO)
    suite.cria_clipe("T1")
    hist.commit(suite, PROJETO, "Adicionar texto", before)
    hist.undo(suite, PROJETO)

    _arrasto(hist, suite, relogio, "volume:c1", [0.5])
    grupos = hist._undo[PROJETO]
    # G1 + o arrasto novo. Sem a limpeza seriam 1: o arrasto entraria em G1,
    # cujo `before` e o volume de ANTES do primeiro arrasto.
    assert len(grupos) == 2, "o arrasto pos-desfazer fundiu no grupo antigo"
    assert grupos[-1]["coalesce"] == "volume:c1"
    assert grupos[-1]["before"]["clips"][0]["volume"] == 0.9
    assert grupos[-1]["after"]["clips"][0]["volume"] == 0.5


def test_refazer_corta_o_agrupamento():
    """Idem apos um refazer, que devolve o grupo antigo para o topo."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9])
    hist.undo(suite, PROJETO)
    hist.redo(suite, PROJETO)  # G1 volta para o topo, ainda recente

    _arrasto(hist, suite, relogio, "volume:c1", [0.5])
    grupos = hist._undo[PROJETO]
    assert len(grupos) == 2, "o arrasto pos-refazer fundiu no grupo refeito"
    assert grupos[-1]["after"]["clips"][0]["volume"] == 0.5


def test_nada_mudou_nao_cria_grupo():
    """Revisao igual = nenhum grupo (guarda que ja existia, preservada)."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    before = hist.capture(suite, PROJETO)
    assert hist.commit(suite, PROJETO, "Volume do clipe", before, "volume:c1") == {}
    assert hist.can_undo(PROJETO) is False


def test_passo_que_nao_gravou_nao_abre_grupo():
    """Um passo sem gravacao no meio do arrasto nao vira grupo proprio."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9])

    before = hist.capture(suite, PROJETO)  # sem mutacao
    assert hist.commit(suite, PROJETO, "Volume do clipe", before, "volume:c1") == {}
    assert len(hist._undo[PROJETO]) == 1


def test_cap_de_grupos():
    """O teto de 50 continua valendo."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    for i in range(MAX_GROUPS + 10):
        before = hist.capture(suite, PROJETO)
        suite.cria_clipe(f"C{i}")
        hist.commit(suite, PROJETO, "Adicionar a timeline", before)
    assert len(hist._undo[PROJETO]) == MAX_GROUPS


def test_redo_e_limpo_por_mutacao_nova():
    """Contrato antigo: qualquer commit novo zera o redo."""
    relogio = Relogio()
    suite, hist = SuiteFalsa(), TaskHistory(relogio)
    hist._undo.setdefault(PROJETO, [])
    suite.cria_clipe("c1")
    _arrasto(hist, suite, relogio, "volume:c1", [0.9])
    hist.undo(suite, PROJETO)
    assert hist.can_redo(PROJETO) is True

    _arrasto(hist, suite, relogio, "volume:c1", [0.4])
    assert hist.can_redo(PROJETO) is False


# ---------------------------------------------------------------------------
# Item 294: o painel de Historico (lista de acoes + pular para um estado)
# ---------------------------------------------------------------------------


def _tres_acoes(suite, hist):
    """Tres acoes discretas: os estados 0 (inicial), 1, 2 e 3."""
    for nome in ("A", "B", "C"):
        before = hist.capture(suite, PROJETO)
        suite.cria_clipe(nome)
        hist.commit(suite, PROJETO, "Adicionar a timeline", before)


def _quantos_clipes(suite):
    return len(suite.projetos[PROJETO]["clips"])


def test_states_lista_o_inicial_e_cada_acao():
    """O estado 0 e o inicial; as acoes seguem na ordem; a posicao e o fim."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    _tres_acoes(suite, hist)

    estado = hist.states(PROJETO)
    assert [e["index"] for e in estado["entries"]] == [0, 1, 2, 3]
    assert estado["entries"][0]["label"] == "Estado inicial"
    assert all(e["label"] == "Adicionar a timeline" for e in estado["entries"][1:])
    assert estado["index"] == 3
    assert estado["entries"][3]["current"] is True
    assert estado["canUndo"] is True and estado["canRedo"] is False


def test_states_mostra_o_futuro_apos_desfazer():
    """Depois de um CTRL+Z o estado desfeito continua listado (esmaecido)."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    _tres_acoes(suite, hist)
    hist.undo(suite, PROJETO)

    estado = hist.states(PROJETO)
    assert len(estado["entries"]) == 4, "o refazer nao pode sumir da lista"
    assert estado["index"] == 2
    assert estado["entries"][2]["current"] is True
    assert estado["entries"][3]["current"] is False
    assert estado["canRedo"] is True


def test_jump_to_volta_para_o_inicio():
    """Clicar no estado 0 desfaz tudo de uma vez."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    _tres_acoes(suite, hist)
    assert _quantos_clipes(suite) == 3

    estado = hist.jump_to(suite, PROJETO, 0)
    assert _quantos_clipes(suite) == 0
    assert estado["index"] == 0
    assert estado["canUndo"] is False
    assert estado["canRedo"] is True


def test_jump_to_avanca_de_volta_com_redo():
    """Depois de voltar, pular para o fim refaz as tres acoes."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    _tres_acoes(suite, hist)
    hist.jump_to(suite, PROJETO, 0)

    estado = hist.jump_to(suite, PROJETO, 3)
    assert _quantos_clipes(suite) == 3
    assert estado["index"] == 3
    assert estado["canRedo"] is False


def test_jump_to_prende_no_intervalo():
    """Indice fora da faixa nao estoura: clica no item limite."""
    suite, hist = SuiteFalsa(), TaskHistory(Relogio())
    _tres_acoes(suite, hist)

    assert hist.jump_to(suite, PROJETO, -5)["index"] == 0
    assert hist.jump_to(suite, PROJETO, 999)["index"] == 3
    assert _quantos_clipes(suite) == 3
