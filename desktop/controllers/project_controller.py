"""ProjectController — projetos via chamada direta ao nucleo (Fase 1, secao 90).

Exposto ao QML como contexto `projectController`. Sem HTTP, sem
localhost: cada slot chama `PemaraEditorSuite` no mesmo processo e
emite `projectsChanged` para a interface reagir.
"""

from __future__ import annotations

from typing import Any
import threading

from PySide6.QtCore import QObject, Property, Signal, Slot

from editor_suite import (
    ProjectCreate,
    ProjectDuplicate,
    ProjectPatch,
    SequenceCreate,
    SequenceDuplicate,
    SequenceOpen,
    SequencePatch,
    SequenceSettings,
    VersionRestore,
)


class ProjectController(QObject):
    """Ponte QML <-> EditorSuite para o painel de projetos."""

    projectsChanged = Signal()
    errorOccurred = Signal(str)
    currentProjectChanged = Signal()
    recentsChanged = Signal()
    sequencesChanged = Signal()
    repairChanged = Signal()
    repairRequested = Signal()
    versionsChanged = Signal()
    versionsRequested = Signal()
    projectRestored = Signal()
    duplicationChanged = Signal()
    _duplicationProgress = Signal(int)
    _duplicationResult = Signal(str, str, str)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._projects: list[dict] = []
        self._current_project_id = ""
        self._recents: list[dict] = []
        self._sequences: list[dict] = []
        self._active_sequence_id = ""
        self._sequence_switch_handler = None
        self._sequence_index: list[dict] = []
        self._commands = None
        self._workspace = None
        self._cache = None
        self._repair: dict = {}
        self._versions: dict = {}
        self._duplication_active = False
        self._duplication_percent = 0
        self._duplication_message = ''
        self._duplicate_worker = None
        self._duplicate_cancel = threading.Event()
        self._closing = False
        self._duplicationProgress.connect(self._on_duplication_progress)
        self._duplicationResult.connect(self._on_duplication_result)
        self.refresh()
        self.refreshRecents()

    # -- leitura ------------------------------------------------------
    @Property(QObject, constant=True)
    def cache(self):
        if self._cache is None:
            from desktop.controllers.cache_controller import CacheController

            self._cache = CacheController(self._suite, self)
        return self._cache

    @Property(QObject, constant=True)
    def commands(self):
        if self._commands is None:
            from desktop.controllers.command_controller import CommandController

            self._commands = CommandController(self._suite, self)
        return self._commands

    @Property(QObject, constant=True)
    def workspace(self):
        if self._workspace is None:
            from desktop.controllers.workspace_controller import WorkspaceController

            self._workspace = WorkspaceController(self._suite, self)
        return self._workspace

    def _snapshot(self) -> list[dict]:
        payload = self._suite.list_projects(1, 100)
        items = payload.get("items", [])
        return [
            {
                "projectId": item.get("projectId", ""),
                "name": item.get("name", ""),
                "revision": item.get("revision", 0),
                "updatedAt": item.get("updatedAt", ""),
                "clipCount": item.get("clipCount", 0),
                "duration": item.get("duration", 0.0),
            }
            for item in items
        ]

    def _get_projects(self) -> list[dict]:
        return self._projects

    projects = Property("QVariantList", _get_projects, notify=projectsChanged)

    # -- escrita (slots chamados pelo QML) -----------------------------
    @Slot()
    def refresh(self) -> None:
        """Recarrega a lista do disco e avisa o QML."""
        try:
            self._projects = self._snapshot()
        except Exception as exc:  # nunca derruba a janela: vira toast no QML
            self.errorOccurred.emit(str(exc)[:300])
            self._projects = []
        self.projectsChanged.emit()
        self.refreshRecents()

    @Slot(str, result=str)
    def createProject(self, name: str) -> str:
        """Cria o projeto e retorna o `projectId` ("" em caso de erro)."""
        return self.createProjectWithSettings(name, 1920, 1080, 30.0)

    @Slot(str, int, int, float, result=str)
    def createProjectWithSettings(self, name: str, width: int, height: int, fps: float) -> str:
        """Cria com os ajustes escolhidos, antes de qualquer importacao."""
        try:
            request = ProjectCreate(name=name.strip() or "Sem titulo", width=width, height=height, fps=fps)
            created = self._suite.create_project(request)
            self.refresh()
            return str(created.get("projectId", ""))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ""

    @Slot(str, str, int, result=bool)
    def renameProject(self, project_id: str, name: str, expected_revision: int) -> bool:
        """Renomeia com revisao fresca (Bin/Timeline bumpam fora daqui;
        o parametro existe por compatibilidade com o QML)."""
        try:
            fresh = int(self._suite.get_project(project_id).get("revision") or 0)
            self._suite.patch_project(
                project_id,
                ProjectPatch(name=name.strip(), expectedRevision=fresh or int(expected_revision)),
            )
            if hasattr(self._suite, 'root') and hasattr(self._suite, 'projects_root'):
                from app.recents import rename_recent
                rename_recent(self._suite.root, self._suite.projects_root, project_id, name.strip())
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(str, result=bool)
    def deleteProject(self, project_id: str) -> bool:
        try:
            self._suite.delete_project(project_id)
            try:
                from app.recents import prune_recent

                prune_recent(self._suite.root, self._suite.projects_root, project_id)
            except Exception:
                pass
            if project_id == self._current_project_id:
                self._current_project_id = ""
                self.currentProjectChanged.emit()
            self.refresh()
            self.refreshRecents()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    duplicationActive = Property(bool, lambda self: self._duplication_active, notify=duplicationChanged)
    duplicationPercent = Property(int, lambda self: self._duplication_percent, notify=duplicationChanged)
    duplicationMessage = Property(str, lambda self: self._duplication_message, notify=duplicationChanged)

    @Slot(str, str, int, result=bool)
    def duplicateProject(self, project_id: str, name: str, expected_revision: int) -> bool:
        if self._closing or self._duplication_active or (self._duplicate_worker and self._duplicate_worker.is_alive()):
            return False
        try:
            spec = ProjectDuplicate(name=name.strip(), expectedRevision=expected_revision)
            current = self._suite.get_project(project_id)
            self._suite._check_revision(current, spec.expectedRevision)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self._duplicate_cancel = threading.Event()
        cancel = self._duplicate_cancel
        self._duplication_active, self._duplication_percent = True, 0
        self._duplication_message = 'Copiando a edição e a mídia do projeto…'
        self.duplicationChanged.emit()
        def progress(done, total):
            if not self._closing:
                self._duplicationProgress.emit(min(99, int(100 * done / max(1, total))))
        def run():
            pid, code, message = '', '', ''
            try:
                created = self._suite.duplicate_project(project_id, spec,
                    cancel_event=cancel, progress_callback=progress)
                pid = created['projectId']
            except Exception as exc:
                code = str(getattr(exc, 'code', 'PROJECT_DUPLICATE_FAILED'))
                message = str(exc)[:300]
            if not self._closing:
                self._duplicationResult.emit(pid, code, message)
        self._duplicate_worker = threading.Thread(target=run, name='pvs-project-duplicate', daemon=True)
        self._duplicate_worker.start()
        return True

    @Slot(int)
    def _on_duplication_progress(self, percent: int) -> None:
        if self._closing or not self._duplication_active:
            return
        self._duplication_percent = percent
        self.duplicationChanged.emit()

    @Slot(str, str, str)
    def _on_duplication_result(self, project_id: str, code: str, message: str) -> None:
        if self._closing:
            return
        self._duplication_active = False
        if project_id:
            self._duplication_percent = 100
            self._duplication_message = 'Projeto duplicado com mídia independente.'
            self.refresh()
            self.openProject(project_id)
        else:
            self._duplication_message = message
            if code != 'PROJECT_DUPLICATE_CANCELED':
                self.errorOccurred.emit(message)
        self.duplicationChanged.emit()

    @Slot(result=bool)
    def cancelDuplication(self) -> bool:
        if not self._duplication_active:
            return False
        self._duplicate_cancel.set()
        self._duplication_message = 'Cancelando duplicação…'
        self.duplicationChanged.emit()
        return True

    def shutdown(self) -> bool:
        self._closing = True
        self._duplicate_cancel.set()
        if self._duplicate_worker:
            self._duplicate_worker.join(timeout=3)
        return not (self._duplicate_worker and self._duplicate_worker.is_alive())

    @Slot(str, result="QVariantMap")
    def getProject(self, project_id: str) -> dict:
        """Fonte absoluta da timeline (secao 29): o QML le daqui."""
        try:
            return dict(self._suite.get_project(project_id))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}

    # -- projeto aberto (Fase 2: Media Bin segue o projeto corrente) ----
    def _get_current_project_id(self) -> str:
        return self._current_project_id

    currentProjectId = Property(str, _get_current_project_id, notify=currentProjectChanged)

    @Property('QVariantMap', notify=versionsChanged)
    def versions(self):
        return self._versions

    @Slot(result=bool)
    def refreshVersions(self) -> bool:
        pid = self._current_project_id
        if not pid:
            return False
        try:
            with self._suite.lock:
                current = self._suite.get_project(pid)
                items = self._suite.list_history(pid)['items']
            items = [{**row, 'label': f"Versão {row['revision']} · {row.get('savedAt') or ''} · {row['clipCount']} clipe(s)"}
                for row in items]
            self._versions = {'projectId': pid, 'name': current['name'],
                'currentRevision': current['revision'], 'items': items, 'error': ''}
            self.versionsChanged.emit()
            return True
        except Exception as exc:
            self._versions = {'projectId': pid, 'items': [], 'error': str(exc)[:300]}
            self.versionsChanged.emit()
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result=bool)
    def showVersions(self) -> bool:
        if not self.refreshVersions():
            return False
        self.versionsRequested.emit()
        return True

    @Slot(int, result=bool)
    def restoreSavedVersion(self, revision: int) -> bool:
        info = self._versions
        pid = str(info.get('projectId') or '')
        item = next((row for row in info.get('items', []) if row['revision'] == revision), None)
        if (not pid or pid != self._current_project_id or not item
                or revision == info.get('currentRevision')):
            self._versions = {**info, 'error': 'Atualize a lista e escolha uma versão anterior do projeto aberto.'}
            self.versionsChanged.emit()
            return False
        try:
            restored = self._suite.restore_revision(pid, VersionRestore(
                expectedRevision=info['currentRevision'], revision=revision,
                expectedSnapshotToken=item['snapshotToken']))
            history = getattr(self._suite, 'task_history', None)
            if callable(getattr(history, 'clear_project', None)):
                history.clear_project(pid)
            from app.logging_setup import get_logger
            get_logger('pvs').info('Projeto %s restaurado da versão %s; versão anterior guardada em %s',
                pid, revision, restored['preservedRelativePath'])
            self.refresh()
            if not self.openProject(pid):
                return False
            self.projectRestored.emit()
            return True
        except Exception as exc:
            import errno
            if isinstance(exc, OSError):
                message = ('Sem espaço para preservar e restaurar o projeto. Libere espaço e tente novamente.'
                    if exc.errno == errno.ENOSPC else
                    'Não foi possível gravar a restauração. Verifique a permissão da pasta e tente novamente.')
            else:
                message = str(exc)[:300]
            self._versions = {**info, 'error': message}
            self.versionsChanged.emit()
            self.errorOccurred.emit(message)
            return False

    @Property("QVariantMap", notify=repairChanged)
    def repair(self):
        return self._repair

    @Slot()
    def dismissRepair(self) -> None:
        self._repair = {}
        self.repairChanged.emit()

    def _offer_repair(self, project_id: str) -> None:
        describe = getattr(self._suite, 'project_recovery_info', None)
        if not callable(describe):
            return
        try:
            info = describe(project_id)
        except Exception:
            return
        if info:
            self._repair = dict(info)
            self.repairChanged.emit()
            self.repairRequested.emit()

    @Slot(result=bool)
    def restoreDamagedProject(self) -> bool:
        if not self._repair.get('available'):
            return False
        pid = str(self._repair.get('projectId') or '')
        try:
            restored = self._suite.recover_damaged_project(pid, str(self._repair.get('token') or ''))
            from app.logging_setup import get_logger
            get_logger('pvs').info('Projeto %s restaurado da revisão %s; original preservado em %s',
                pid, restored.get('restoredRevision'), restored.get('preservedRelativePath') or '(arquivo ausente)')
            self.refresh()
            if not self.openProject(pid):
                return False
            self.projectRestored.emit()
            self.dismissRepair()
            return True
        except Exception as exc:
            import errno
            if isinstance(exc, OSError):
                message = ('Sem espaço para restaurar o projeto. Libere espaço e tente novamente.'
                    if exc.errno == errno.ENOSPC else
                    'Não foi possível gravar a restauração. Verifique a permissão da pasta e tente novamente.')
            else:
                message = str(exc)[:300]
            self._repair = {**self._repair, 'error': message}
            self.repairChanged.emit()
            self.errorOccurred.emit(message)
            return False

    @Slot(str, result=bool)
    def openProject(self, project_id: str) -> bool:
        """Valida no nucleo antes de marcar como aberto + registra recente."""
        try:
            project = self._suite.get_project(project_id)
            self.refresh()
            self._current_project_id = str(project_id)
            self.refreshSequences()
            self.currentProjectChanged.emit()
            self._record_recent(project)
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            if getattr(exc, 'code', None) != 'PROJECT_VERSION_UNSUPPORTED':
                self._offer_repair(project_id)
            return False

    @Slot()
    def closeProject(self) -> None:
        self._current_project_id = ""
        self._sequences = []
        self._active_sequence_id = ""
        self._sequence_index = []
        self.currentProjectChanged.emit()
        self.sequencesChanged.emit()

    # -- sequencias (itens 169-173) ------------------------------------
    def _get_sequences(self) -> list[dict]:
        return self._sequences

    sequences = Property("QVariantList", _get_sequences, notify=sequencesChanged)

    def _get_active_sequence_id(self) -> str:
        return self._active_sequence_id

    activeSequenceId = Property(
        str, _get_active_sequence_id, notify=sequencesChanged
    )

    def _get_sequence_index(self) -> list[dict]:
        return self._sequence_index

    sequenceIndex = Property(
        "QVariantList", _get_sequence_index, notify=sequencesChanged
    )

    def _revision(self) -> int:
        return int(
            self._suite.get_project(self._current_project_id).get("revision") or 0
        )

    def _sem_projeto(self) -> bool:
        if not self._current_project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return True
        return False

    @Slot()
    def refreshSequences(self) -> None:
        if not self._current_project_id:
            self._sequences = []
            self._active_sequence_id = ""
            self._sequence_index = []
            self.sequencesChanged.emit()
            return
        try:
            info = self._suite.list_sequences(self._current_project_id)
            self._sequences = list(info.get("items") or [])
            self._active_sequence_id = str(info.get("activeSequenceId") or "")
            indice = self._suite.sequence_index(self._current_project_id)
            self._sequence_index = list(indice.get("rows") or [])
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            self._sequences = []
            self._sequence_index = []
        self.sequencesChanged.emit()

    @Slot(str, result=bool)
    def createSequence(self, name: str = "") -> bool:
        if self._sem_projeto():
            return False
        try:
            self._suite.create_sequence(
                self._current_project_id,
                SequenceCreate(
                    expectedRevision=self._revision(),
                    name=str(name or "").strip() or None,
                ),
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refreshSequences()
        return True

    @Slot(str, result=bool)
    def openSequence(self, sequence_id: str) -> bool:
        if self._sem_projeto():
            return False
        try:
            current = self._suite.get_project(self._current_project_id)
            target = str(sequence_id or "")
            exists = any(str(s.get('sequenceId')) == target for s in current.get('sequences') or [])
            if (exists and target != current.get('activeSequenceId')
                    and self._sequence_switch_handler is not None
                    and not self._sequence_switch_handler(target)):
                self.errorOccurred.emit('Não foi possível concluir os ajustes da sequência atual. A troca foi cancelada.')
                return False
            self._suite.open_sequence(
                self._current_project_id,
                SequenceOpen(
                    expectedRevision=self._revision(),
                    sequenceId=str(sequence_id or ""),
                ),
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refreshSequences()
        self.currentProjectChanged.emit()
        return True

    def bindSequenceSwitchHandler(self, handler) -> None:
        """Finish edits against the old sequence before changing its context."""
        self._sequence_switch_handler = handler

    @Slot(str, str, result=bool)
    def renameSequence(self, sequence_id: str, name: str) -> bool:
        if self._sem_projeto():
            return False
        try:
            self._suite.rename_sequence(
                self._current_project_id,
                str(sequence_id or ""),
                SequencePatch(
                    expectedRevision=self._revision(),
                    name=str(name or "").strip() or "Sem nome",
                ),
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refreshSequences()
        return True

    @Slot(str, result=bool)
    @Slot(str, str, result=bool)
    def duplicateSequence(self, sequence_id: str, name: str = "") -> bool:
        if self._sem_projeto():
            return False
        try:
            self._suite.duplicate_sequence(
                self._current_project_id,
                SequenceDuplicate(
                    expectedRevision=self._revision(),
                    sequenceId=str(sequence_id or ""),
                    name=str(name or "").strip() or None,
                ),
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refreshSequences()
        return True

    @Slot(str, result=bool)
    def deleteSequence(self, sequence_id: str) -> bool:
        if self._sem_projeto():
            return False
        try:
            self._suite.delete_sequence(
                self._current_project_id, str(sequence_id or ""), self._revision()
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refreshSequences()
        return True

    @Slot(int, int, float, str, result=bool)
    def updateSequenceSettings(
        self, width: int, height: int, fps: float, color_space: str = ""
    ) -> bool:
        if self._sem_projeto():
            return False
        if not self._active_sequence_id:
            self.errorOccurred.emit("Nenhuma sequencia ativa.")
            return False
        try:
            self._suite.update_sequence_settings(
                self._current_project_id,
                SequenceSettings(
                    expectedRevision=self._revision(),
                    sequenceId=self._active_sequence_id,
                    width=int(width) if int(width) > 0 else None,
                    height=int(height) if int(height) > 0 else None,
                    fps=float(fps) if float(fps) > 0 else None,
                    colorSpace=str(color_space or "").strip() or None,
                ),
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refreshSequences()
        self.currentProjectChanged.emit()
        return True

    # -- recentes (FASE 3) ----------------------------------------------
    def _get_recents(self) -> list[dict]:
        return self._recents

    recentProjects = Property("QVariantList", _get_recents, notify=recentsChanged)

    @Slot()
    def refreshRecents(self) -> None:
        try:
            from app.recents import load_recents

            self._recents = load_recents(self._suite.root, self._suite.projects_root)
        except Exception:
            self._recents = []
        self.recentsChanged.emit()

    def _record_recent(self, project: dict) -> None:
        try:
            from app.recents import record_recent

            self._recents = record_recent(
                self._suite.root,
                self._suite.projects_root,
                str(project.get("projectId") or ""),
                str(project.get("name") or ""),
            )
        except Exception:
            pass
        self.recentsChanged.emit()
