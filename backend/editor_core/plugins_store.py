"""Gerenciador de plugins (item 379) -- instalar/ativar/desativar/atualizar/remover.

O editor NAO executa codigo de plugin fora do sandbox do item 380; aqui cuidamos
do CICLO DE VIDA dos arquivos `.pyscript`:

* a pasta e `<raiz>/plugins`;
* o estado ligado/desligado fica em `<raiz>/plugins.json` (config do app);
* `install_plugin` copia um arquivo LOCAL para a pasta; `update_plugin` troca o
  conteudo; `remove_plugin` apaga o arquivo e o estado.

Sem Qt, sem rede: testavel na suite rapida.
"""

from __future__ import annotations

import shutil
from typing import Any, Dict, List

from .common import *  # noqa: F401,F403

__all__ = ["PluginsMixin"]

_SUFFIX = ".pyscript"


class PluginsMixin:
    def _plugins_dir(self) -> Path:
        pasta = self.root / "plugins"
        pasta.mkdir(parents=True, exist_ok=True)
        return pasta

    def _plugins_state_path(self) -> Path:
        return self.root / "plugins.json"

    def _load_plugin_state(self) -> Dict[str, bool]:
        try:
            dados = _read_json(self._plugins_state_path())
        except EditorSuiteError:
            return {}
        if not isinstance(dados, dict):
            return {}
        return {str(k): bool(v) for k, v in dados.items()}

    def _save_plugin_state(self, estado: Dict[str, bool]) -> None:
        _atomic_json(self._plugins_state_path(), estado)

    def _plugin_file(self, plugin_id: str) -> Path:
        nome = _safe_leaf(str(plugin_id), "plugin")
        return self._plugins_dir() / f"{nome}{_SUFFIX}"

    def list_plugins(self) -> Dict[str, Any]:
        """Item 379: plugins instalados e o estado de cada um."""
        estado = self._load_plugin_state()
        itens: List[Dict[str, Any]] = []
        for arquivo in sorted(self._plugins_dir().glob(f"*{_SUFFIX}")):
            ident = arquivo.stem
            itens.append(
                {
                    "id": ident,
                    "name": ident,
                    "path": str(arquivo),
                    "size": arquivo.stat().st_size,
                    "enabled": bool(estado.get(ident, True)),
                }
            )
        return {"plugins": itens, "count": len(itens), "dir": str(self._plugins_dir())}

    def install_plugin(self, spec: PluginInstall) -> Dict[str, Any]:
        """Item 379: copia um `.pyscript` local para a pasta de plugins."""
        origem = Path(str(spec.source)).expanduser()
        if not origem.is_file():
            raise EditorSuiteError(
                "PLUGIN_SOURCE_NOT_FOUND", "Arquivo do plugin nao encontrado.", 404
            )
        if origem.suffix.lower() != _SUFFIX:
            raise EditorSuiteError(
                "INVALID_PLUGIN", f"O plugin precisa terminar em {_SUFFIX}.", 422
            )
        ident = _safe_leaf(str(spec.name or origem.stem), "plugin")
        destino = self._plugin_file(ident)
        shutil.copy2(origem, destino)
        estado = self._load_plugin_state()
        estado[ident] = True
        self._save_plugin_state(estado)
        return {
            "plugin": {
                "id": ident,
                "name": ident,
                "path": str(destino),
                "size": destino.stat().st_size,
                "enabled": True,
            }
        }

    def patch_plugin(self, plugin_id: str, spec: PluginPatch) -> Dict[str, Any]:
        """Item 379: troca o conteudo (source) e/ou liga/desliga (enabled)."""
        destino = self._plugin_file(plugin_id)
        if not destino.is_file():
            raise EditorSuiteError("PLUGIN_NOT_FOUND", "Plugin nao encontrado.", 404)
        estado = self._load_plugin_state()
        if spec.source:
            origem = Path(str(spec.source)).expanduser()
            if not origem.is_file():
                raise EditorSuiteError(
                    "PLUGIN_SOURCE_NOT_FOUND", "Arquivo do plugin nao encontrado.", 404
                )
            shutil.copy2(origem, destino)
        if spec.enabled is not None:
            estado[str(plugin_id)] = bool(spec.enabled)
        self._save_plugin_state(estado)
        return {
            "plugin": {
                "id": str(plugin_id),
                "name": str(plugin_id),
                "path": str(destino),
                "size": destino.stat().st_size,
                "enabled": bool(estado.get(str(plugin_id), True)),
            }
        }

    def remove_plugin(self, plugin_id: str) -> Dict[str, Any]:
        destino = self._plugin_file(plugin_id)
        if not destino.is_file():
            raise EditorSuiteError("PLUGIN_NOT_FOUND", "Plugin nao encontrado.", 404)
        destino.unlink(missing_ok=True)
        estado = self._load_plugin_state()
        estado.pop(str(plugin_id), None)
        self._save_plugin_state(estado)
        return {"removed": str(plugin_id)}
