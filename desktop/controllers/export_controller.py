"""ExportController — exportacao MP4 via pipeline existente (Fase 5, secao 96).

Primeiro grande checkpoint do plano (secao 97): timeline desktop
-> MP4 usando `start_render`/`get_job`/`cancel_job` do `RenderMixin`.
O core ja roda o FFmpeg em worker thread; aqui so ha polling leve
(QTimer) e traducao de estado para o QML. Nenhum filtergraph no Qt
(secao 78): o QML escolhe opcoes, o RenderEngine monta o comando.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from editor_core.common import _export_compression  # noqa: PLC2701
from editor_core.export_size import video_budget_kbps
from desktop.polling import poll_interval
from desktop.local_paths import local_path
from editor_suite import RenderCreate

TERMINAL_STATES = {"completed", "failed", "canceled", "interrupted"}


class ExportController(QObject):
    """Ponte QML <-> RenderMixin para o dialogo de exportacao."""

    projectChanged = Signal()
    exportStateChanged = Signal()
    exportProgress = Signal()  # progress/message mudaram
    captionOptionsChanged = Signal()  # itens 125/126
    regionChanged = Signal()  # item 364: regiao In/Out
    deliveryPresetChanged = Signal()
    planChanged = Signal()
    encoderStatusChanged = Signal()
    exportStarted = Signal(str)  # jobId
    exportFinished = Signal(str)  # outputPath
    exportFailed = Signal(str)
    errorOccurred = Signal(str)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._state = "idle"  # idle | working | done | failed
        self._job_id = ""
        self._progress = 0
        self._message = ""
        self._output_path = ""
        # Itens 125/126: queima da legenda e sidecar.
        self._burn_captions = True
        self._caption_sidecar = ""
        # Item 364: exportar so a regiao In/Out marcada na timeline.
        self._region_only = False
        self._selection_only = False
        self._timeline = None
        self._region: dict = {}
        self._tvbox_mode = False
        self._smart_rendering = False
        self._include_audio = True
        self._audio_channels = 0
        self._plan_revision = 0
        self._last_spec = None
        self._last_project_id = ''
        self._last_error_code = ''
        self._encoder_status = dict(available=False,state='unknown',reason='')
        self._encoder_timer = QTimer(self)
        self._encoder_timer.setInterval(100)
        self._encoder_timer.timeout.connect(self._refresh_encoder_status)
        self._poller = QTimer(self)
        self._poller.setInterval(poll_interval(500))
        self._poller.timeout.connect(self._poll)
        for signal in (self.deliveryPresetChanged,self.captionOptionsChanged,self.regionChanged,self.projectChanged):signal.connect(self._touch_plan)

    def _touch_plan(self) -> None:
        self._plan_revision+=1
        self.planChanged.emit()

    planRevision = Property(int,lambda self:self._plan_revision,notify=planChanged)
    includeAudio = Property(bool,lambda self:self._include_audio,notify=deliveryPresetChanged)
    audioChannels = Property(int,lambda self:self._audio_channels,notify=deliveryPresetChanged)

    @Slot(bool)
    def setIncludeAudio(self,value: bool) -> None:
        if self._state=='working':return
        self._include_audio=bool(value);self.deliveryPresetChanged.emit()

    @Slot(int)
    def setAudioChannels(self,value: int) -> None:
        if self._state=='working' or value not in (0,1,2):return
        self._audio_channels=value;self.deliveryPresetChanged.emit()

    canRetryWithCpu = Property(bool,lambda self:self._state=='failed' and self._last_error_code in ('NVENC_RENDER_FAILED','NVENC_UNAVAILABLE') and self._last_spec is not None and self._last_spec.encoder=='nvenc' and self._last_project_id==self._project_id,notify=exportStateChanged)
    encoderStatus = Property('QVariantMap',lambda self:dict(self._encoder_status),notify=encoderStatusChanged)

    def _refresh_encoder_status(self):
        try:status=self._suite.nvenc_status()
        except Exception:status=dict(available=False,state='unavailable',reason='Não foi possível verificar NVENC.')
        if status!=self._encoder_status:
            self._encoder_status=status;self.encoderStatusChanged.emit()
        if status.get('state')=='checking':self._encoder_timer.start()
        else:self._encoder_timer.stop()

    @Slot()
    def refreshEncoderAvailability(self):
        if self._state=='working':return
        self._suite.nvenc_status(refresh=True)
        self._refresh_encoder_status()

    # -- projeto ------------------------------------------------------
    def _get_tvbox_mode(self) -> bool:
        return self._tvbox_mode

    @Slot(bool)
    def setTvBoxMode(self, value: bool) -> None:
        if self._state == "working":
            return
        if bool(value) != self._tvbox_mode:
            self._tvbox_mode = bool(value)
            self.deliveryPresetChanged.emit()

    tvBoxMode = Property(bool, _get_tvbox_mode, notify=deliveryPresetChanged)

    smartRendering = Property(bool, lambda self:self._smart_rendering, notify=deliveryPresetChanged)

    @Slot(bool)
    def setSmartRendering(self,value: bool) -> None:
        if self._state=='working':return
        self._smart_rendering=bool(value)
        self.deliveryPresetChanged.emit()

    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            self._project_id = value
            self._selection_only = False
            self.regionChanged.emit()
            self.projectChanged.emit()
            self.exportStateChanged.emit()
            self.refreshRegion()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    # -- estado (QML liga aqui) ----------------------------------------
    def _get_state(self) -> str:
        return self._state

    def _get_progress(self) -> int:
        return self._progress

    def _get_message(self) -> str:
        return self._message

    def _get_output_path(self) -> str:
        return self._output_path

    state = Property(str, _get_state, notify=exportStateChanged)
    progress = Property(int, _get_progress, notify=exportProgress)
    message = Property(str, _get_message, notify=exportProgress)
    outputPath = Property(str, _get_output_path, notify=exportStateChanged)

    # -- itens 125/126: legendas na exportacao --------------------------
    def _get_burn_captions(self) -> bool:
        return self._burn_captions

    @Slot(bool)
    def setBurnCaptions(self, value: bool) -> None:
        value = bool(value)
        if value != self._burn_captions:
            self._burn_captions = value
            self.captionOptionsChanged.emit()

    burnCaptions = Property(bool, _get_burn_captions, notify=captionOptionsChanged)

    def _get_caption_sidecar(self) -> str:
        return self._caption_sidecar

    @Slot(str)
    def setCaptionSidecar(self, value: str) -> None:
        value = str(value or "").strip().lower()
        if value not in ("srt", "vtt", "ass", "ssa"):
            value = ""
        if value != self._caption_sidecar:
            self._caption_sidecar = value
            self.captionOptionsChanged.emit()

    captionSidecar = Property(
        str, _get_caption_sidecar, notify=captionOptionsChanged
    )

    # -- item 364: Render In/Out ---------------------------------------
    def _get_region_only(self) -> bool:
        return self._region_only

    @Slot(bool)
    def setRegionOnly(self, value: bool) -> None:
        value = bool(value)
        if value and self._selection_only:
            self._selection_only = False
            self.regionChanged.emit()
        if value != self._region_only:
            self._region_only = value
            self.regionChanged.emit()

    regionOnly = Property(bool, _get_region_only, notify=regionChanged)

    def bindTimeline(self, timeline: Any) -> None:
        self._timeline = timeline
        timeline.selectionChanged.connect(self.regionChanged.emit)
        timeline.projectChanged.connect(self.regionChanged.emit)
        timeline.timelineChanged.connect(self._touch_plan)

    def _selected_ids(self) -> list[str]:
        if self._timeline is None or self._timeline.projectId != self._project_id:
            return []
        return list(self._timeline.selectedClipIds)

    selectionCount = Property(int, lambda self: len(self._selected_ids()), notify=regionChanged)
    selectionOnly = Property(bool, lambda self: self._selection_only, notify=regionChanged)

    @Slot(bool)
    def setSelectionOnly(self, value: bool) -> None:
        if self._state == 'working':
            return
        self._selection_only = bool(value)
        if self._selection_only:
            self._region_only = False
        self.regionChanged.emit()

    def _get_region(self) -> dict:
        return dict(self._region)

    region = Property("QVariantMap", _get_region, notify=regionChanged)

    @Slot()
    def refreshRegion(self) -> None:
        """Relê `project["region"]` ({"in", "out"}) para o dialogo.

        Chamado ao trocar de projeto e ao abrir o Exportar: a regiao vive no
        core (mesma que o playhead marca com I/O), entao aqui so espelha.
        """
        regiao: dict = {}
        if self._project_id:
            try:
                bruto = self._suite.get_project(self._project_id).get("region")
            except Exception:  # noqa: BLE001
                bruto = None
            if isinstance(bruto, dict):
                for chave in ("in", "out"):
                    if bruto.get(chave) is not None:
                        regiao[chave] = float(bruto[chave])
        if regiao != self._region:
            self._region = regiao
            self.regionChanged.emit()

    @Slot(result="QVariantMap")
    def exportOptions(self) -> dict:
        """Resolucoes/FPS/containers do core + NVENC real (secao 71)."""
        try:
            options = dict(self._suite.export_options())
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}
        try:
            self._refresh_encoder_status()
            nvenc = bool(self._encoder_status.get('available'))
        except Exception:
            nvenc = False
        options["nvencAvailable"] = nvenc
        options.setdefault("compressions", [])
        # O diálogo começa na geometria da sequência, inclusive em projetos
        # verticais e com FPS fracionário ausente da lista de presets.
        settings = {}
        if self._project_id:
            try:
                settings = self._suite.get_project(self._project_id).get("settings") or {}
            except Exception as exc:
                self.errorOccurred.emit(str(exc)[:300])
        fps = float(settings.get("fps") or 30.0)
        if not math.isfinite(fps) or not 1 <= fps <= 120:
            fps = 30.0
        choices = list(options.get("fps") or [30.0])
        if fps not in choices:
            choices.append(fps)
        options["fps"] = sorted(choices)
        options["projectFps"] = fps
        width, height = settings.get("width", 0), settings.get("height", 0)
        options["projectDefaultsKey"] = f"{self._project_id}:{width}:{height}:{fps!r}"
        options["resolutions"] = [dict(item) for item in options.get("resolutions", [])]
        if width and height:
            for item in options["resolutions"]:
                if item.get("id") == "source":
                    item["label"] = f"Igual ao projeto ({width}×{height})"
        return options

    def _duracao_do_projeto(self) -> float:
        if not self._project_id:
            return 0.0
        try:
            if self._selection_only:
                return float(self._suite.selection_export_info(self._project_id,self._selected_ids())['duration'])
            return float(self._suite.get_project(self._project_id).get("duration") or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    @Slot(str, float, result="QVariantMap")
    def compressionInfo(self, compression: str, max_size_mb: float = 0.0) -> dict:
        """Estimativa do orçamento; o render recalcula pela duração final."""
        degrau = _export_compression("leve" if self._tvbox_mode else compression)
        duracao = self._duracao_do_projeto()
        if self._region_only and "in" in self._region and "out" in self._region:
            duracao = min(duracao, self._region["out"]) - self._region["in"]
        info = {
            "id": degrau["id"],
            "label": degrau["label"],
            "hint": degrau["hint"],
            "crf": int(degrau["crf"]),
            "preset": str(degrau["preset"]),
            "audioKbps": int(degrau["audioKbps"]) if self._include_audio else 0,
            "maxBitrateKbps": 0,
            "estimatedMb": 0.0,
            "duration": round(duracao, 3),
            "error": "",
        }
        if max_size_mb != 0:
            try:
                info["maxBitrateKbps"] = video_budget_kbps(max_size_mb, duracao, info["audioKbps"])
            except ValueError as exc:
                info["error"] = str(exc)
            info["estimatedMb"] = round(
                (info["maxBitrateKbps"] + info["audioKbps"]) * duracao / 8000.0, 1
            )
        return info

    # -- escrita ------------------------------------------------------
    @Slot("QVariant", result=str)
    def outputDirectoryPath(self, value: Any) -> str:
        return local_path(value)

    def _render_spec(self,resolution,container,encoder,fps,output_dir,compression,max_size_mb):
        if not self._project_id:raise ValueError('Abra um projeto antes de exportar.')
        info=self.compressionInfo(compression,float(max_size_mb or 0))
        if info.get('error'):raise ValueError(info['error'])
        selected=self._selected_ids() if self._selection_only else None
        if selected==[]:raise ValueError('Selecione os clipes da sequência antes de exportar a seleção.')
        return RenderCreate(expectedRevision=int(self._suite.get_project(self._project_id)['revision']),
            compatibilityPreset='tvbox480' if self._tvbox_mode else 'none',profile='quality',
            encoder='nvenc' if encoder=='nvenc' else 'cpu',resolution=resolution or 'source',container=container or 'mp4',fps=float(fps or 30),
            compression=str(info['id']),targetSizeMb=float(max_size_mb) if max_size_mb else None,outputDir=local_path(output_dir) or None,
            burnCaptions=self._burn_captions,captionSidecar=self._caption_sidecar or None,regionOnly=self._region_only,
            selectedClipIds=selected,smartRendering=self._smart_rendering,includeAudio=self._include_audio,audioChannels=self._audio_channels or None)

    @Slot(str,str,str,float,str,str,float,result='QVariantMap')
    def exportSummary(self,resolution,container,encoder,fps,output_dir,compression,max_size_mb):
        try:
            spec=self._render_spec(resolution,container,encoder,fps,output_dir,compression,max_size_mb)
            plan=self._suite.describe_render(self._project_id,spec)
            plan['summary']=self._format_plan(plan)
            return plan
        except Exception as exc:return dict(ok=False,summary=str(exc)[:300])

    @staticmethod
    def _format_plan(plan):
        audio=plan['audio'];caption=plan['captions']
        audio_text=(f"AAC {audio['bitrateKbps']} kb/s · 48 kHz · "+('mono' if audio['channels']==1 else 'estéreo' if audio['channels']==2 else 'canais conforme mixagem')+' (se houver fontes)') if audio['included'] else 'sem áudio'
        caption_text=('queimada' if caption['burned'] else 'sem queima')+(f" + {caption['sidecar'].upper()} separado" if caption['sidecar'] else ' · sem arquivo separado')
        names=('\nSelecionados: '+', '.join(plan['selectionLabels'][:5])+('…' if len(plan['selectionLabels'])>5 else '')) if plan.get('selectionLabels') else ''
        return f"{plan['scope']} · {plan['duration']:.3f} s{names}\n{plan['width']}×{plan['height']} ({plan['aspect']}) · {plan['fps']:g} FPS · {plan['container'].upper()} / H.264 / {plan['encoder'].upper()}\nÁudio: {audio_text}\nLegenda: {caption_text}"

    def _retry_summary(self):
        if not self.canRetryWithCpu:return ''
        try:
            spec=self._last_spec.model_copy(update={'encoder':'cpu'})
            return self._format_plan(self._suite.describe_render(self._last_project_id,spec))
        except Exception:return 'A timeline mudou. Revise as opções e exporte novamente.'

    retrySummary = Property(str,_retry_summary,notify=exportStateChanged)

    @Slot(str, str, str, float, str, result=bool)
    @Slot(str, str, str, float, str, str, float, result=bool)
    def startExport(
        self,
        resolution: str,
        container: str,
        encoder: str,
        fps: float,
        output_dir: str,
        compression: str = "original",
        max_size_mb: float = 0.0,
    ) -> bool:
        """Enfileira o render e inicia o polling. Revisao sempre fresca."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes de exportar.")
            return False
        if self._state == "working":
            self.errorOccurred.emit("Ja ha uma exportacao em andamento.")
            return False
        if encoder == "nvenc":
            try:
                nvenc = bool(self._suite.nvenc_status().get('available'))
            except Exception:
                nvenc = False
            if not nvenc:
                self.errorOccurred.emit("NVENC indisponivel; use CPU.")
                return False
        info = self.compressionInfo(compression, float(max_size_mb or 0.0))
        if info.get("error"):
            self.errorOccurred.emit(str(info["error"])[:300])
            return False
        try:
            spec=self._render_spec(resolution,container,encoder,fps,output_dir,compression,max_size_mb)
            self._suite.describe_render(self._project_id,spec)
            job = self._suite.start_render(self._project_id,spec)
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            detail = str(exc)
            if "validation error" in detail:
                # Pydantic cru nao e mensagem de UI: as opcoes validas vêm
                # de exportOptions(); isto so dispara em uso programatico.
                detail = "Opcoes de exportacao invalidas."
            self.errorOccurred.emit(f"Exportar [{code}]: {detail}"[:300])
            return False
        self._last_spec=spec
        self._last_project_id=self._project_id
        self._accept_job(job)
        return True

    def _accept_job(self,job):
        self._last_error_code = ''
        self._job_id = str(job.get("jobId", ""))
        self._progress, self._message, self._output_path = 0, "Na fila.", ""
        self._set_state("working")
        self.exportProgress.emit()
        self.exportStarted.emit(self._job_id)
        self._poller.start()

    @Slot(result=bool)
    def retryWithCpu(self) -> bool:
        if not self.canRetryWithCpu:return False
        try:
            if self._project_id!=self._last_project_id or self._suite.get_project(self._project_id)['revision']!=self._last_spec.expectedRevision:
                raise ValueError('A timeline mudou. Revise as opções e exporte novamente.')
            spec=self._last_spec.model_copy(update={'encoder':'cpu'})
            job=self._suite.start_render(self._project_id,spec)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        self._last_spec=spec
        self._accept_job(job)
        return True

    @Slot(result=bool)
    def cancelExport(self) -> bool:
        if self._state != "working" or not self._job_id:
            return False
        try:
            self._suite.cancel_job(self._job_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        return True

    @Slot(result=bool)
    def openOutput(self) -> bool:
        """Abre o MP4 no player do SO (via `open_path` do core)."""
        if not self._output_path:
            self.errorOccurred.emit("Nenhum arquivo exportado ainda.")
            return False
        try:
            self._suite.open_path(self._output_path, False)
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result=bool)
    def revealOutput(self) -> bool:
        """Mostra o MP4 no Explorer (reveal)."""
        if not self._output_path:
            self.errorOccurred.emit("Nenhum arquivo exportado ainda.")
            return False
        try:
            self._suite.open_path(self._output_path, True)
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    # -- polling -------------------------------------------------------
    def _set_state(self, value: str) -> None:
        if value != self._state:
            self._state = value
            self.exportStateChanged.emit()

    def _poll(self) -> None:
        if not self._job_id:
            self._poller.stop()
            return
        try:
            job = self._suite.get_job(self._job_id)
        except Exception as exc:
            self._poller.stop()
            self._set_state("failed")
            self.exportFailed.emit(str(exc)[:300])
            return
        progress = int(job.get("progress") or 0)
        message = str(job.get("message") or "")
        if (progress, message) != (self._progress, self._message):
            self._progress, self._message = progress, message
            self.exportProgress.emit()
        status = str(job.get("status") or "")
        if status not in TERMINAL_STATES:
            return
        self._poller.stop()
        if status == "completed":
            export = (job.get("result") or {}).get("export") or {}
            self._output_path = str(export.get("absolutePath") or "")
            # Recording the export advances project metadata/revision. Refresh
            # only its current owner before opening another captured edit.
            if self._timeline is not None and str(job.get('projectId') or '')==self._timeline.projectId:
                self._timeline.refresh()
            self._set_state("done")
            self.exportFinished.emit(self._output_path)
        elif status == "canceled":
            self._message = "Exportacao cancelada."
            self.exportProgress.emit()
            self._set_state("idle")
        else:
            error = job.get("error") or {}
            self._last_error_code = str(error.get('code') or '')
            self._set_state("failed")
            message = str(error.get("message") or message or status)[:300]
            details=str(error.get('details') or '').strip()
            if details:message+='\n'+details[-700:]
            try:
                from app.logging_setup import get_logger

                get_logger("render").error("export %s falhou: %s\n%s", self._job_id, message, error.get("details") or "")
            except Exception:
                pass
            self.exportFailed.emit(message)
