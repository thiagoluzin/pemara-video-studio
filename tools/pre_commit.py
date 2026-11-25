"""Hook de pre-commit: `ruff` + guardas de UI (slots e QML).

Roda em segundos e pega o que a suite verde nao pega: QML que nao compila e
`@Slot` que o QML chama e nao existe (ja derrubou a janela com 1375 testes
verdes). Pule de proposito com `git commit --no-verify`.

Instale com: `python tools/install_hooks.py` (configura `core.hooksPath`).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

CHECKS = (
    ("ruff", [PY, "-m", "ruff", "check", "."]),
    (
        "UI (slots declarados + QML compila)",
        [
            PY, "-m", "pytest", "-q",
            "tests/test_slots_declarados.py",
            "tests/test_grade_controller.py::test_qml_painel_compila",
        ],
    ),
)


def main() -> int:
    for nome, comando in CHECKS:
        print(f"[pre-commit] {nome}...", flush=True)
        resultado = subprocess.run(comando, cwd=ROOT)
        if resultado.returncode != 0:
            print(
                f"[pre-commit] {nome} FALHOU. Corrija ou use `git commit --no-verify`.",
                file=sys.stderr,
            )
            return resultado.returncode
    print("[pre-commit] ok", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
