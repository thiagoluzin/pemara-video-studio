"""O conferidor do bundle: a parte pura.

`tools/verifica_exe.py` e a ferramenta em que o projeto confia para provar que
o EXE incremental (`sem --clean`, ~5 min) realmente tem o codigo novo dentro.
Ela nao tinha teste — e devolveu duas respostas erradas de uma vez:

1. `--procura A --procura B` **sobrescrevia**: o segundo valor apagava o
   primeiro e a checagem rodava sobre um alvo so, dizendo "PASSOU" para uma
   lista que nunca foi olhada. Agora a opcao SOMA (e continua aceitando
   virgulas).
2. Varria so o PYZ, entao todo identificador de QML dava FALHA — os defeitos
   de interface moram justamente no QML, que vai **comprimido** no CArchive.
   Agora o texto dos QML entra na varredura.
3. `--procura`/`--ausente` varriam so os modulos de `MODULOS_OBRIGATORIOS`,
   nao o pacote. Isso fazia `--ausente` dar **verde falso** para simbolo que
   estava dentro do EXE, so porque ele morava em outro modulo: o alvo nunca
   era lido e "nao encontrado" virava "nao existe". Pego no ato —
   `--ausente GESTO_SEGUNDOS` passou com o simbolo em `copilot.task_groups`,
   que nao estava na lista. Agora varre o PYZ inteiro (1708 modulos, ~1,8 s) e
   imprime quantos leu. O `varre` tambem passou a olhar `co_varnames`: sem
   isso, procurar `coalesce` acertava por uma **docstring** do modulo ao lado,
   prova que continuaria verde mesmo sem o codigo entrar no pacote.

Roda sem EXE: o que se prova aqui e a logica de alvos, a varredura do PYZ e a
lista de QML obrigatorios. A conferencia do arquivo de verdade continua sendo
manual (`python tools/verifica_exe.py --qml`), porque depende de um artefato de
~200 MB que nem sempre esta presente — foi assim que o defeito 3 apareceu.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

verifica = pytest.importorskip("tools.verifica_exe")


def test_procura_repetida_soma_em_vez_de_sobrescrever():
    """O defeito: a segunda ocorrencia apagava a primeira."""
    assert verifica._lista(["idDoDrag", "xAntes"], "") == ["idDoDrag", "xAntes"]


def test_procura_aceita_virgulas_e_espacos():
    assert verifica._lista([], "a, b ,c") == ["a", "b", "c"]
    assert verifica._lista(["a,b"], "c") == ["a", "b", "c"]


def test_procura_ignora_vazios_e_repetidos():
    """Repetir o mesmo alvo nao pode virar duas linhas de relatorio."""
    assert verifica._lista(["a", "a"], "a, ,a") == ["a"]
    assert verifica._lista([], "") == []
    assert verifica._lista(None, "") == []


def test_qml_obrigatorios_existem_no_repositorio():
    """A lista de QML obrigatorios tem de casar com os arquivos de verdade.

    Um nome errado aqui faria `--qml` acusar ausencia de um arquivo que esta
    no bundle — um alarme falso que ensina a ignorar a ferramenta.
    """
    qml_dir = REPO_ROOT / "desktop" / "qml"
    for nome in verifica.QML_OBRIGATORIOS:
        assert (qml_dir / nome).is_file(), f"{nome} nao existe em desktop/qml"


def test_todo_componente_que_o_main_usa_e_obrigatorio():
    """A lista tem de cobrir o que a janela instancia, nao so existir.

    A lista era escrita a mao com 5 nomes e ficou para tras: `EffectsBrowser`
    (item 76) entrou no `Main.qml` sem ninguem conferir se chegava ao EXE. Se
    ele faltasse, o `Main.qml` nao carregaria e o app sairia com exit 2 SEM
    mensagem. Derivar da pasta resolve o presente; este teste resolve o
    futuro: um painel novo no `Main.qml` tem de estar coberto.
    """
    import re

    qml_dir = REPO_ROOT / "desktop" / "qml"
    fonte = (qml_dir / "Main.qml").read_text(encoding="utf-8")
    usados = set(re.findall(r"^\s*([A-Z][A-Za-z0-9]*)\s*\{", fonte, re.MULTILINE))
    componentes = {
        nome for nome in usados if (qml_dir / f"{nome}.qml").is_file()
    }
    assert componentes, "nenhum componente local encontrado no Main.qml"
    # A lista guarda nomes de ARQUIVO ("Foo.qml"); o Main.qml cita tipos
    # ("Foo"). Comparar sem tirar o sufixo acusaria TODOS como faltando.
    cobertos = {
        nome[: -len(".qml")]
        for nome in verifica.QML_OBRIGATORIOS
        if nome.endswith(".qml")
    }
    faltando = sorted(componentes - cobertos)
    assert faltando == [], faltando


def test_modulos_obrigatorios_tem_arquivo_correspondente():
    """Mesma ideia para os modulos: `desktop.x` tem de existir como pacote.

    Procura em DUAS raizes: `desktop` mora na raiz do repositorio e
    `editor_core` dentro de `backend` (que e o que o `sys.path` do app
    publica). Olhar so a raiz acusava `editor_core.presets` como inexistente.
    """
    raizes = [REPO_ROOT, REPO_ROOT / "backend"]
    for nome in verifica.MODULOS_OBRIGATORIOS:
        partes = nome.split(".")
        candidatos = [
            raiz.joinpath(*partes) for raiz in raizes
        ]
        assert any(
            candidato.with_suffix(".py").is_file()
            or (candidato / "__init__.py").is_file()
            for candidato in candidatos
        ), f"{nome} nao corresponde a nenhum arquivo do repositorio"


def test_le_qml_extrai_texto_de_um_archive_falso():
    """`le_qml` descomprime e devolve o TEXTO — e o que faz a varredura de QML
    funcionar. Um archive falso prova a selecao (so .qml e qmldir) e a
    decodificacao sem depender do EXE."""

    class ArchiveFalso:
        toc = [
            "desktop\\qml\\Main.qml",
            "desktop\\qml\\qmldir",
            "desktop\\controllers\\x.pyc",
            "base_library.zip",
        ]

        def extract(self, nome: str) -> bytes:
            return f"conteudo de {nome}".encode()

    achados = verifica.le_qml(ArchiveFalso())
    assert set(achados) == {"desktop\\qml\\Main.qml", "desktop\\qml\\qmldir"}
    assert achados["desktop\\qml\\Main.qml"] == "conteudo de desktop\\qml\\Main.qml"


def test_le_qml_nao_estoura_quando_um_arquivo_falha(capsys):
    """Um QML ilegivel nao pode derrubar a conferencia inteira: avisa e segue."""

    class ArchiveMeioQuebrado:
        toc = ["a.qml", "b.qml"]

        def extract(self, nome: str) -> bytes:
            if nome == "a.qml":
                raise RuntimeError("comprimido corrompido")
            return b"ok"

    achados = verifica.le_qml(ArchiveMeioQuebrado())
    assert achados == {"b.qml": "ok"}
    assert "nao consegui ler a.qml" in capsys.readouterr().out


def test_varre_enxerga_parametro_e_variavel_local():
    """Nome de parametro/local e CODIGO, nao comentario.

    Sem `co_varnames`, procurar `coalesce` acertava porque a palavra aparecia
    numa docstring do modulo ao lado: a prova continuaria verde mesmo se o
    codigo de verdade nunca tivesse entrado no pacote.
    """
    codigo = compile(
        "def f(coalesce=None):\n    alvo = coalesce\n    return alvo\n", "<t>", "exec"
    )
    nomes, _textos = verifica.varre(codigo)
    assert "coalesce" in nomes
    assert "alvo" in nomes


def test_varre_enxerga_chaves_de_dict_e_constantes_compostas():
    codigo = compile(
        "def f(v):\n"
        "    return ({'textFromCache': v, 'baseRendered': 1}, "
        "('nested', ('leaf',)), v in {'alpha', 'beta'})\n", "<t>", "exec"
    )
    nomes, textos = verifica.varre(codigo)
    assert "v" in nomes
    assert {"textFromCache", "baseRendered", "nested", "leaf", "alpha", "beta"} <= set(textos)


def test_varre_pyz_le_o_pacote_todo_nao_so_a_lista_de_conferencia():
    """O defeito 3: simbolo fora de `MODULOS_OBRIGATORIOS` era invisivel.

    Com a varredura limitada a lista, `--ausente` respondia "nao existe" para
    algo que estava no EXE. Este teste tranca a correcao: o modulo fora da
    lista tem de ser lido.
    """
    fora_da_lista = compile("MARCA_DO_MODULO_FORA = 1\n", "<t>", "exec")

    class PyzFalso:
        toc = ["desktop.window", "copilot.task_groups"]

        def extract(self, nome: str):
            if nome == "copilot.task_groups":
                return fora_da_lista
            return compile("x = 1\n", "<t>", "exec")

    nomes, _textos, lidos = verifica.varre_pyz(PyzFalso())
    assert lidos == 2, "varreu menos modulos do que o PYZ tem"
    assert "MARCA_DO_MODULO_FORA" in nomes
    assert "desktop.window" not in nomes  # o nome do modulo nao entra como codigo


def test_varre_pyz_ignora_entrada_que_nao_e_modulo():
    """O PYZ tem entradas que nao viram objeto de codigo; elas nao podem
    derrubar a varredura nem inflar a contagem."""

    class PyzComLixo:
        toc = ["bom", "lixo"]

        def extract(self, nome: str):
            if nome == "lixo":
                raise RuntimeError("nao e um modulo")
            return compile("y = 1\n", "<t>", "exec")

    _nomes, _textos, lidos = verifica.varre_pyz(PyzComLixo())
    assert lidos == 1


def test_varre_pyz_conta_o_que_leu():
    """Varredura vazia nao pode passar por varredura limpa: o numero e o sinal.

    A ferramenta imprime esse total justamente para que "nao achei nada" seja
    distinguivel de "nao olhei nada". Contar ZERO sozinho nao prova nada (o
    contador poderia estar morto), entao o mesmo teste exige que um PYZ com
    modulos conte modulos.
    """

    class PyzVazio:
        toc: list[str] = []

        def extract(self, nome: str):  # pragma: no cover - nao deve ser chamado
            raise AssertionError("nao deveria extrair nada de um PYZ vazio")

    class PyzDeTres:
        toc = ["a", "b", "c"]

        def extract(self, nome: str):
            return compile("z = 1\n", "<t>", "exec")

    assert verifica.varre_pyz(PyzVazio())[2] == 0
    assert verifica.varre_pyz(PyzDeTres())[2] == 3
