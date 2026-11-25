"""Instala o hook de pre-commit versionado (`.githooks/`).

`core.hooksPath` e config LOCAL (nao vai no commit), entao cada clone/agente
precisa rodar isto uma vez. O hook em si e versionado.

Uso: python tools/install_hooks.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    if not (ROOT / ".githooks" / "pre-commit").is_file():
        print("erro: .githooks/pre-commit nao encontrado.", file=sys.stderr)
        return 1
    resultado = subprocess.run(
        ["git", "config", "core.hooksPath", ".githooks"], cwd=ROOT
    )
    if resultado.returncode != 0:
        print("erro: nao foi possivel configurar core.hooksPath.", file=sys.stderr)
        return resultado.returncode
    print("pre-commit instalado (core.hooksPath = .githooks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
