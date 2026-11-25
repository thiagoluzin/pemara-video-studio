"""Preferências de cache acessíveis pelo diálogo de configurações."""
from PySide6.QtCore import QObject, Slot

from editor_core.cache_policy import (
    budget_mib,
    cache_size,
    clear_segments,
    preview_cache_info,
    prune_preview_cache,
    set_budget,
    set_total_budget,
)


class CacheController(QObject):
    def __init__(self, suite, parent=None):
        super().__init__(parent)
        self._suite = suite

    @Slot(str, result="QVariantMap")
    def info(self, project_id):
        try:
            return {"ok": True, "budgetMiB": budget_mib(self._suite),
                    "bytes": cache_size(self._suite, project_id), **preview_cache_info(self._suite)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)[:300]}

    @Slot(int, result="QVariantMap")
    def saveBudget(self, value):
        try:
            set_budget(self._suite, value)
            return {"ok": True, "message": "Limite salvo. Aplicado ao terminar cada composição de prévia."}
        except Exception as exc:
            return {"ok": False, "message": str(exc)[:300]}

    @Slot(int, str, result="QVariantMap")
    def saveTotalBudget(self, value, project_id):
        try:
            set_total_budget(self._suite, value)
            result = prune_preview_cache(self._suite, protected_project_id=project_id)
            message = "Limite global salvo."
            if result.get("busy"):
                message += " A manutenção já está em andamento; atualize o uso em instantes."
            elif result.get("overBudgetBytes", 0):
                message += " O uso continua acima do limite porque há prévia ou cache do projeto aberto preservado, render ativo ou arquivo ocupado."
            elif result.get("removed"):
                message += f" {result['removed']} arquivos de cache antigos removidos."
            return {**result, "ok": True, "message": message}
        except Exception as exc:
            return {"ok": False, "message": str(exc)[:300]}

    @Slot(str, result="QVariantMap")
    def clear(self, project_id):
        try:
            result = clear_segments(self._suite, project_id)
            message = ("Alguns arquivos estão em uso. Tente novamente depois."
                       if result["failed"] else "Cache reutilizável limpo.")
            return {**result, "ok": not result["failed"], "message": message}
        except Exception as exc:
            return {"ok": False, "message": str(exc)[:300]}
