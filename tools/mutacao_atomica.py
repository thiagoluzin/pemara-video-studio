"""Mutacoes na gravacao atomica: a espera no `os.replace`.

O defeito que se defende aqui apareceu na suite completa, nao num teste novo:
`test_nle.py` falhou com `WinError 5` no `os.replace` e passou isolado logo
depois. No Windows isso e transitorio (antivirus, indexador, leitura concorrente)
e, sem espera, vira um salvamento perdido.

A mutacao mais perigosa deste arquivo e a terceira: engolir o erro da ultima
tentativa faz `_atomic_json` TERMINAR COMO SE TIVESSE DADO CERTO, com o arquivo
intacto no disco. Nada quebra, nada avisa, e o trabalho do usuario some.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
COMUM = RAIZ / "backend" / "editor_core" / "common.py"
T = "tests/test_atomic_json.py"

# (rotulo, de, para, teste)
MUTACOES = [
    (
        "sem espera: uma tentativa so",
        "_REPLACE_TENTATIVAS = 6",
        "_REPLACE_TENTATIVAS = 1",
        f"{T}::test_espera_e_consegue_quando_o_arquivo_esta_preso",
    ),
    (
        "espera entre as tentativas removida",
        "            time.sleep(_REPLACE_ESPERA * (tentativa + 1))",
        "            pass",
        f"{T}::test_espera_e_consegue_quando_o_arquivo_esta_preso",
    ),
    (
        "erro da ultima tentativa engolido (salvamento perdido em silencio)",
        "            if tentativa == _REPLACE_TENTATIVAS - 1:\n                raise",
        "            if False:\n                raise",
        f"{T}::test_arquivo_realmente_preso_levanta_e_limpa_o_temporario",
    ),
]


def roda_teste(alvo: str) -> bool:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", alvo],
        cwd=RAIZ, capture_output=True, text=True,
        env={**os.environ, "TESTES_COMPLETOS": "1"},
    )
    return r.returncode == 0


def main() -> int:
    original = COMUM.read_text(encoding="utf-8")
    falhas = []
    try:
        for rotulo, de, para, teste in MUTACOES:
            ocorrencias = original.count(de)
            if ocorrencias == 0:
                falhas.append(f"{rotulo}: TRECHO NAO ENCONTRADO (mutacao invalida)")
                continue
            COMUM.write_text(original.replace(de, para), encoding="utf-8")
            passou = roda_teste(teste)
            COMUM.write_text(original, encoding="utf-8")
            if passou:
                falhas.append(f"{rotulo}: o teste {teste} NAO mordeu")
            else:
                print(f"ok   {rotulo} ({ocorrencias}x) -> {teste.split('::')[-1]} mordeu")
    finally:
        COMUM.write_text(original, encoding="utf-8")

    print()
    if falhas:
        for item in falhas:
            print("FALHA:", item)
        return 1
    print(f"{len(MUTACOES)} mutacoes, todas mortas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
