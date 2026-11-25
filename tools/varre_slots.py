"""Varre os controladores procurando `@Slot` que NAO bate com a funcao.

Por que isto existe
-------------------
O decorador `@Slot(...)` e a assinatura que o Qt Expoe ao QML. Uma chamada
DIRETA de Python (`controller.addRegistryEffect(a, b)`) nao passa por ele: o
Python recebe os dois argumentos e o teste passa. Pelo QML, o Qt so
encaminha o que foi DECLARADO -- se o decorador declara um parametro e a
funcao pede dois, o slot estoura `TypeError` e o PySide6 engole: o PySide6
escreve a mensagem no stderr e devolve o valor padrao. O usuario clica e
NADA ACONTECE.

Foi assim que `addRegistryEffect` ficou quebrado na interface com 1375
testes verdes.

Uso:  python tools/varre_slots.py
Saida: uma linha por divergencia, e o codigo de saida 1 se houver alguma.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTROLADORES = REPO_ROOT / "desktop" / "controllers"


def _tipos_declarados(decorador: ast.expr) -> list[str] | None:
    """Os tipos do `@Slot(...)`, sem o `result=`. `None` = nao e um Slot."""
    alvo = decorador.func if isinstance(decorador, ast.Call) else decorador
    nome = getattr(alvo, "attr", None) or getattr(alvo, "id", None)
    if nome != "Slot":
        return None
    if not isinstance(decorador, ast.Call):
        return []  # `@Slot` pelado: nenhum argumento declarado
    tipos = []
    for arg in decorador.args:
        if isinstance(arg, ast.Constant):
            tipos.append(str(arg.value))
        elif isinstance(arg, ast.Attribute):
            tipos.append(arg.attr)
        else:
            tipos.append(ast.unparse(arg))
    return tipos


def _parametros(funcao: ast.FunctionDef) -> tuple[int, int]:
    """(total sem self, quantos sao obrigatorios)."""
    args = funcao.args
    nomes = [a.arg for a in args.posonlyargs + args.args]
    obrigatorios = len(nomes) - len(args.defaults)
    if args.vararg is not None:
        return (len(nomes) - 1, obrigatorios - 1)
    return (len(nomes) - 1, obrigatorios - 1)


#: Tipos que o Qt sabe converter e cujo nome coincide com o do Python.
_SIMPLES = {"str": str, "int": int, "float": float, "bool": bool}


def _anotacoes(funcao: ast.FunctionDef) -> list[str]:
    """A anotacao de cada parametro (sem self), "" quando nao ha."""
    args = funcao.args
    nos = args.posonlyargs + args.args
    saida = []
    for no in nos[1:]:
        if no.annotation is None:
            saida.append("")
        elif isinstance(no.annotation, ast.Name):
            saida.append(no.annotation.id)
        else:
            saida.append(ast.unparse(no.annotation))
    return saida


def _tipos_incompativeis(tipos: list[str], anotacoes: list[str]) -> list[str]:
    """Pares (declarado, anotado) em que o Qt converteria para o tipo errado.

    So compara quando os DOIS lados sao tipos simples: `QVariantList` nao tem
    anotacao Python correspondente e comparar daria falso positivo.
    """
    achados = []
    for declarado, anotado in zip(tipos, anotacoes, strict=False):
        if declarado not in _SIMPLES or anotado not in _SIMPLES:
            continue
        # `float` aceita `int` (o Qt promove); o contrario tambem e aceito
        # pelo Python, mas `str` <-> numero NAO: seria conversao silenciosa.
        par = {declarado, anotado}
        if par <= {"int", "float"}:
            continue
        if declarado != anotado:
            achados.append((declarado, anotado))
    return achados


def divergencias(raiz: Path | None = None) -> list[str]:
    """Divergencias em `raiz` (padrao: os controladores do projeto).

    `raiz` existe para o teste poder apontar para uma pasta SINTETICA: sem
    isso, um defeito no proprio detector (por exemplo a comparacao de
    aridade virar `if False`) deixaria a varredura real verde e ninguem
    notaria.
    """
    pasta = raiz or CONTROLADORES
    achados: list[str] = []
    for caminho in sorted(pasta.rglob("*.py")):
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorador in no.decorator_list:
                tipos = _tipos_declarados(decorador)
                if tipos is None:
                    continue
                total, obrigatorios = _parametros(no)
                try:
                    relativo = caminho.relative_to(REPO_ROOT)
                except ValueError:
                    relativo = caminho
                onde = f"{relativo}:{no.lineno} {no.name}"
                if len(tipos) < obrigatorios:
                    achados.append(
                        f"{onde}: @Slot declara {len(tipos)} parametro(s), "
                        f"a funcao exige {obrigatorios} -- o Qt vai engolir "
                        f"argumento e o slot estoura TypeError"
                    )
                elif len(tipos) > total:
                    achados.append(
                        f"{onde}: @Slot declara {len(tipos)} parametro(s), "
                        f"a funcao aceita {total}"
                    )
                else:
                    for declarado, anotado in _tipos_incompativeis(
                        tipos, _anotacoes(no)
                    ):
                        achados.append(
                            f"{onde}: @Slot declara {declarado!r}, "
                            f"a funcao anota {anotado!r}"
                        )
    return achados


def main() -> int:
    achados = divergencias()
    if not achados:
        print("nenhuma divergencia entre @Slot e a funcao")
        return 0
    for linha in achados:
        print(linha)
    print(f"\n{len(achados)} divergencia(s)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
