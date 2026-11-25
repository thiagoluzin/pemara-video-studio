"""Catálogo e preferências dos comandos realmente ligados à janela desktop."""

from __future__ import annotations

from PySide6.QtCore import QObject, Property, Signal, Slot

from editor_core.shortcuts_store import DEFAULT_SHORTCUTS, normalize_keys
from editor_suite import ShortcutPatch


SUPPORTED = frozenset(DEFAULT_SHORTCUTS)
CATEGORIES = {"playback": "Reprodução", "timeline": "Timeline", "edit": "Histórico",
              "export": "Exportação", "view": "Interface", "multicam": "Multicam"}


class CommandController(QObject):
    actionsChanged = Signal()
    errorOccurred = Signal(str)

    def __init__(self, suite, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._actions: list[dict] = []
        self.refresh()

    @Property("QVariantList", notify=actionsChanged)
    def actions(self) -> list:
        return self._actions

    @Slot()
    def refresh(self) -> None:
        try:
            rows = [dict(row) for row in self._suite.list_shortcuts()["actions"]
                    if row["action"] in SUPPORTED]
            by_action = {row["action"]: row for row in rows}
            used: dict[str, list[str]] = {}
            for row in rows:
                if row["shortcut"]:
                    used.setdefault(row["shortcut"], []).append(row["action"])
            for row in rows:
                conflicts = used.get(row["shortcut"], [])
                conflict_labels = [
                    str(by_action[a]["label"]) for a in conflicts if a != row["action"] and a in by_action
                ]
                row["conflict"] = len(conflicts) > 1
                row["conflictLabels"] = conflict_labels
                row["conflictDetail"] = (
                    f"Conflito com: {', '.join(conflict_labels)}" if conflict_labels else ""
                )
                row["category"] = CATEGORIES[row["action"].split(".")[0]]
            self._actions = rows
            self.actionsChanged.emit()
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])

    @Slot(str, str, result=bool)
    def saveShortcut(self, action: str, keys: str) -> bool:
        """Recusa combinações inválidas/conflitantes sem alterar o arquivo."""
        if action not in SUPPORTED:
            self.errorOccurred.emit("Comando indisponível nesta versão.")
            return False
        value = normalize_keys(keys)
        if keys.strip() and not value:
            self.errorOccurred.emit("Use uma combinação como Ctrl+Alt+K, F5 ou Space.")
            return False
        effective = value or DEFAULT_SHORTCUTS[action][1]
        try:
            # Relê o disco: outro painel/API pode ter alterado o mapa.
            others = self._suite.list_shortcuts()["actions"]
            conflict = next((row for row in others if row["action"] in SUPPORTED
                             and row["action"] != action and effective
                             and row["shortcut"] == effective), None)
            if conflict:
                self.errorOccurred.emit(f"{effective} já está em uso: {conflict['label']}.")
                return False
            self._suite.set_shortcut(ShortcutPatch(action=action, keys=value))
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result=bool)
    def resetShortcuts(self) -> bool:
        try:
            self._suite.reset_shortcuts()
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
