"""Workspaces (itens 282-289) -- layout de paineis do editor.

Os cinco workspaces de fabrica (editing/color/audio/graphics/captions) vem
com um layout padrao de quais paineis ficam visiveis. O usuario pode salvar
layouts proprios (287/288) e restaurar o padrao (289); tudo fica em
``<raiz>/workspaces.json`` (config do app, nao do projeto).

O layout e um dicionario livre ``painel -> visivel`` (bool) para nao engessar
a UI: o painel pode guardar mais campos no futuro sem mudar o contrato.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

from .common import *  # noqa: F401,F403

__all__ = ["PANELS", "WORKSPACE_DEFAULTS", "WorkspacesMixin"]

PANELS = (
    "media",
    "source",
    "program",
    "timeline",
    "inspector",
    "effects",
    "audio",
    "captions",
    "copilot",
    "qc",
)


def _layout(**visiveis: bool) -> Dict[str, bool]:
    base = {painel: True for painel in PANELS}
    base.update(visiveis)
    return base


WORKSPACE_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "editing": {"name": "Edicao", "layout": _layout()},
    "color": {"name": "Cor", "layout": _layout(captions=False, copilot=False, qc=False)},
    "audio": {"name": "Audio", "layout": _layout(captions=False, effects=False, qc=False)},
    "graphics": {"name": "Graficos", "layout": _layout(audio=False, captions=False, qc=False)},
    "captions": {"name": "Legendas", "layout": _layout(effects=False, qc=False)},
}

_MAX_CUSTOM = 50


def _normalize_layout(raw: Any) -> Dict[str, bool]:
    fonte = raw if isinstance(raw, dict) else {}
    return {painel: bool(fonte.get(painel, True)) for painel in PANELS}


class WorkspacesMixin:
    def _workspaces_path(self) -> Path:
        return self.root / "workspaces.json"

    def _load_ws_config(self) -> Dict[str, Any]:
        try:
            dados = _read_json(self._workspaces_path())
        except EditorSuiteError:
            return {}
        return dados if isinstance(dados, dict) else {}

    def _save_ws_config(self, dados: Dict[str, Any]) -> None:
        _atomic_json(self._workspaces_path(), dados)

    def _custom_workspaces(self, config: Dict[str, Any]) -> List[Dict[str, Any]]:
        custom = config.get("custom")
        if not isinstance(custom, list):
            return []
        itens = []
        for item in custom:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            itens.append(
                {
                    "id": str(item.get("id")),
                    "name": str(item.get("name") or "Workspace")[:60],
                    "layout": _normalize_layout(item.get("layout")),
                }
            )
        return itens

    def list_workspaces(self) -> Dict[str, Any]:
        """Itens 282-287: workspaces de fabrica + os do usuario."""
        config = self._load_ws_config()
        itens = [
            {
                "id": ident,
                "name": dados["name"],
                "builtin": True,
                "layout": _normalize_layout(dados["layout"]),
            }
            for ident, dados in WORKSPACE_DEFAULTS.items()
        ]
        itens.extend(
            {"builtin": False, **item} for item in self._custom_workspaces(config)
        )
        return {
            "items": itens,
            "active": str(config.get("active") or "editing"),
            "panels": list(PANELS),
            "customCount": len(itens) - len(WORKSPACE_DEFAULTS),
        }

    def save_workspace(self, spec: WorkspaceSave) -> Dict[str, Any]:
        """Itens 287/288: salva um workspace com o layout atual."""
        config = self._load_ws_config()
        custom = self._custom_workspaces(config)
        if len(custom) >= _MAX_CUSTOM:
            raise EditorSuiteError("TOO_MANY_WORKSPACES", "Limite de workspaces.")
        item = {
            "id": uuid.uuid4().hex,
            "name": str(spec.name)[:60],
            "layout": _normalize_layout(spec.layout),
        }
        custom.append(item)
        config["custom"] = custom
        config["active"] = item["id"]
        self._save_ws_config(config)
        return self.list_workspaces()

    def apply_workspace(self, workspace_id: str) -> Dict[str, Any]:
        """Aplica (devolve) o layout de um workspace e o marca como ativo."""
        config = self._load_ws_config()
        ident = str(workspace_id)
        if ident in WORKSPACE_DEFAULTS:
            layout = _normalize_layout(WORKSPACE_DEFAULTS[ident]["layout"])
            nome = WORKSPACE_DEFAULTS[ident]["name"]
        else:
            achado = next(
                (item for item in self._custom_workspaces(config) if item["id"] == ident),
                None,
            )
            if achado is None:
                raise EditorSuiteError(
                    "WORKSPACE_NOT_FOUND", "Workspace nao encontrado.", 404
                )
            layout = achado["layout"]
            nome = achado["name"]
        config["active"] = ident
        self._save_ws_config(config)
        return {"id": ident, "name": nome, "layout": layout}

    def delete_workspace(self, workspace_id: str) -> Dict[str, Any]:
        ident = str(workspace_id)
        if ident in WORKSPACE_DEFAULTS:
            raise EditorSuiteError(
                "WORKSPACE_BUILTIN", "Workspaces de fabrica nao podem ser apagados.", 422
            )
        config = self._load_ws_config()
        custom = self._custom_workspaces(config)
        if not any(item["id"] == ident for item in custom):
            raise EditorSuiteError(
                "WORKSPACE_NOT_FOUND", "Workspace nao encontrado.", 404
            )
        config["custom"] = [item for item in custom if item["id"] != ident]
        if str(config.get("active")) == ident:
            config["active"] = "editing"
        self._save_ws_config(config)
        return self.list_workspaces()

    def reset_workspaces(self) -> Dict[str, Any]:
        """Item 289: descarta os workspaces do usuario e volta ao padrao."""
        self._workspaces_path().unlink(missing_ok=True)
        return self.list_workspaces()
