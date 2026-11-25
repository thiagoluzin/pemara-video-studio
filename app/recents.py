"""Projetos recentes (FASE 3): `recent.json` ao lado dos dados.

Formato: `[{"projectId": ..., "name": ..., "openedAt": ...}]`, max 12,
deduplicado, entradas de pastas ausentes podadas na leitura. Fica junto
da raiz de dados (portavel com `PVS_DATA_DIR`), nunca dentro do projeto.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

MAX_RECENT = 12


def recents_path(data_root: str | Path) -> Path:
    """`data_root` = pasta `editor_suite/`; o json vive ao lado dela."""
    return Path(data_root).expanduser().parent / "recent.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_recents(data_root: str | Path, projects_root: str | Path) -> list[dict]:
    try:
        raw = json.loads(recents_path(data_root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    projects_root = Path(projects_root).resolve()
    valid = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("projectId") or "")
        directory = (projects_root / pid).resolve()
        if not pid or directory.parent != projects_root or not ((directory / "project.json").is_file()
                          or (projects_root / pid / "history").is_dir()):
            continue
        name = str(item.get("name") or pid)
        try:
            current = json.loads((directory / 'project.json').read_text(encoding='utf-8'))
            if isinstance(current, dict) and current.get('projectId') == pid and current.get('name'):
                name = str(current['name'])
        except (OSError, ValueError):
            pass
        valid.append(
            {
                "projectId": pid,
                "name": name,
                "openedAt": str(item.get("openedAt") or ""),
            }
        )
    return valid[:MAX_RECENT]


def record_recent(
    data_root: str | Path, projects_root: str | Path, project_id: str, name: str
) -> list[dict]:
    items = [i for i in load_recents(data_root, projects_root) if i["projectId"] != project_id]
    items.insert(0, {"projectId": project_id, "name": name or project_id, "openedAt": _now()})
    items = items[:MAX_RECENT]
    path = recents_path(data_root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        from editor_core.common import _atomic_json
        _atomic_json(path, items)
    except OSError:
        pass
    return items


def prune_recent(data_root: str | Path, projects_root: str | Path, project_id: str) -> None:
    items = [i for i in load_recents(data_root, projects_root) if i["projectId"] != project_id]
    try:
        from editor_core.common import _atomic_json
        _atomic_json(recents_path(data_root), items)
    except OSError:
        pass


def rename_recent(data_root: str | Path, projects_root: str | Path, project_id: str, name: str) -> None:
    """Atualiza o nome sem alterar a ordem ou a data de abertura."""
    items = load_recents(data_root, projects_root)
    for item in items:
        if item['projectId'] == project_id:
            item['name'] = name
            try:
                from editor_core.common import _atomic_json
                _atomic_json(recents_path(data_root), items)
            except OSError:
                pass
            return
