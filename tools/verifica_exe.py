"""Inspeciona o conteudo de um EXE onefile do PyInstaller.

Por que existe: o build deste projeto roda **sem `--clean`** (~5 min em vez de
~26), ou seja, e incremental. "O PyInstaller terminou sem erro" nao prova que
o modulo novo entrou no pacote, nem que entrou com o codigo novo — um cache
velho passa batido. Este script abre o arquivo e le o bytecode.

Uso:
    python tools/verifica_exe.py
    python tools/verifica_exe.py PemaraVideoStudio.exe --modulo desktop.local_paths
    python tools/verifica_exe.py --procura local_path,QUrl,toLocalFile
    python tools/verifica_exe.py --qml
    python tools/verifica_exe.py --procura idDoDrag,addAssetToTrack

O `--modulo` confirma presenca e mostra a docstring. O `--procura`/`--ausente`
varrem o **PYZ inteiro**, nao so os modulos da lista de conferencia, lendo
`co_names`, `co_varnames` e as strings de todos os objetos de codigo
(inclusive aninhados). O numero de modulos lidos e impresso: varredura vazia
nao pode passar por varredura limpa.

O `--procura`/`--ausente` varrem **tambem o TEXTO dos QML** dentro do
CArchive, e nao so o PYZ. Isso importa: os defeitos de interface moram no QML,
e o QML vai **comprimido** no arquivo — `grep` cru no `.exe` nao acha nada, e
uma busca que so olhasse o PYZ daria FALHA em codigo que esta la (aconteceu:
`--procura xAntes` acusou ausencia de um `MediaBin.qml` que estava dentro).
`--procura`/`--ausente` aceitam repetir a opcao e valores separados por virgula
— antes a repeticao SOBRESCREVIA a anterior em silencio, e a checagem rodava
sobre o ultimo valor.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path
from types import CodeType

RAIZ = Path(__file__).resolve().parent.parent
EXE_PADRAO = RAIZ / "PemaraVideoStudio.exe"

# Modulos que precisam estar no pacote. Se um deles sumir, o EXE quebra so em
# tempo de execucao — e num app `console=False` isso e uma janela que nao abre.
MODULOS_OBRIGATORIOS = [
    "desktop.window",
    "desktop.local_paths",
    "desktop.theme",
    "desktop.controllers.media_controller",
    "desktop.controllers.timeline_controller",
    "desktop.controllers.player_controller",
    "desktop.controllers.voice_controller",
    "editor_core.presets",
    "editor_core.group_composition",
    "editor_core.presets_store",
    "editor_core.favorites_store",
]

# QML que a interface precisa para existir. Se um sumir do pacote, a janela
# nao carrega (`exit 2`) ou carrega sem um pedaco — em silencio.
#
# Derivado da PASTA, nao escrito a mao: o `pvs_raiz.spec` copia
# `desktop/qml` inteira, entao o bundle tem de ter todos. A lista fixa que
# existia aqui tinha 5 de 22 e deixava `EffectsBrowser.qml` (item 76) de
# fora — um painel novo entrava sem ninguem conferir se chegou ao EXE.
QML_OBRIGATORIOS = sorted(
    caminho.name for caminho in (RAIZ / "desktop" / "qml").glob("*.qml")
)


def varre(codigo: CodeType) -> tuple[set[str], list[str]]:
    """Todos os nomes e todas as strings de um modulo, inclusive aninhados.

    Inclui `co_varnames`/`co_freevars`/`co_cellvars`, nao so `co_names`: um
    parametro ou uma variavel local e CODIGO, nao comentario. Sem isso,
    procurar por `coalesce` acertava porque a palavra aparecia numa docstring
    do modulo ao lado — prova por acidente, que passaria a valer mesmo se o
    codigo de verdade nunca tivesse entrado no pacote.
    """
    nomes: set[str] = set()
    textos: list[str] = []

    def _constante(value: object) -> None:
        if isinstance(value, str):
            textos.append(value)
        elif isinstance(value, CodeType):
            _anda(value)
        elif isinstance(value, (tuple, frozenset)):
            # CPython agrupa chaves de dict em uma tupla (CONST_KEY_MAP),
            # e também dobra tuplas/conjuntos literais. Ignorá-los causa
            # falso negativo em --procura e falso positivo em --ausente.
            for item in value:
                _constante(item)

    def _anda(c: CodeType) -> None:
        nomes.update(c.co_names)
        nomes.update(c.co_varnames)
        nomes.update(c.co_freevars)
        nomes.update(c.co_cellvars)
        for const in c.co_consts:
            _constante(const)

    _anda(codigo)
    return nomes, textos


def varre_pyz(za: object) -> tuple[set[str], list[str], int]:
    """Varre o PYZ INTEIRO — nao so os modulos da lista de conferencia.

    Varrer apenas `MODULOS_OBRIGATORIOS` fazia `--ausente` dar **verde falso**
    para simbolo que estava no pacote, so porque ele morava em outro modulo: o
    alvo nunca era lido e "nao encontrado" virava "nao existe". Um `--ausente`
    que mente e pior do que nao existir, porque e ele que prova que o codigo
    velho saiu. (Aconteceu: `--ausente GESTO_SEGUNDOS` passou com o simbolo
    dentro do EXE, so porque `copilot.task_groups` nao estava na lista.)

    Devolve tambem QUANTOS modulos foram lidos: uma varredura vazia nao pode
    passar por varredura limpa.
    """
    nomes: set[str] = set()
    textos: list[str] = []
    lidos = 0
    for nome in list(za.toc):
        try:
            codigo = za.extract(nome)
        except Exception:  # noqa: BLE001 - entrada que nao e modulo; seguir
            continue
        if not isinstance(codigo, CodeType):
            continue
        n, t = varre(codigo)
        nomes |= n
        textos += t
        lidos += 1
    return nomes, textos, lidos


def le_qml(ca: object) -> dict[str, str]:
    """Texto de todo QML/qmldir dentro do CArchive.

    Vazio nao e o mesmo que "nao tem nada a corrigir": o CArchive guarda os
    QML **comprimidos**, entao a extracao e o unico jeito de olhar. Quem chama
    avisa quantos arquivos foram lidos, para uma varredura vazia nao passar
    por varredura limpa.
    """
    achados: dict[str, str] = {}
    for nome in list(ca.toc):
        if not (nome.endswith(".qml") or nome.endswith("qmldir")):
            continue
        try:
            dados = ca.extract(nome)
        except Exception as exc:  # noqa: BLE001 - relatar e seguir
            print(f"  [aviso] nao consegui ler {nome}: {exc}")
            continue
        achados[nome] = dados.decode("utf-8", "replace")
    return achados


def abre_bundle(exe: Path) -> tuple[object, object, Path]:
    """Devolve `(CArchiveReader, ZlibArchiveReader, pasta temporaria)`."""
    from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader

    if not exe.is_file():
        raise SystemExit(f"nao encontrei o EXE: {exe}")

    ca = CArchiveReader(str(exe))
    entradas = list(ca.toc)
    nome_pyz = next((n for n in entradas if n.endswith(".pyz")), None)
    if nome_pyz is None:
        raise SystemExit("o bundle nao tem PYZ (empacotamento errado?)")
    print(f"[exe] {exe.name} — {len(entradas)} entradas no CArchive, pyz = {nome_pyz}")

    tmp = Path(tempfile.mkdtemp(prefix="pvs-pyz-"))
    destino = tmp / nome_pyz
    destino.write_bytes(ca.extract(nome_pyz))
    return ca, ZlibArchiveReader(str(destino)), tmp


def _lista(repetido: list[str] | None, virgulas: str) -> list[str]:
    """Junta `--x A --x B` com `--x A,B` numa lista so, sem duplicar.

    A repeticao da opcao precisa SOMAR. Com `action` de valor unico, o segundo
    `--procura` apagava o primeiro e a checagem rodava sobre um alvo so —
    dando "PASSOU" para uma lista que nunca foi verificada.
    """
    itens: list[str] = []
    for bruto in list(repetido or []) + [virgulas]:
        itens.extend(parte.strip() for parte in str(bruto).split(",") if parte.strip())
    vistos: set[str] = set()
    saida: list[str] = []
    for item in itens:
        if item not in vistos:
            vistos.add(item)
            saida.append(item)
    return saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("exe", nargs="?", default=str(EXE_PADRAO))
    ap.add_argument(
        "--modulo",
        action="append",
        default=[],
        help="modulo a confirmar (pode repetir). Default: os obrigatorios.",
    )
    ap.add_argument(
        "--procura",
        action="append",
        default=[],
        help="nome que so existe na versao corrigida (pode repetir; aceita virgulas).",
    )
    ap.add_argument(
        "--ausente",
        action="append",
        default=[],
        help="nome que NAO pode existir, ex. codigo removido (pode repetir).",
    )
    ap.add_argument(
        "--qml",
        action="store_true",
        help="listar os QML do bundle e conferir os obrigatorios.",
    )
    ap.add_argument(
        "--sem-qml",
        action="store_true",
        help="varrer so o PYZ (para comparar com o comportamento antigo).",
    )
    args = ap.parse_args(argv)

    exe = Path(args.exe).expanduser()
    ca, za, tmp = abre_bundle(exe)
    falhas: list[str] = []
    try:
        modulos = args.modulo or MODULOS_OBRIGATORIOS
        print(f"\n[modulos] {len(modulos)} a confirmar")
        for nome in modulos:
            if nome not in za.toc:
                print(f"  [FALHA] {nome}: ausente do PYZ")
                falhas.append(nome)
                continue
            codigo = za.extract(nome)
            doc = codigo.co_consts[0] if codigo.co_consts else ""
            doc = doc.splitlines()[0] if isinstance(doc, str) and doc else "(sem docstring)"
            print(f"  [ok   ] {nome}")
            print(f"          {doc}")

        qml: dict[str, str] = {}
        if not args.sem_qml:
            qml = le_qml(ca)
            print(f"\n[qml] {len(qml)} arquivo(s) lido(s) de dentro do CArchive")

        if args.qml:
            for nome in sorted(qml):
                print(f"  {nome}  ({len(qml[nome])} chars)")
            faltando = [n for n in QML_OBRIGATORIOS if not any(k.endswith(n) for k in qml)]
            if faltando:
                print(f"  [FALHA] QML obrigatorio ausente: {faltando}")
                falhas.extend(faltando)
            else:
                print(f"  [ok   ] os {len(QML_OBRIGATORIOS)} QML obrigatorios estao no bundle")

        alvos_procura = _lista(args.procura, "")
        alvos_ausente = _lista(args.ausente, "")
        if alvos_procura or alvos_ausente:
            nomes, textos, lidos = varre_pyz(za)
            print(f"\n[varredura] {lidos} modulo(s) do PYZ lido(s)")

            def _existe(alvo: str) -> bool:
                if alvo in nomes or any(alvo in t for t in textos):
                    return True
                # QML: o defeito de interface mora aqui e o texto so existe
                # depois de descomprimir o CArchive.
                return any(alvo in texto for texto in qml.values())

            if alvos_procura:
                print(f"\n[procura] deve existir ({len(alvos_procura)} alvo(s)): {alvos_procura}")
                for alvo in alvos_procura:
                    achou = _existe(alvo)
                    print(f"  [{'ok   ' if achou else 'FALHA'}] {alvo}")
                    if not achou:
                        falhas.append(alvo)

            if alvos_ausente:
                print(f"\n[ausente] NAO pode existir ({len(alvos_ausente)} alvo(s)): {alvos_ausente}")
                for alvo in alvos_ausente:
                    sobrou = _existe(alvo)
                    print(f"  [{'FALHA' if sobrou else 'ok   '}] {alvo}")
                    if sobrou:
                        falhas.append(f"{alvo} (deveria ter saido)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if falhas:
        print(f"\nFALHOU: {falhas}")
        return 1
    print("\nPASSOU: o bundle tem os modulos e o codigo esperados")
    return 0


if __name__ == "__main__":
    sys.exit(main())

