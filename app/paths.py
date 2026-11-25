"""Resolucao de diretorios de dados (Fase 0).

Situacao encontrada no codigo atual (mantida por compatibilidade):

* `backend/server.py`: `PEMARA_EDITOR_DATA` = pasta `editor_suite/`
  (contem `projects/`, `jobs/`, `voices/`, `runtime/`).
* `backend/config.py`: `PEMARA_EDITOR_DATA` = pasta `dados/`
  (contem `config.json`).

O mesmo env com dois sentidos e armadilha de migracao. Este modulo
expoe UM canonico novo e documenta os legados:

* `PVS_DATA_DIR` (novo, canonico): raiz de dados do usuario, ex.
  `%APPDATA%/PemaraVideoStudio`. Dentro dela: `editor_suite/` + `config.json`.
* Legados respeitados quando o canonico nao esta definido.

Em dev (rodando do fonte, sem freeze e sem `PVS_DATA_DIR`), o default
continua sendo `dados/editor_suite/` do repo — zero quebra para quem
usa `INSTALAR.bat`/`INICIAR.bat` e para a suite de testes.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "PemaraVideoStudio"

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_DADOS_DIR = REPO_ROOT / "dados"
REPO_SUITE_DIR = REPO_DADOS_DIR / "editor_suite"


def is_frozen() -> bool:
    """True quando empacotado (PyInstaller/Nuitka: `sys.frozen`)."""
    return bool(getattr(sys, "frozen", False))


def user_data_root() -> Path:
    """Raiz de dados por usuario (fora do repo/instalacao)."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME.lower().replace(" ", "-")


def _legacy_suite_dir() -> Path | None:
    """`PEMARA_EDITOR_DATA` legado: pode ser `editor_suite/` ou `dados/`."""
    raw = os.environ.get("PEMARA_EDITOR_DATA", "").strip()
    if not raw:
        return None
    candidate = Path(raw).expanduser()
    # Sentido server.py: a pasta JA e a editor_suite/ (tem projects/ ou jobs/).
    name = candidate.name.lower()
    if name == "editor_suite" or (candidate / "projects").exists():
        return candidate
    # Sentido config.py: e a pasta dados/ -> desce para editor_suite/.
    return candidate / "editor_suite"


def editor_data_root() -> Path:
    """Pasta `editor_suite/` efetiva (onde vivem projects/jobs/voices)."""
    canonical = os.environ.get("PVS_DATA_DIR", "").strip()
    if canonical:
        return Path(canonical).expanduser() / "editor_suite"
    legacy = _legacy_suite_dir()
    if legacy is not None:
        return legacy
    if is_frozen():
        return user_data_root() / "editor_suite"
    return REPO_SUITE_DIR


def config_path() -> Path:
    """Caminho efetivo do `config.json` (sem importar `config.py`)."""
    explicit = os.environ.get("PEMARA_EDITOR_CONFIG", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    canonical = os.environ.get("PVS_DATA_DIR", "").strip()
    if canonical:
        return Path(canonical).expanduser() / "config.json"
    legacy = os.environ.get("PEMARA_EDITOR_DATA", "").strip()
    if legacy:
        base = Path(legacy).expanduser()
        if base.name.lower() == "editor_suite":
            return base.parent / "config.json"
        return base / "config.json"
    if is_frozen():
        return user_data_root() / "config.json"
    return REPO_DADOS_DIR / "config.json"


def logs_dir() -> Path:
    """Pasta de logs (`logs/pvs.log`, `logs/render.log`, ... — secao 85)."""
    canonical = os.environ.get("PVS_DATA_DIR", "").strip()
    if canonical:
        return Path(canonical).expanduser() / "logs"
    if is_frozen():
        return user_data_root() / "logs"
    return REPO_ROOT / "logs"


def describe() -> dict:
    """Mapa de paths para `--smoke`/`--check` e diagnostico."""
    return {
        "repoRoot": str(REPO_ROOT),
        "frozen": is_frozen(),
        "editorData": str(editor_data_root()),
        "config": str(config_path()),
        "logs": str(logs_dir()),
    }
