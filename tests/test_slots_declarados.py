"""Guarda de classe: o `@Slot` tem de bater com a funcao que ele expoe.

O defeito que isto pega
-----------------------
`@Slot(...)` e a assinatura que o Qt Expoe ao QML. Uma chamada DIRETA de
Python (`controller.addRegistryEffect(a, b)`) nao passa por ele -- o Python
recebe os dois argumentos e o teste fica verde. Pelo QML, o Qt so encaminha
o que foi DECLARADO: com `@Slot(str, result=bool)` numa funcao de dois
parametros, o slot recebia um, estourava `TypeError`, o PySide6 escrevia a
mensagem no stderr e devolvia o valor padrao.

Resultado para o usuario: ele clica no efeito e NADA acontece, sem nenhuma
mensagem na tela. Foi assim que `addRegistryEffect` (item 43) e
`toggleFavoriteEffect` (item 76) atravessaram 1375 testes verdes.

Por que um teste de arvore sintatica e nao um teste de comportamento
--------------------------------------------------------------------
Chamar o slot pelo caminho do QML exigiria uma janela por slot. A arvore
sintatica cobre os ~150 slots de uma vez, e os testes de QML
(`test_effects_browser_qml.py`, `test_effect_stack_qml.py`) provam o
comportamento nos que importam. Os dois juntos: a varredura acha o defeito,
o teste de QML prova que o caminho funciona.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

sys.path.insert(0, str(REPO_ROOT / "tools"))

from varre_slots import (  # noqa: E402
    _anotacoes,
    _parametros,
    _tipos_declarados,
    _tipos_incompativeis,
    divergencias,
)


# ---------------------------------------------------------------------------
# O detector funciona (sem isto a guarda poderia estar cega)
# ---------------------------------------------------------------------------


def _funcoes(fonte: str) -> list[ast.FunctionDef]:
    arvore = ast.parse(fonte)
    return [n for n in ast.walk(arvore) if isinstance(n, ast.FunctionDef)]


def test_o_detector_pega_um_slot_com_menos_parametros_que_a_funcao():
    (no,) = _funcoes(
        "class C:\n"
        "    @Slot(str, result=bool)\n"
        "    def f(self, a: str, b: str) -> bool: ...\n"
    )
    tipos = _tipos_declarados(no.decorator_list[0])
    total, obrigatorios = _parametros(no)
    assert len(tipos) == 1
    assert obrigatorios == 2, "o detector tem de ver os DOIS parametros exigidos"


def test_o_detector_pega_um_slot_com_mais_parametros_que_a_funcao():
    (no,) = _funcoes(
        "class C:\n"
        "    @Slot(str, str, result=bool)\n"
        "    def f(self, a: str) -> bool: ...\n"
    )
    tipos = _tipos_declarados(no.decorator_list[0])
    total, _ = _parametros(no)
    assert len(tipos) == 2
    assert total == 1


def test_o_detector_pega_tipo_trocado():
    (no,) = _funcoes(
        "class C:\n"
        "    @Slot(str, result=bool)\n"
        "    def f(self, x: float) -> bool: ...\n"
    )
    tipos = _tipos_declarados(no.decorator_list[0])
    assert _tipos_incompativeis(tipos, _anotacoes(no)) == [("str", "float")]


def test_int_e_float_nao_sao_considerados_trocados():
    """O Qt promove int<->float; acusar isso encheria o teste de ruido."""
    (no,) = _funcoes(
        "class C:\n"
        "    @Slot(float, result=bool)\n"
        "    def f(self, x: int) -> bool: ...\n"
    )
    tipos = _tipos_declarados(no.decorator_list[0])
    assert _tipos_incompativeis(tipos, _anotacoes(no)) == []


def test_slot_com_defaults_nao_e_divergencia():
    """Menos declarados do que parametros, mas os que sobram tem padrao."""
    (no,) = _funcoes(
        "class C:\n"
        "    @Slot(str, result=bool)\n"
        "    def f(self, a: str, b: str = 'x') -> bool: ...\n"
    )
    tipos = _tipos_declarados(no.decorator_list[0])
    total, obrigatorios = _parametros(no)
    assert total == 2
    assert obrigatorios == 1
    assert len(tipos) >= obrigatorios


def test_a_varredura_acha_um_controlador_sintetico_quebrado(tmp_path):
    """A agregacao tambem tem de morder -- nao so os ajudantes.

    Sem isto, um `if False` na comparacao de aridade deixaria a varredura
    real verde para sempre e a guarda viraria enfeite.
    """
    (tmp_path / "quebrado.py").write_text(
        "from PySide6.QtCore import Slot\n"
        "\n"
        "class C:\n"
        "    @Slot(str, result=bool)\n"
        "    def f(self, a: str, b: str) -> bool:\n"
        "        return True\n",
        encoding="utf-8",
    )
    achados = divergencias(tmp_path)
    assert len(achados) == 1, achados
    assert "f:" in achados[0] or " f" in achados[0], achados


def test_a_varredura_nao_acusa_um_controlador_sintetico_correto(tmp_path):
    (tmp_path / "certo.py").write_text(
        "from PySide6.QtCore import Slot\n"
        "\n"
        "class C:\n"
        "    @Slot(str, str, result=bool)\n"
        "    def f(self, a: str, b: str) -> bool:\n"
        "        return True\n",
        encoding="utf-8",
    )
    assert divergencias(tmp_path) == []


# ---------------------------------------------------------------------------
# A varredura real
# ---------------------------------------------------------------------------


def test_nenhum_slot_dos_controladores_diverge_da_funcao():
    """O defeito do item 43/76 nao volta sem quebrar aqui."""
    achados = divergencias()
    assert achados == [], "\n".join(achados)


def test_a_varredura_esta_olhando_os_arquivos_de_verdade():
    """Contra-prova: se o caminho mudar, o teste acima passaria vazio."""
    from varre_slots import CONTROLADORES

    arquivos = sorted(CONTROLADORES.rglob("*.py"))
    assert len(arquivos) >= 10, arquivos
    texto = "".join(caminho.read_text(encoding="utf-8") for caminho in arquivos)
    assert texto.count("@Slot") >= 100, texto.count("@Slot")


@pytest.mark.parametrize(
    "nome",
    ["addRegistryEffect", "toggleFavoriteEffect", "toggleFavoriteTransition"],
)
def test_os_slots_do_navegador_declaram_o_que_recebem(nome):
    """Fixados pelo nome: sao os que a interface chama de fato."""
    fonte = (REPO_ROOT / "desktop" / "controllers" / "timeline_controller.py").read_text(
        encoding="utf-8"
    )
    arvore = ast.parse(fonte)
    for no in ast.walk(arvore):
        if isinstance(no, ast.FunctionDef) and no.name == nome:
            tipos = _tipos_declarados(no.decorator_list[0])
            total, obrigatorios = _parametros(no)
            assert len(tipos) >= obrigatorios, f"{nome}: {tipos} vs {obrigatorios}"
            assert len(tipos) <= total, f"{nome}: {tipos} vs {total}"
            return
    pytest.fail(f"{nome} nao existe mais no controlador")
