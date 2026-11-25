"""Macros (item 382) -- sequencias de ferramentas do copiloto.

Um macro guarda uma lista de passos ``{tool, args}`` (nomes como
``project.rename`` ou ``timeline.add_clip``) no proprio projeto. `run_macro`
executa cada passo pelo `copilot.tool_router`, que ja valida a revisao na
hora -- por isso os argumentos NAO guardam `expectedRevision`.

Sem Qt, sem FFmpeg: a execucao e a mesma do copiloto, so enfileirada.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict

from .common import *  # noqa: F401,F403

__all__ = ["MacrosMixin"]

_MAX_MACROS = 200


def _macro_view(macro: Any) -> Dict[str, Any]:
    fonte = macro if isinstance(macro, dict) else {}
    return {
        "macroId": str(fonte.get("macroId") or ""),
        "name": str(fonte.get("name") or ""),
        "createdAt": fonte.get("createdAt"),
        "steps": [
            {"tool": str(passo.get("tool") or ""), "args": dict(passo.get("args") or {})}
            for passo in (fonte.get("steps") or [])
            if isinstance(passo, dict)
        ],
    }


class MacrosMixin:
    def _macros(self, project: Dict[str, Any]) -> list:
        macros = project.get("macros")
        if not isinstance(macros, list):
            macros = project["macros"] = []
        return macros

    def list_macros(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            return {"macros": [_macro_view(m) for m in self._macros(project)]}

    def save_macro(self, project_id: str, spec: MacroSave) -> Dict[str, Any]:
        """Item 382: cria (ou atualiza, por `macroId`) um macro."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            macros = self._macros(project)
            passos = [
                {"tool": str(passo.tool), "args": dict(passo.args)}
                for passo in spec.steps
            ]
            existente = next(
                (
                    m
                    for m in macros
                    if spec.macroId and str(m.get("macroId")) == str(spec.macroId)
                ),
                None,
            )
            if existente is not None:
                existente["name"] = spec.name[:60]
                existente["steps"] = passos
                macro = existente
            else:
                if len(macros) >= _MAX_MACROS:
                    raise EditorSuiteError(
                        "TOO_MANY_MACROS", "Limite de macros atingido."
                    )
                macro = {
                    "macroId": uuid.uuid4().hex,
                    "name": spec.name[:60],
                    "steps": passos,
                    "createdAt": _now_iso(),
                }
                macros.append(macro)
            saved = self._save_project(project)
        return {"macro": _macro_view(macro), "revision": saved.get("revision")}

    def delete_macro(self, project_id: str, macro_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            macros = self._macros(project)
            if not any(str(m.get("macroId")) == str(macro_id) for m in macros):
                raise EditorSuiteError("MACRO_NOT_FOUND", "Macro nao encontrado.", 404)
            project["macros"] = [
                m for m in macros if str(m.get("macroId")) != str(macro_id)
            ]
            saved = self._save_project(project)
        return {"deleted": str(macro_id), "revision": saved.get("revision")}

    def run_macro(self, project_id: str, macro_id: str) -> Dict[str, Any]:
        """Item 382: executa os passos do macro, na ordem, pelo tool_router."""
        from copilot import tool_router  # import tardio: evita ciclo

        with self.lock:
            project = self._load_project(project_id)
            macro = next(
                (
                    m
                    for m in self._macros(project)
                    if str(m.get("macroId")) == str(macro_id)
                ),
                None,
            )
            if macro is None:
                raise EditorSuiteError("MACRO_NOT_FOUND", "Macro nao encontrado.", 404)
            passos = list(macro.get("steps") or [])

        resultados = []
        for passo in passos:
            if not isinstance(passo, dict):
                continue
            tool = str(passo.get("tool") or "")
            args = dict(passo.get("args") or {})
            resultado = tool_router.call(self, project_id, tool, args)
            resumo = {
                chave: valor
                for chave, valor in resultado.items()
                if chave != "project"
            }
            resultados.append({"tool": tool, "ok": True, "result": resumo})
        final = self.get_project(project_id)
        return {
            "macroId": str(macro_id),
            "name": str(macro.get("name") or ""),
            "steps": resultados,
            "project": final,
        }
