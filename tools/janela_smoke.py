"""Abre a janela real do PVS (offscreen), espera alguns segundos e fecha.

Serve para pegar erro de QML que so aparece no caminho de boot completo
(create_suite + todos os controllers + Main.qml), que os testes de painel
nao cobrem. Le o log `pvs.log` e reporta as linhas `QML:`.

Uso: python tools/janela_smoke.py [segundos]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402


def main() -> int:
    from desktop.window import run_desktop

    segundos = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
    pasta = Path(tempfile.mkdtemp(prefix="pvs-janela-"))
    # A janela e criada aqui: `run_desktop` reaproveita a instancia, e o
    # timer de fechamento precisa existir ANTES do `app.exec()`.
    app = QGuiApplication.instance() or QGuiApplication([])
    QTimer.singleShot(int(segundos * 1000), app.quit)
    codigo = run_desktop(pasta / "editor_suite")

    log = pasta / "logs" / "pvs.log"
    linhas = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.is_file() else []
    qml = [linha for linha in linhas if "QML:" in linha]
    for linha in qml:
        print(linha)
    print(f"janela: codigo={codigo} linhas_de_log={len(linhas)} avisos_de_qml={len(qml)}")
    return 1 if qml else 0


if __name__ == "__main__":
    raise SystemExit(main())
