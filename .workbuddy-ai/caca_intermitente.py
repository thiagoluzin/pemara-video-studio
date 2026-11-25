"""Caca-falhas-intermitentes.

Roda a suíte (ou um subconjunto) N vezes, cada uma com seu proprio
`--junit-xml`, e cruza os resultados. O objetivo e separar duas coisas que
neste projeto se confundem facilmente:

  - teste realmente quebrado  -> falha em TODAS as rodadas
  - corrida/isolamento ruim  -> falha em ALGUMAS rodadas (e o teste muda
    de uma rodada para outra)

Por que JUnit e nao o exit code: aqui o `pytest` devolve exit=1 mesmo com
0 failures (o guarda de exclusao do sandbox aborta no teardown) e o resumo
final nao e impresso (addopts tem `-q`). So o XML diz a verdade.

Uso:
    python .workbuddy-ai/caca_intermitente.py                 # 3x, suíte toda
    python .workbuddy-ai/caca_intermitente.py --vezes 5
    python .workbuddy-ai/caca_intermitente.py --modulos tests/test_nle.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".workbuddy-ai" / "flaky"
MODULOS_PESADOS = [
    "tests/test_nle.py",
    "tests/test_editor_suite.py",
    "tests/test_assistant.py",
    "tests/test_assistant_workflow.py",
]


def run_once(index: int, modulos: list[str], workers: int) -> tuple[Path, float]:
    WORK.mkdir(parents=True, exist_ok=True)
    xml = WORK / f"run{index}.xml"
    cmd = [
        sys.executable, "-m", "pytest",
        *(modulos or []),
        "-n", str(workers),
        "--junit-xml", str(xml),
        "-q",
    ]
    started = time.time()
    subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    return xml, time.time() - started


def parse(xml: Path) -> tuple[int, dict[str, str]]:
    """Devolve (total, {teste: mensagem}) de um XML do pytest."""
    if not xml.is_file():
        return 0, {}
    root = ET.parse(xml).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    if suite is None:
        return 0, {}
    total = int(suite.get("tests") or 0)
    falhas: dict[str, str] = {}
    for case in suite.iter("testcase"):
        for node in list(case.findall("failure")) + list(case.findall("error")):
            name = f"{case.get('classname')}::{case.get('name')}"
            message = (node.get("message") or "").splitlines()
            falhas[name] = message[0][:160] if message else (node.get("type") or "")
    return total, falhas


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vezes", type=int, default=3)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--modulos", nargs="*", default=None,
                       help="padrao: modulos pesados (FFmpeg/temporarios)")
    args = parser.parse_args()

    modulos = args.modulos or MODULOS_PESADOS
    print(f"rodando {args.vezes}x em {modulos or ['suíte toda']}\n")

    historico: dict[str, list[int]] = defaultdict(list)
    mensagens: dict[str, str] = {}
    for index in range(1, args.vezes + 1):
        xml, elapsed = run_once(index, modulos, args.workers)
        total, falhas = parse(xml)
        status = "OK" if not falhas else f"{len(falhas)} FALHA(S)"
        print(f"rodada {index}: {total} testes, {status} ({elapsed:.0f}s)")
        for name, message in falhas.items():
            print(f"    - {name}: {message}")
            mensagens[name] = message
        vistos = set(falhas)
        for name in {n for n in historico} | vistos:
            if name in vistos:
                historico[name].append(index)
    print()
    if not historico:
        print("RESULTADO: nenhuma falha em nenhuma rodada.")
        return 0

    print("RESULTADO por teste:")
    for name, rodadas in sorted(historico.items(), key=lambda item: -len(item[1])):
        tipo = "SEMPRE QUEBRA" if len(rodadas) == args.vezes else "INTERMITENTE"
        print(f"  [{tipo}] {len(rodadas)}/{args.vezes} -> {name}")
        print(f"      {mensagens.get(name, '')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
