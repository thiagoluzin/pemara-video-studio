"""Virtual folders, search and favorites over the existing media registry."""
from __future__ import annotations

import unicodedata

from PySide6.QtCore import QObject, Property, Signal, Slot


def _search_text(value: object) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').casefold())
                   if not unicodedata.combining(c))


class MediaLibraryController(QObject):
    changed = Signal()
    projectEdited = Signal(str)

    def __init__(self, media) -> None:
        super().__init__(media)
        self._media = media
        self._query = ''
        self._sort = 'import'
        self._bin = '*'
        self._favorites = False
        self._bins = []
        self._visible = []
        self._revision = 0
        media.assetsChanged.connect(self.refresh)
        media.projectChanged.connect(self._reset)

    def _reset(self) -> None:
        self._query, self._sort, self._bin, self._favorites = '', 'import', '*', False
        self._bins, self._visible, self._revision = [], [], 0
        self.changed.emit()

    def _filter(self) -> None:
        term = _search_text(self._query.strip())
        result = []
        for asset in self._media.assets:
            if self._bin != '*' and str(asset.get('binId') or '') != self._bin:
                continue
            if self._favorites and not asset.get('favorite'):
                continue
            haystack = ' '.join([str(asset.get('name') or ''), str(asset.get('label') or ''),
                                 str(asset.get('description') or ''),
                                 ' '.join(str(t) for t in asset.get('tags') or [])])
            if term and term not in _search_text(haystack):
                continue
            result.append(asset)
        if self._sort == 'name':
            result.sort(key=lambda asset: (_search_text(asset.get('name')), asset['assetId']))
        elif self._sort == 'duration':
            result.sort(key=lambda asset: (-float(asset.get('duration') or 0),
                                           _search_text(asset.get('name')), asset['assetId']))
        elif self._sort == 'kind':
            result.sort(key=lambda asset: (str(asset.get('kind') or ''),
                                           _search_text(asset.get('name')), asset['assetId']))
        self._visible = result
        self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        self._bins, self._revision = [], 0
        pid = self._media.projectId
        if pid:
            try:
                reader = getattr(self._media._suite, 'list_bins', None)
                if callable(reader):
                    self._bins = reader(pid)['bins']
                self._revision = int(self._media._suite.get_project(pid).get('revision') or 0)
            except Exception as exc:
                self._media.errorOccurred.emit(f'Biblioteca: {str(exc)[:250]}')
        if self._bin not in {'*', '', *(str(item['binId']) for item in self._bins)}:
            self._bin = '*'
        self._filter()

    def _set_query(self, value: str) -> None:
        value = str(value or '')
        if value != self._query:
            self._query = value
            self._filter()

    def _set_sort(self, value: str) -> None:
        if value in {'import', 'name', 'duration', 'kind'} and value != self._sort:
            self._sort = value
            self._filter()

    def _set_bin(self, value: str) -> None:
        if value in {'*', '', *(str(item['binId']) for item in self._bins)} and value != self._bin:
            self._bin = value
            self._filter()

    def _set_favorites(self, value: bool) -> None:
        if bool(value) != self._favorites:
            self._favorites = bool(value)
            self._filter()

    query = Property(str, lambda self: self._query, _set_query, notify=changed)
    sort = Property(str, lambda self: self._sort, _set_sort, notify=changed)
    currentBin = Property(str, lambda self: self._bin, _set_bin, notify=changed)
    favoritesOnly = Property(bool, lambda self: self._favorites, _set_favorites, notify=changed)
    bins = Property('QVariantList', lambda self: self._bins, notify=changed)
    visibleAssets = Property('QVariantList', lambda self: self._visible, notify=changed)
    revision = Property(int, lambda self: self._revision, notify=changed)

    def _guard(self, project_id: str) -> None:
        if not project_id or project_id != self._media.projectId:
            raise ValueError('O projeto mudou. Abra a organização novamente.')
        if self._media._active_import_cancel is not None or self._media.relink.busy:
            raise ValueError('Aguarde a importação ou religação antes de organizar a mídia.')

    def _metadata(self, asset_id: str, **fields) -> bool:
        from editor_core.edit_commands import EditCommandManager, SetAssetOrganizationCommand
        from copilot.task_groups import get_history
        try:
            pid = self._media.projectId
            self._guard(pid)
            label = 'Alterar favorito' if 'favorite' in fields else 'Mover mídia para pasta'
            commands = EditCommandManager(self._media._suite, get_history(self._media._suite))
            commands.execute(pid, SetAssetOrganizationCommand(asset_id=asset_id, fields=fields, label=label))
            self._media.refresh()
            self.projectEdited.emit(pid)
            return True
        except Exception as exc:
            self._media.errorOccurred.emit(f'Organização [{getattr(exc, "code", "ERRO")}]: {str(exc)[:250]}')
            return False

    @Slot(str, bool, result=bool)
    def setFavorite(self, asset_id: str, value: bool) -> bool:
        return self._metadata(asset_id, favorite=bool(value))

    @Slot(str, str, result=bool)
    def moveToBin(self, asset_id: str, bin_id: str) -> bool:
        return self._metadata(asset_id, binId=str(bin_id))

    @Slot(str, str, str, str, int, result=bool)
    def changeBin(self, action: str, bin_id: str, name: str, project_id: str, expected_revision: int) -> bool:
        from editor_core.edit_commands import ChangeBinCommand, EditCommandManager
        from copilot.task_groups import get_history
        try:
            self._guard(project_id)
            labels = {'create': 'Criar pasta', 'rename': 'Renomear pasta', 'delete': 'Excluir pasta'}
            if action not in labels:
                raise ValueError('Operação de pasta inválida.')
            commands = EditCommandManager(self._media._suite, get_history(self._media._suite))
            commands.execute(project_id, ChangeBinCommand(action=action, bin_id=bin_id, name=name,
                                                          label=labels[action]), revision=expected_revision)
            self._media.refresh()
            self.projectEdited.emit(project_id)
            return True
        except Exception as exc:
            self._media.errorOccurred.emit(f'Pastas [{getattr(exc, "code", "ERRO")}]: {str(exc)[:250]}')
            return False
