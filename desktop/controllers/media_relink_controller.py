"""Religação de um asset fora da thread GUI, com publicação por sinais Qt."""
from __future__ import annotations

from pathlib import Path
import threading

from PySide6.QtCore import QObject, Property, Signal, Slot, Qt

from desktop.local_paths import local_path
from editor_core.common import AssetRelink, EditorSuiteError


class MediaRelinkController(QObject):
    changed = Signal()
    finished = Signal(str, str, list, str)  # projeto, asset, caminhos anteriores, caminho novo
    errorOccurred = Signal(str)
    _progressReady = Signal(int, str)
    _resultReady = Signal(dict)

    def __init__(self, media):
        super().__init__(media)
        self._media = media
        self._suite = media._suite
        self._busy, self._progress, self._message = False, 0, ''
        self._thread = None
        self._cancel_event = None
        self._closed = False
        self._progressReady.connect(self._show_progress,Qt.QueuedConnection)
        self._resultReady.connect(self._finish,Qt.QueuedConnection)

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @Property(int, notify=changed)
    def progress(self):
        return self._progress

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Slot(str, str, result=bool)
    def start(self, asset_id, url):
        if self._closed:
            return False
        with self._media._import_guard:
            if self._busy or self._media._active_import_cancel is not None:
                self.errorOccurred.emit('Aguarde a importação ou religação em andamento.')
                return False
            pid = self._media.projectId
            try:
                if not pid:
                    raise ValueError('Abra um projeto antes de religar a mídia.')
                source = local_path(url)
                if not source or not Path(source).is_file():
                    raise ValueError('Escolha um arquivo local existente para religar a mídia.')
                project = self._suite.get_project(pid)
                asset = self._suite._asset(project, str(asset_id))
                directory = self._suite._project_dir(pid)
                old_paths = [str(directory / str(asset[key]))
                    for key in ('relativePath', 'proxyPath') if asset.get(key)]
                event = threading.Event()
                self._cancel_event = event
                self._busy, self._progress = True, 0
                self._message = 'Preparando religação…'
                self._thread = threading.Thread(target=self._work,
                    args=(pid, str(asset_id), source, old_paths, event),
                    name='pvs-media-relink', daemon=True)
            except Exception as exc:
                self.errorOccurred.emit(f'Religação: {exc}'[:300])
                return False
        self.changed.emit()
        self._media.tasks.cancel()
        self._thread.start()
        return True

    def _work(self, pid, asset_id, source, old_paths, event):
        result = {'pid':pid, 'asset_id':asset_id, 'old_paths':old_paths}
        try:
            # Cache iniciado antes do clique pode salvar seus derivados. Espere
            # no worker antes de obter a revisão; Qt e cancelamento seguem livres.
            while True:
                with self._media._backfill_guard:
                    pending = pid in self._media._backfill_pending
                tasks=self._media.tasks
                pending=pending or (tasks.active and tasks._context and tasks._context['pid']==pid)
                if not pending:
                    break
                if event.wait(.05):
                    raise EditorSuiteError('MEDIA_RELINK_CANCELED', 'Religação cancelada.', 409)
            revision = self._suite.get_project(pid)['revision']
            def progress(copied, total):
                if self._closed:
                    return
                percent = int(copied * 100 / total) if total else 100
                self._progressReady.emit(min(90, int(percent*.9)),
                    'Validando arquivo…' if copied >= total else f'Copiando arquivo: {percent}%')
            asset = self._suite.relink_media(pid, asset_id,
                AssetRelink(expectedRevision=revision, path=source),
                cancel_event=event, progress_callback=progress)
            result['new_path'] = str(self._suite._project_dir(pid) / asset['relativePath'])
        except Exception as exc:
            result.update(code=getattr(exc, 'code', 'ERRO'), error=str(exc))
        if not self._closed:
            self._resultReady.emit(result)

    @Slot(int, str)
    def _show_progress(self, percent, message):
        if self._closed or not self._busy:
            return
        self._progress = percent
        if self._cancel_event is None or not self._cancel_event.is_set():
            self._message = message
        self.changed.emit()

    @Slot(dict)
    def _finish(self, result):
        if self._closed:
            return
        with self._media._import_guard:
            self._busy = False
            self._cancel_event = None
        code = result.get('code')
        if code:
            self._message = ('Religação cancelada. A mídia atual foi mantida.'
                if code == 'MEDIA_RELINK_CANCELED' else f'Religação [{code}]: {result["error"]}'[:300])
            if code != 'MEDIA_RELINK_CANCELED':
                self.errorOccurred.emit(self._message)
        else:
            self._progress = 100
            self._message = 'Mídia religada. Cortes e efeitos preservados.'
            pid, aid = result['pid'], result['asset_id']
            with self._media._backfill_guard:
                self._media._backfill_attempted.discard((pid, aid))
            if self._media.projectId == pid:
                self._media.refresh()
            self.finished.emit(pid, aid, result['old_paths'], result['new_path'])
        self.changed.emit()

    @Slot(result=bool)
    def cancel(self):
        event = self._cancel_event
        if event is None or event.is_set():
            return False
        event.set()
        self._message = 'Cancelando religação…'
        self.changed.emit()
        return True

    @Slot()
    def shutdown(self):
        self._closed = True
        if self._cancel_event is not None:
            self._cancel_event.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)
        if self._thread is None or not self._thread.is_alive():
            self._busy=False;self._cancel_event=None
