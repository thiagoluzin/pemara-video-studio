"""MediaController — Media Bin via chamada direta ao nucleo (Fase 2, secao 91).

Regra (secao 120): QML chama slots aqui; a logica de copia, sondagem
ffprobe e validacao mora no `AssetsMixin` (`add_local_file` /
`remove_asset`). Este controller so traduz URLs do Qt em caminhos e
emite signals.

Regra (secao 69): import e IO pesado — nunca na thread do Qt. `importFiles`
dispara worker thread e avisa via `importStarted`/`importFinished`;
`importFilesBlocking` existe so para testes deterministas.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot, Qt
from PySide6.QtGui import QDesktopServices

from desktop.local_paths import local_path
from desktop.polling import poll_interval
from editor_core.audio_streams import media_source_key


class MediaController(QObject):
    """Ponte QML <-> EditorSuite para o painel de midia."""

    projectChanged = Signal()
    assetsChanged = Signal()
    assetRemoved = Signal(str, str)
    errorOccurred = Signal(str)
    importStarted = Signal(int)
    importFinished = Signal(int, int)  # imported, failed
    importProgress = Signal(str, int, str)  # filename, percent, phase
    importCancelRequested = Signal()
    importCancelled = Signal()
    _importEvent = Signal(object)
    proxyStarted = Signal()
    proxyFinished = Signal(bool)  # ok
    proxySettingsChanged = Signal()
    previewCachesRestored = Signal()
    tvBoxConversionChanged = Signal()

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._closing=False;self._import_thread=None
        from desktop.controllers.source_transport_controller import SourceTransportController
        self._source_transport = SourceTransportController(self)
        self._project_id = ""
        self._assets: list[dict] = []
        self._proxy_settings: dict = {
            "proxyEnabled": True,
            "autoProxy": "off",
            "proxyPreset": "720p",
        }
        self._backfill_guard = threading.Lock()
        self._backfill_pending: set[str] = set()
        self._backfill_attempted: set[tuple[str, str]] = set()
        self._import_guard = threading.Lock()
        self._active_import_cancel: threading.Event | None = None
        self._importEvent.connect(self._receive_import_event,Qt.QueuedConnection)
        from desktop.controllers.media_relink_controller import MediaRelinkController
        self._relink = MediaRelinkController(self)
        self._relink.errorOccurred.connect(self.errorOccurred)
        from desktop.controllers.media_tasks_controller import MediaTasksController
        self._tasks=MediaTasksController(self)
        from desktop.controllers.media_library_controller import MediaLibraryController
        self._library = MediaLibraryController(self)
        from desktop.controllers.content_search_controller import ContentSearchController
        self._content_search = ContentSearchController(self)
        self._tvbox_job_id = ""
        self._tvbox_active = False
        self._tvbox_progress = 0
        self._tvbox_message = ""
        self._tvbox_status = ""
        self._tvbox_folder = ""
        self._tvbox_outputs: list[dict] = []
        self._tvbox_poller = QTimer(self)
        self._tvbox_poller.setInterval(poll_interval(750))
        self._tvbox_poller.timeout.connect(self._poll_tvbox_conversion)
        self.previewCachesRestored.connect(self.refresh)

    @Property(QObject,constant=True)
    def tasks(self):return self._tasks

    # -- fila de conversao TV Box -------------------------------------
    @Property(QObject, constant=True)
    def sourceTransport(self):
        return self._source_transport

    @Property(QObject, constant=True)
    def relink(self):
        return self._relink

    @Property(QObject, constant=True)
    def library(self):
        return self._library

    @Property(QObject, constant=True)
    def contentSearch(self):
        return self._content_search

    def _get_tvbox_active(self) -> bool:
        return self._tvbox_active

    def _get_tvbox_progress(self) -> int:
        return self._tvbox_progress

    def _get_tvbox_message(self) -> str:
        return self._tvbox_message

    def _get_tvbox_folder(self) -> str:
        return self._tvbox_folder

    def _get_tvbox_outputs(self) -> list[dict]:
        return list(self._tvbox_outputs)

    tvBoxConversionActive = Property(bool, _get_tvbox_active, notify=tvBoxConversionChanged)
    tvBoxConversionProgress = Property(int, _get_tvbox_progress, notify=tvBoxConversionChanged)
    tvBoxConversionMessage = Property(str, _get_tvbox_message, notify=tvBoxConversionChanged)
    tvBoxConversionFolder = Property(str, _get_tvbox_folder, notify=tvBoxConversionChanged)
    tvBoxConversionOutputs = Property("QVariantList", _get_tvbox_outputs, notify=tvBoxConversionChanged)

    @Slot(list, str, result=bool)
    def startTvBoxConversionQueue(self, asset_ids: list, output_dir: str) -> bool:
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes de converter vídeos.")
            return False
        if self._tvbox_active:
            self.errorOccurred.emit("A fila TV Box já está em andamento.")
            return False
        try:
            job = self._suite.start_tvbox_conversion_queue(
                self._project_id,
                [str(asset_id) for asset_id in (asset_ids or [])],
                str(output_dir or ""),
            )
            self._tvbox_job_id = str(job.get("jobId") or "")
            if not self._tvbox_job_id:
                raise RuntimeError("O núcleo não retornou o identificador da fila.")
            self._apply_tvbox_job(job)
            self._tvbox_poller.start()
            return True
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            self.errorOccurred.emit(f"Fila TV Box [{code}]: {str(exc)[:250]}")
            return False

    @Slot(result=bool)
    def cancelTvBoxConversionQueue(self) -> bool:
        if not self._tvbox_active or not self._tvbox_job_id:
            return False
        try:
            self._suite.cancel_job(self._tvbox_job_id)
            self._poll_tvbox_conversion()
            return True
        except Exception as exc:
            self.errorOccurred.emit(f"Não foi possível cancelar a fila: {str(exc)[:200]}")
            return False

    @Slot(result=bool)
    def openTvBoxOutputFolder(self) -> bool:
        if not self._tvbox_folder:
            return False
        try:
            return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(self._tvbox_folder)))
        except Exception as exc:
            self.errorOccurred.emit(f"Não foi possível abrir a pasta: {str(exc)[:200]}")
            return False

    def _apply_tvbox_job(self, job: dict) -> None:
        status = str(job.get("status") or "")
        self._tvbox_status = status
        self._tvbox_active = status in {"queued", "running", "canceling"}
        self._tvbox_progress = max(0, min(100, int(job.get("progress") or 0)))
        self._tvbox_message = str(job.get("message") or "")
        self._tvbox_folder = str(job.get("outputDir") or self._tvbox_folder)
        self._tvbox_outputs = list(job.get("conversionOutputs") or [])
        self.tvBoxConversionChanged.emit()

    @Slot()
    def _poll_tvbox_conversion(self) -> None:
        if not self._tvbox_job_id:
            self._tvbox_poller.stop()
            return
        try:
            job = self._suite.get_job(self._tvbox_job_id)
        except Exception as exc:
            self._tvbox_poller.stop()
            self._tvbox_active = False
            self._tvbox_status = "failed"
            self._tvbox_message = f"Não foi possível ler o estado da fila: {str(exc)[:180]}"
            self.tvBoxConversionChanged.emit()
            return
        self._apply_tvbox_job(job)
        if not self._tvbox_active:
            self._tvbox_poller.stop()

    # -- projeto ------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            self.cancelImport()
            self._tasks.cancel()
            self._project_id = value
            with self._backfill_guard:
                self._backfill_attempted = {
                    item for item in self._backfill_attempted if item[0] != value
                }
            self.projectChanged.emit()
            self.refresh()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    @Slot(bool, result="QVariantMap")
    def runQualityCheck(self, deep: bool = False) -> dict:
        """Item 351: roda o painel de QC antes de exportar."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return {}
        try:
            return self._suite.run_quality_check(
                self._project_id, deep=bool(deep)
            )
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            self.errorOccurred.emit(f"QC [{code}]: {exc}"[:300])
            return {}

    # -- leitura ------------------------------------------------------
    def _snapshot(self) -> list[dict]:
        if not self._project_id:
            return []
        project = self._suite.get_project(self._project_id)
        proxies=self._suite.proxy_inventory(self._project_id) if any(a.get('proxyPath') for a in project.get('assets',[])) else {}
        offline_reader = getattr(self._suite, "offline_media", None)
        offline = {item["assetId"] for item in offline_reader(self._project_id)["items"]} if callable(offline_reader) else set()
        return [
            {
                "assetId": item.get("assetId", ""),
                "name": item.get("name", ""),
                "kind": item.get("kind", ""),
                "duration": item.get("duration", 0.0),
                "width": item.get("width", 0),
                "height": item.get("height", 0),
                "fps": item.get("fps", 0),
                "hasAudio": bool(item.get("hasAudio")),
                "audioStreams": list(item.get("audioStreams") or []),
                "offline": item.get("assetId") in offline,
                "size": item.get("size", 0),
                "url": item.get("url", ""),
                "hasProxy": bool(proxies.get(item['assetId'],{}).get('available')),
                "proxyState": proxies.get(item['assetId'],{}).get('state','none'),
                "proxyPreset": proxies.get(item['assetId'],{}).get('preset',''),
                "sourceAssetId": str(item.get("sourceAssetId") or ""),
                "sourceAudioStream": item.get("sourceAudioStream"),
                "sourceMediaKey": item.get("sourceMediaKey"),
                "mediaGeneration": str(item.get("mediaGeneration") or ''),
                "mediaKey": media_source_key(item),
                "thumbUrl": self._thumb_url(item),
                "binId": str(item.get("binId") or ""),
                "favorite": bool(item.get("favorite", False)),
                "label": str(item.get("label") or "none"),
                "description": str(item.get("description") or ""),
                "tags": list(item.get("tags") or []),
            }
            for item in project.get("assets", [])
        ]

    def _thumb_url(self, item: dict) -> str:
        rel = str(item.get("thumbPath") or "")
        if not rel:
            return ""
        try:
            path = self._suite.asset_preview_file(
                self._project_id, item.get("assetId", ""), "thumb"
            )
        except Exception:
            return ""
        return path.as_uri() if path is not None else ""

    def _get_assets(self) -> list[dict]:
        return self._assets

    assets = Property("QVariantList", _get_assets, notify=assetsChanged)

    @Slot()
    def refresh(self) -> None:
        try:
            self._assets = self._snapshot()
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            self._assets = []
        self.assetsChanged.emit()
        self._schedule_preview_backfill()
        try:
            if self._project_id:
                fresh = self._suite.get_proxy_settings(self._project_id)
                if fresh != self._proxy_settings:
                    self._proxy_settings = fresh
                    self.proxySettingsChanged.emit()
        except Exception:
            pass

    def _schedule_preview_backfill(self) -> None:
        """Regenerates evicted thumbnails/waveforms off the Qt thread."""
        project_id = self._project_id
        if (self._closing or self._tasks.active or self._active_import_cancel is not None or self._relink.busy or not project_id or not callable(getattr(self._suite, "asset_preview_file", None))
                or not callable(getattr(self._suite, "ensure_asset_previews", None))):
            return
        try:
            project = self._suite.get_project(project_id)
            missing = []
            for item in project.get("assets", []):
                asset_id = str(item.get("assetId") or "")
                if not asset_id:
                    continue
                needs_thumb = (item.get("kind") in {"video", "image"}
                               and self._suite.asset_preview_file(project_id, asset_id, "thumb") is None)
                needs_wave = (bool(item.get("hasAudio") or item.get("wavePath"))
                              and self._suite.asset_preview_file(project_id, asset_id, "wave") is None)
                if needs_thumb or needs_wave:
                    missing.append(asset_id)
        except Exception:
            return
        with self._backfill_guard:
            if project_id in self._backfill_pending:
                return
            asset_ids = [asset_id for asset_id in dict.fromkeys(missing)
                         if (project_id, asset_id) not in self._backfill_attempted]
            if not asset_ids:
                return
            self._backfill_attempted.update((project_id, asset_id) for asset_id in asset_ids)
            self._backfill_pending.add(project_id)

        if not self._tasks.startBatch(asset_ids):
            with self._backfill_guard:self._backfill_pending.discard(project_id)

    def _get_proxy_settings(self) -> dict:
        return dict(self._proxy_settings)

    proxySettings = Property(
        "QVariantMap", _get_proxy_settings, notify=proxySettingsChanged
    )

    # -- escrita ------------------------------------------------------
    def importFilesBlocking(
        self,
        paths: list[str],
        *,
        cancel_event: threading.Event | None = None,
    ) -> dict:
        """Import sincrono (testes). O QML usa `importFiles` (thread)."""
        project_id=self._project_id
        result=self._import_batch(project_id,paths,cancel_event,self.importProgress.emit)
        if self._project_id==project_id:self.refresh()
        return result

    def _import_batch(self,project_id,paths,cancel_event,progress):
        # IO worker owns an immutable project ID; it never mutates Qt properties.
        imported, failed = 0, []
        cancelled = False
        for raw in paths:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            local = local_path(raw)
            if not local:
                continue
            try:
                name = Path(local).name
                progress(name,0,'copy')
                def report_copy_progress(completed,total,*,filename=name):
                    percent=100 if total<=0 else min(100,round(completed*100/total))
                    progress(filename,percent,'copy')
                asset=self._suite.add_local_file(project_id,local,
                    progress_callback=report_copy_progress,cancel_event=cancel_event,
                    processing_progress=lambda pct,phase,filename=name:progress(filename,pct,phase))
                imported+=1
                if cancel_event is not None and cancel_event.is_set():
                    cancelled=True;break
                progress(name,100,'preview')
                try:self._suite.ensure_asset_previews(project_id,asset['assetId'],cancel_event=cancel_event,
                    progress_callback=lambda pct,phase,filename=name:progress(filename,pct,'preview'))
                except Exception:pass
            except Exception as exc:
                if getattr(exc,'code','')=='IMPORT_CANCELLED' or cancel_event is not None and cancel_event.is_set():
                    cancelled=True;break
                failed.append({'file':Path(local).name,'error':str(exc)[:200]})
        if cancel_event is not None and cancel_event.is_set():cancelled=True
        result={'imported':imported,'failed':failed}
        if cancelled:result['cancelled']=True
        return result

    @Slot(list)
    def importFiles(self, urls: list) -> None:
        """Import assincrono: copia+probe fora da thread do Qt (secao 69).

        `urls` chega do QML como `list<url>` — ou seja, objetos `QUrl`
        (`FileDialog.selectedFiles`, `DropArea.drop.urls`). A conversao
        para caminho local passa por `local_path()`; usar `str()` num
        `QUrl` no PySide6 devolve o `repr` e o import falha dizendo que o
        arquivo nao existe (ver `desktop/local_paths.py`).
        """
        if self._closing:return
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes de importar.")
            return
        escolhidos = list(urls or [])
        files = [p for p in (local_path(u) for u in escolhidos) if p]
        if not files:
            # Antes isto era um `return` mudo: o usuario escolhia o arquivo
            # e nao acontecia nada. Melhor dizer que nao deu para ler.
            if escolhidos:
                self.errorOccurred.emit(
                    "Nao consegui ler o caminho do arquivo escolhido."
                )
            return
        with self._import_guard:
            if self._active_import_cancel is not None or self._relink.busy:
                self.errorOccurred.emit("Já existe uma importação ou religação em andamento.")
                return
            cancel_event = threading.Event()
            self._active_import_cancel = cancel_event
        project_id=self._project_id
        self.importStarted.emit(len(files))
        self._import_thread=threading.Thread(
            target=self._import_worker,
            args=(project_id, files, cancel_event),
            name="pvs-media-import",
            daemon=True,
        )
        self._import_thread.start()

    @Slot(result=bool)
    def cancelImport(self) -> bool:
        with self._import_guard:
            cancel_event = self._active_import_cancel
        if cancel_event is None:
            return False
        if cancel_event.is_set():
            return False
        cancel_event.set()
        self.importCancelRequested.emit()
        return True

    def _import_worker(self,project_id,files,cancel_event):
        def progress(name,percent,phase):
            if self._closing:return
            self._importEvent.emit(('progress',project_id,cancel_event,(name,percent,phase)))
        try:result=self._import_batch(project_id,files,cancel_event,progress)
        except Exception as exc:
            result={'imported':0,'failed':[{'file':'Importação','error':str(exc)[:200]}]}
        try:self._importEvent.emit(('done',project_id,cancel_event,result))
        except RuntimeError:pass  # The owning Qt application has already closed.

    @Slot(object)
    def _receive_import_event(self,payload):
        if self._closing:return
        kind,project_id,cancel_event,result=payload
        with self._import_guard:
            if self._active_import_cancel is not cancel_event:return
            if kind=='done':self._active_import_cancel=None
        if kind=='progress':
            if self._project_id==project_id:self.importProgress.emit(*result)
            return
        # Refresh only on the owner thread, and only for the initiating project.
        if self._project_id==project_id:self.refresh()
        for item in result['failed']:self.errorOccurred.emit(f"{item['file']}: {item['error']}")
        if result.get('cancelled'):self.importCancelled.emit()
        self.importFinished.emit(result['imported'],len(result['failed']))

    @Slot(str, result="QVariantMap")
    def removalInfo(self, asset_id: str) -> dict:
        try:
            return self._suite.asset_usage(self._project_id, asset_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}

    @Slot(str, result=bool)
    @Slot(str, int, result=bool)
    def removeAsset(self, asset_id: str, expected_revision: int = 0) -> bool:
        if self._relink.busy or self._active_import_cancel is not None:
            self.errorOccurred.emit("Aguarde a importação ou religação antes de remover mídia.")
            return False
        try:
            pid = self._project_id
            from editor_core.edit_commands import EditCommandManager, RemoveAssetCommand
            from copilot.task_groups import get_history
            commands = EditCommandManager(self._suite, get_history(self._suite))
            commands.execute(pid, RemoveAssetCommand(asset_id=asset_id),
                             revision=expected_revision if expected_revision > 0 else None)
            self.refresh()
            self.assetRemoved.emit(pid, asset_id)
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(str, result=str)
    def assetPath(self, asset_id: str) -> str:
        """Caminho absoluto da copia interna (player/preview usam na Fase 5)."""
        try:
            path, _meta = self._suite.asset_path(self._project_id, asset_id)
            return str(path)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ""

    @Slot(str, result=str)
    def playablePath(self, asset_id: str) -> str:
        """Proxy 720p quando existir (edicao leve); senao o original.
        Export continua no original (secao 26 do plano)."""
        try:
            proxy, _meta = self._suite.proxy_path(self._project_id, asset_id)
            if proxy is not None:
                return str(proxy)
            path, _meta = self._suite.asset_path(self._project_id, asset_id)
            return str(path)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ""

    @Slot(str, result=bool)
    def createProxy(self, asset_id: str) -> bool:
        """Gera proxy em worker thread (FFmpeg nunca na thread do Qt).

        Preset = o configurado no projeto (proxyPreset)."""
        return self.createProxyWithPreset(
            asset_id, str(self._proxy_settings.get("proxyPreset") or "720p")
        )

    @Slot(str, result=str)
    def playableUrl(self, asset_id: str) -> str:
        path = self.playablePath(asset_id)
        return QUrl.fromLocalFile(path).toString(QUrl.FullyEncoded) if path else ''

    @Slot(str, int, result=str)
    def sourcePlayableUrl(self, asset_id: str, audio_stream: int) -> str:
        """Use proxy audio only when its selected ordinal matches the origin.

        Legacy/unknown or incompatible proxies use the original; no FFprobe in
        Qt bindings, and no silent change of language by decoder ordinal.
        """
        try:
            proxy, asset = self._suite.proxy_path(self._project_id, asset_id)
            original = asset.get("audioStreams")
            catalog = asset.get("proxyAudioStreams")
            def descriptor(stream):
                return (stream.get("language"), stream.get("title"), stream.get("channels"))
            compatible = not asset.get("hasAudio") or (
                isinstance(original, list) and isinstance(catalog, list)
                and 0 <= audio_stream < min(len(original), len(catalog))
                and descriptor(original[audio_stream]) == descriptor(catalog[audio_stream]))
            if proxy is not None and compatible:
                path = proxy
            else:
                path, _ = self._suite.asset_path(self._project_id, asset_id)
            return QUrl.fromLocalFile(str(path)).toString(QUrl.FullyEncoded)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ""

    @Slot(str, str, result=bool)
    def createProxyWithPreset(self, asset_id: str, preset: str) -> bool:
        """Gera proxy num preset explicito (540p/720p/1080p)."""
        return self._tasks.startProxy(str(asset_id or ''),str(preset or '720p'))

    @Slot()
    def shutdown(self):
        if self._closing:return
        self._closing=True;self.cancelImport();self._tasks.shutdown();self._relink.shutdown()
        if self._import_thread is not None and self._import_thread is not threading.current_thread():self._import_thread.join(timeout=3)
        self._source_transport.shutdown()

    @Slot(str, result=bool)
    def detachProxy(self, asset_id: str) -> bool:
        """Desanexa o proxy do asset (item 249)."""
        try:
            self._suite.detach_proxy(self._project_id, asset_id)
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(str, str, result=bool)
    def attachProxyFile(self, asset_id: str, url: object) -> bool:
        """Anexa um proxy pronto de fora (item 249).

        `url` chega do QML como `QUrl` (FileDialog.selectedFile): passa por
        `local_path` como o import (ver `importFiles`)."""
        try:
            local = local_path(url)
            if not local:
                raise ValueError("nao consegui ler o arquivo escolhido")
            self._suite.attach_proxy(self._project_id, str(asset_id or ""), local)
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(bool, result=bool)
    def setProxyEnabled(self, enabled: bool) -> bool:
        """Toggle [ ORIGINAL ] ↔ [ PROXY ] do projeto (item 250)."""
        return self._patch_proxy_settings({"proxyEnabled": bool(enabled)})

    @Slot(str, result=bool)
    def setAutoProxy(self, mode: str) -> bool:
        """Proxy automatico no import: off | 720p+ | 1080p+ (item 251)."""
        return self._patch_proxy_settings({"autoProxy": str(mode or "off")})

    @Slot(str, result=bool)
    def setProxyPreset(self, preset: str) -> bool:
        """Preset padrao das proximas geracoes: 540p | 720p | 1080p."""
        return self._patch_proxy_settings({"proxyPreset": str(preset or "720p")})

    def _patch_proxy_settings(self, patch: dict) -> bool:
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        try:
            project = self._suite.get_project(self._project_id)
            patch["expectedRevision"] = int(project.get("revision") or 0)
            result = self._suite.set_proxy_settings(self._project_id, patch)
            self._proxy_settings = {
                "proxyEnabled": bool(result.get("proxyEnabled", True)),
                "autoProxy": str(result.get("autoProxy", "off")),
                "proxyPreset": str(result.get("proxyPreset", "720p")),
            }
            self.proxySettingsChanged.emit()
            self.refresh()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
