"""Cria um `git worktree` isolado para um agente.

Motivo: dois agentes no MESMO working tree entrelacam os commits e obrigam a
revalidar. Um worktree por agente resolve (ver AGENTS.md).

Uso:
    python tools/worktree_novo.py agente1
    git worktree list
    git worktree remove ../Pemara_editor-agente1
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str]) -> int:
    nome = (argv[0] if argv else "agente1").strip()
    if not nome:
        print("informe um nome (ex.: agente1).", file=sys.stderr)
        return 2
    destino = ROOT.parent / f"{ROOT.name}-{nome}"
    branch = f"agente/{nome}"
    if destino.exists():
        print(f"erro: {destino} ja existe.", file=sys.stderr)
        return 1
    resultado = subprocess.run(
        ["git", "worktree", "add", "-b", branch, str(destino)], cwd=ROOT
    )
    if resultado.returncode != 0:
        print("erro: git worktree falhou.", file=sys.stderr)
        return resultado.returncode
    print(f"worktree pronto: {destino} (branch {branch})")
    print("rode o provisionamento/venv nele antes dos testes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
