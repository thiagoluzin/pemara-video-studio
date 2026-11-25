"""Consolidate / Project Manager (itens 143/144).

Copia o projeto para fora da pasta de trabalho:

* ``consolidate_project`` (143) -- so a midia USADA pelos clipes;
* ``package_project`` (144) com ``includeAll`` -- o pacote completo (toda a
  biblioteca), opcionalmente em ``.zip``.

O manifesto (`manifest.json`) diz de onde veio cada arquivo e o que ficou de
fora por estar offline, para o usuario auditar o que foi levado.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .common import *  # noqa: F401,F403

__all__ = ["ProjectToolsMixin", "used_asset_ids"]

# Item 277: lock de projeto. O arquivo fica dentro da pasta do projeto e
# guarda a instancia dona. Passadas 24 h o lock e considerado orfao (uma
# instancia que caiu sem liberar nao trava o projeto para sempre).
_LOCK_FILE = ".lock"
_LOCK_STALE_SECONDS = 24 * 3600


def _lock_timestamp(info: Dict[str, Any]) -> float:
    texto = str(info.get("createdAt") or "")
    try:
        when = datetime.fromisoformat(texto)
    except ValueError:
        return 0.0
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.timestamp()


def used_asset_ids(project: Dict[str, Any]) -> set[str]:
    """Ids de assets referenciados por algum clipe (todas as sequencias)."""
    usados: set[str] = set()
    for clip in project.get("clips", []):
        if isinstance(clip, dict) and clip.get("assetId"):
            usados.add(str(clip["assetId"]))
    for seq in project.get("sequences", []):
        for clip in seq.get("clips") or []:
            if isinstance(clip, dict) and clip.get("assetId"):
                usados.add(str(clip["assetId"]))
    return usados


class ProjectToolsMixin:
    def duplicate_project(self, project_id, spec, *, cancel_event=None, progress_callback=None):
        from .project_duplicate import duplicate_project
        return duplicate_project(self, project_id, spec, cancel_event=cancel_event,
                                 progress_callback=progress_callback)

    # -- lock de projeto (277) -------------------------------------------
    def _instance_id(self) -> str:
        return str(getattr(self, "instance_id", "") or "")

    def _ler_lock(self, project_id: str) -> Dict[str, Any]:
        caminho = self._project_dir(project_id) / _LOCK_FILE
        if not caminho.is_file():
            return {}
        try:
            info = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return info if isinstance(info, dict) else {}

    @staticmethod
    def _lock_stale(info: Dict[str, Any]) -> bool:
        if not info:
            return True
        idade = datetime.now(timezone.utc).timestamp() - _lock_timestamp(info)
        return idade > _LOCK_STALE_SECONDS

    def _check_project_lock(self, project_id: str, *, force: bool = False) -> None:
        """Recusa escrever num projeto travado por OUTRA instancia."""
        info = self._ler_lock(project_id)
        if not info:
            return
        dono = str(info.get("owner") or "")
        if force or dono == self._instance_id() or self._lock_stale(info):
            return
        raise EditorSuiteError(
            "PROJECT_LOCKED",
            "Este projeto esta aberto em outra instancia do editor.",
            409,
            {"owner": dono, "since": info.get("createdAt")},
        )

    def project_lock_status(self, project_id: str) -> Dict[str, Any]:
        info = self._ler_lock(project_id)
        if not info:
            return {"locked": False}
        return {
            "locked": True,
            "ownedByMe": str(info.get("owner") or "") == self._instance_id(),
            "stale": self._lock_stale(info),
            "owner": str(info.get("owner") or ""),
            "pid": int(info.get("pid") or 0),
            "since": info.get("createdAt"),
        }

    def lock_project(self, project_id: str, spec: ProjectLock) -> Dict[str, Any]:
        """Item 277: marca o projeto como aberto por esta instancia."""
        with self.lock:
            self._load_project(project_id)
            self._check_project_lock(project_id, force=spec.force)
            info = {
                "owner": self._instance_id(),
                "pid": os.getpid(),
                "createdAt": _now_iso(),
            }
            _atomic_json(self._project_dir(project_id) / _LOCK_FILE, info)
        return {"locked": True, **info}

    def unlock_project(self, project_id: str, spec: ProjectLock) -> Dict[str, Any]:
        with self.lock:
            caminho = self._project_dir(project_id) / _LOCK_FILE
            info = self._ler_lock(project_id)
            dono = str(info.get("owner") or "")
            if info and not spec.force and dono != self._instance_id() and not self._lock_stale(info):
                raise EditorSuiteError(
                    "PROJECT_LOCKED",
                    "O projeto esta travado por outra instancia.",
                    409,
                    {"owner": dono},
                )
            liberado = caminho.is_file()
            if liberado:
                caminho.unlink(missing_ok=True)
        return {"locked": False, "released": liberado}

    def _copiar_projeto(
        self, project_id: str, spec: ProjectConsolidate
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            project_dir = self._project_dir(project_id)
            documento = _clone(project)

        destino = Path(spec.destination).expanduser()
        if not destino.is_absolute() and not destino.drive:
            raise EditorSuiteError(
                "INVALID_DESTINATION", "Informe uma pasta de destino valida.", 422
            )
        if destino.resolve() == project_dir.resolve():
            raise EditorSuiteError(
                "INVALID_DESTINATION", "O destino nao pode ser a pasta do projeto.", 422
            )
        destino.mkdir(parents=True, exist_ok=True)
        media_dir = destino / "media"
        usados = (
            {str(a.get("assetId") or "") for a in documento.get("assets", [])}
            if spec.includeAll
            else used_asset_ids(documento)
        )
        manifesto: List[Dict[str, Any]] = []
        copiados = 0
        offline = 0
        usados_nomes: set[str] = set()
        for asset in documento.get("assets", []):
            asset_id = str(asset.get("assetId") or "")
            if asset_id not in usados:
                continue
            rel = str(asset.get("relativePath") or "")
            origem = (project_dir / rel) if rel else None
            if not (origem and origem.is_file()):
                offline += 1
                manifesto.append({"assetId": asset_id, "offline": True})
                continue
            nome = origem.name
            if nome in usados_nomes:
                nome = f"{asset_id}_{nome}"
            usados_nomes.add(nome)
            media_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origem, media_dir / nome)
            copiados += 1
            manifesto.append(
                {"assetId": asset_id, "source": rel, "destination": f"media/{nome}"}
            )
        (destino / "manifest.json").write_text(
            json.dumps(
                {"projectId": project_id, "media": manifesto},
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        shutil.copy2(project_dir / "project.json", destino / "project.json")
        pacote = ""
        if spec.zip:
            base = str(destino)
            criado = shutil.make_archive(base, "zip", root_dir=destino)
            pacote = Path(criado).name
        return {
            "projectId": project_id,
            "destination": str(destino),
            "copied": copiados,
            "offline": offline,
            "mode": "completo" if spec.includeAll else "usado",
            "zip": pacote,
            "manifest": manifesto,
        }

    def consolidate_project(
        self, project_id: str, spec: ProjectConsolidate
    ) -> Dict[str, Any]:
        """Item 143: copia so a midia usada."""
        return self._copiar_projeto(project_id, spec)

    def package_project(
        self, project_id: str, spec: ProjectConsolidate
    ) -> Dict[str, Any]:
        """Item 144: pacote completo (toda a midia), opcionalmente em zip."""
        return self._copiar_projeto(
            project_id, spec.model_copy(update={"includeAll": True})
        )
