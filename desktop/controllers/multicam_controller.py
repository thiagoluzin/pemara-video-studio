"""MulticamController — ponte QML <-> MulticamMixin (item 20).

Cria a fonte multicam (in/out point, timecode, marker ou audio), mantem a lista
de angulos e a grade de selecao ao vivo, acumula os cortes {angleId, start,
duration} e aplica na timeline. Nada de HTTP; fala so com a suite.
"""

from __future__ import annotations

import threading
import hashlib
import json
from copy import deepcopy
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot, Qt

from editor_suite import MulticamCreate
from editor_core.edit_commands import EditCommandManager,ApplyMulticamCommand,SetMulticamCommand
from copilot.task_groups import get_history


class MulticamController(QObject):
    """Ponte QML <-> fonte multicam, angulos e cortes."""

    projectChanged = Signal()
    sourcesChanged = Signal()
    anglesChanged = Signal()
    cutsChanged = Signal()
    activeAngleChanged = Signal()
    busyChanged = Signal()
    errorOccurred = Signal(str)
    # A timeline mudou (cortes aplicados): o Main recarrega a timeline.
    projectChangedExternally = Signal()
    settingsSaved = Signal()
    creationFinished = Signal(bool)
    _creationResult = Signal(object)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._closed=False
        self._suite = suite
        self._commands = EditCommandManager(suite,get_history(suite))
        from desktop.controllers.multicam_transport_controller import MulticamTransportController
        self._transport = MulticamTransportController(self)
        self._transport.errorOccurred.connect(self._fail)
        self._creation_thread=None;self._creation_cancel=None;self._creation_generation=0
        self._creationResult.connect(self._creation_done,Qt.QueuedConnection)
        self._sessions = {}
        self._project_id = ""
        self._sources: list[dict] = []
        self._source_id = ""
        self._angles: list[dict] = []
        self._active_angle_id = ""
        self._cuts: list[dict] = []
        self._busy = False
        self._last_error = ""
        self._queue_context='';self._draft_writable=True;self._preferred_source=''
        from desktop.controllers.multicam_recording import MulticamRecordingSession
        self._live=MulticamRecordingSession(self)
        self.cutsChanged.connect(self._save_draft)

    @Property(QObject,constant=True)
    def live(self):return self._live

    @Property(QObject, constant=True)
    def transport(self):return self._transport

    # -- projeto ------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            self._live.stop()
            self._save_draft()
            self.cancelCreation()
            self._transport.clear()
            self._sessions = {}
            self._project_id = value
            self._sources = []
            self._source_id = ""
            self._angles = []
            self._active_angle_id = ""
            self._cuts = []
            self._last_error = ""
            self._queue_context='';self._preferred_source='';self._draft_writable=True
            if value:
                try:
                    draft=self._suite.load_multicam_draft(value)
                    self._sessions=deepcopy(draft.get('sessions',{}))
                    self._preferred_source=str(draft.get('preferredSource') or '')
                except Exception as exc:
                    self._draft_writable=False;self._fail(f'Rascunho conservado sem sobrescrever: {exc}'[:300])
            self.projectChanged.emit()
            self.sourcesChanged.emit()
            self.anglesChanged.emit()
            self.cutsChanged.emit()
            self.activeAngleChanged.emit()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    # -- leitura --------------------------------------------------------
    def _get_sources(self) -> list[dict]:
        return self._sources

    def _get_source_id(self) -> str:
        return self._source_id

    def _get_angles(self) -> list[dict]:
        return self._angles

    def _get_active_angle_id(self) -> str:
        return self._active_angle_id

    def _get_cuts(self) -> list[dict]:
        return self._cuts

    def _get_busy(self) -> bool:
        return self._busy

    def _get_last_error(self) -> str:
        return self._last_error

    sources = Property("QVariantList", _get_sources, notify=sourcesChanged)
    sourceId = Property(str, _get_source_id, notify=anglesChanged)
    angles = Property("QVariantList", _get_angles, notify=anglesChanged)
    activeAngleId = Property(
        str, _get_active_angle_id, notify=activeAngleChanged
    )
    cuts = Property("QVariantList", _get_cuts, notify=cutsChanged)
    busy = Property(bool, _get_busy, notify=busyChanged)
    lastError = Property(str, _get_last_error, notify=sourcesChanged)

    @Property('QVariantMap',notify=anglesChanged)
    def currentSource(self):
        return next((dict(s) for s in self._sources if s.get('multicamId')==self._source_id),{})

    @Slot(result=int)
    def sourceRevision(self):return int(self._suite.get_project(self._project_id).get('revision') or 0)

    @Slot(str,int,'QVariantMap',result=bool)
    def saveSourceSettings(self,source_id,revision,changes):
        if source_id!=self._source_id:
            self._fail('A fonte multicam mudou. Reabra os ajustes.');return False
        try:
            self._commands.execute(self._project_id,SetMulticamCommand(source_id=source_id,changes=dict(changes)),revision=revision)
        except Exception as exc:
            self._fail(f"Ajustar multicam [{getattr(exc,'code','ERRO')}]: {exc}"[:300]);return False
        self.refresh();self._last_error='';self.settingsSaved.emit();self.projectChangedExternally.emit();return True

    # -- fontes ---------------------------------------------------------
    @Slot()
    def refresh(self) -> None:
        if not self._project_id:
            self._sources = []
            self.sourcesChanged.emit()
            return
        try:
            info = self._suite.list_multicam(self._project_id)
        except Exception as exc:
            self._fail(str(exc)[:300])
            return
        self._live.stop()
        self._sources = list(info.get("items") or [])
        self.sourcesChanged.emit()
        if self._source_id and not any(
            str(s.get("multicamId")) == self._source_id for s in self._sources
        ):
            self.selectSource("")
        elif self._source_id:
            self.selectSource(self._source_id)
        elif self._preferred_source:
            self.selectSource(self._preferred_source)

    @Slot("QVariantList", str, str, "QVariantMap", result=bool)
    def createMulticam(
        self,
        asset_ids: list,
        name: str = "",
        sync: str = "inpoint",
        sync_points: dict | None = None,
    ) -> bool:
        if not self._project_id:
            self._fail("Abra um projeto antes.")
            return False
        ids = [str(a) for a in (asset_ids or []) if str(a)]
        if len(ids) < 2:
            self._fail("Escolha ao menos dois angulos.")
            return False
        self._set_busy(True)
        try:
            revision = int(
                self._suite.get_project(self._project_id).get("revision") or 0
            )
            spec = MulticamCreate(  # type: ignore[arg-type]
                expectedRevision=revision,
                assetIds=ids,
                name=str(name or "") or None,
                sync=str(sync or "inpoint"),
                syncPoints={
                    str(k): float(v) for k, v in (sync_points or {}).items()
                }
                or None,
            )
            info = self._suite.create_multicam(self._project_id, spec)
        except Exception as exc:
            self._set_busy(False)
            code = getattr(exc, "code", "ERRO")
            self._fail(f"Criar multicam [{code}]: {exc}"[:300])
            return False
        self._set_busy(False)
        self._last_error = ""
        self.refresh()
        multicam_id = str((info.get("multicam") or {}).get("multicamId") or "")
        if multicam_id:
            self.selectSource(multicam_id)
        return True

    @Slot('QVariantList',str,str,'QVariantMap',result=bool)
    def createMulticamAsync(self,asset_ids,name,sync,points):
        if self._closed or self._busy or not self._project_id:return False
        try:
            spec=MulticamCreate(expectedRevision=self.sourceRevision(),assetIds=[str(a) for a in asset_ids],name=name or None,sync=sync,syncPoints=dict(points) or None)
        except Exception as exc:self._fail(str(exc)[:300]);return False
        self._set_busy(True);self._creation_generation+=1;generation=self._creation_generation;pid=self._project_id
        cancel=threading.Event();self._creation_cancel=cancel
        def work():
            try:result=self._suite.create_multicam(pid,spec,cancelled=cancel);error=None
            except Exception as exc:result=None;error=f"Criar multicam [{getattr(exc,'code','ERRO')}]: {exc}"[:300]
            try:self._creationResult.emit((generation,pid,result,error))
            except RuntimeError:pass
        self._creation_thread=threading.Thread(target=work,name='multicam-create',daemon=True);self._creation_thread.start();return True

    @Slot(object)
    def _creation_done(self,payload):
        generation,pid,result,error=payload
        if self._closed or generation!=self._creation_generation:return
        self._creation_cancel=None;self._set_busy(False)
        if pid!=self._project_id:return
        if error:self._fail(error);self.creationFinished.emit(False);return
        self.refresh();self.selectSource(result['multicam']['multicamId']);self._last_error=''
        self.creationFinished.emit(True);self.projectChangedExternally.emit()

    @Slot()
    def cancelCreation(self):
        if self._creation_cancel:self._creation_cancel.set()

    @Slot()
    def shutdown(self):
        if self._closed:return
        self._live.stop();self._save_draft()
        self._closed=True;self._creation_generation+=1
        self.cancelCreation()
        if self._creation_thread and self._creation_thread.is_alive():self._creation_thread.join(timeout=5)
        self._creation_cancel=None;self._set_busy(False)
        self._transport.shutdown()

    @Slot(str)
    def selectSource(self, multicam_id: str) -> None:
        alvo = str(multicam_id or "")
        if alvo and not any(
            str(s.get("multicamId")) == alvo for s in self._sources
        ):
            return
        self._live.stop()
        previous=self._source_id
        self._remember()
        remembered=self._sessions.get(alvo,{})
        self._source_id = alvo
        fonte = next(
            (s for s in self._sources if str(s.get("multicamId")) == alvo), None
        )
        self._angles = list((fonte or {}).get("angles") or [])
        chosen=str(remembered.get('angle') or '')
        self._active_angle_id = chosen if any(str(a.get('angleId'))==chosen for a in self._angles) else (
            str(self._angles[0].get("angleId") or "") if self._angles else ""
        )
        self._cuts=deepcopy(remembered.get('cuts',[]))
        self._queue_context=str(remembered.get('context') or '')
        self._preferred_source=alvo
        if previous!=alvo:self.cutsChanged.emit()
        self.anglesChanged.emit()
        self.activeAngleChanged.emit()
        self._save_draft()

    # -- angulos --------------------------------------------------------
    @Slot(str)
    def activateAngle(self, angle_id: str) -> None:
        alvo = str(angle_id or "")
        if not any(str(a.get("angleId")) == alvo for a in self._angles):
            return
        if alvo != self._active_angle_id:
            if self._live.active:self._live.changeAngle(alvo);return
            self._active_angle_id = alvo
            self.activeAngleChanged.emit()

    @Slot(int)
    def activateAngleIndex(self, index: int) -> None:
        if 0 <= int(index) < len(self._angles):
            self.activateAngle(str(self._angles[int(index)].get("angleId") or ""))

    # -- cortes ---------------------------------------------------------
    @Slot(float, result=bool)
    def recordCut(self, duration: float = 2.0) -> bool:
        if not self._source_id or not self._active_angle_id:
            self._fail("Escolha uma fonte multicam e um angulo.")
            return False
        self._live.stop()
        try:self._check_queue_context()
        except Exception as exc:self._fail(str(exc));return False
        self._transport.pause()
        if self._transport.busy:self._fail('Aguarde o quadro da câmera antes de gravar.');return False
        dur = max(0.05, float(duration or 2.0))
        inicio=round(self._cuts[-1]['start']+self._cuts[-1]['duration'],6) if self._cuts else (self._transport.position if self._transport.available else 0.0)
        try:
            from editor_core.multicam_edit import _range
            angle=next(a for a in self._angles if a['angleId']==self._active_angle_id)
            _range(angle,inicio,dur)
        except Exception as exc:self._fail(str(exc));return False
        self._transport.pause()
        choice={}
        if self._transport.angleId==self._active_angle_id:choice['audioStream']=self._transport.selectedAudioStream
        self._queue_context=self._context()
        self._cuts = self._cuts + [
            {**choice,
                "angleId": self._active_angle_id,
                "start": inicio,
                "duration": round(dur, 6),
            }
        ]
        self._last_error = ""
        self.cutsChanged.emit()
        if self._transport.available:self._transport.seek(inicio+dur)
        return True

    @Slot()
    def removeLastCut(self) -> None:
        self._live.stop()
        if self._cuts:
            self._cuts = self._cuts[:-1]
            self.cutsChanged.emit()

    @Slot()
    def clearCuts(self) -> None:
        self._live.stop()
        if self._cuts:
            self._cuts = []
            self.cutsChanged.emit()

    @Slot(result=bool)
    def applyCuts(self):return self._apply_cuts(None,None,None)

    @Slot(float,str,str,result=bool)
    def applyCutsAt(self,point,video_track,audio_track):
        return self._apply_cuts(point,video_track or None,audio_track or None)

    def _apply_cuts(self,point,video_track,audio_track):
        self._live.stop()
        if not self._source_id or not self._cuts:
            self._fail('Escolha uma fonte e grave pelo menos um corte.');return False
        self._set_busy(True)
        try:
            self._check_queue_context()
            self._commands.execute(self._project_id,ApplyMulticamCommand(source_id=self._source_id,cuts=list(self._cuts),
                track_id=video_track,audio_track_id=audio_track,at_seconds=point))
        except Exception as exc:
            self._fail(f"Aplicar cortes [{getattr(exc,'code','ERRO')}]: {exc}"[:300]);return False
        finally:self._set_busy(False)
        self._cuts=[];self._last_error='';self.cutsChanged.emit();self.projectChangedExternally.emit();return True

    def _context(self):
        from editor_core.audio_streams import media_source_key
        project=self._suite.get_project(self._project_id)
        ids={a['assetId'] for a in self._angles}
        assets={a['assetId']:media_source_key(a) for a in project.get('assets',[]) if a['assetId'] in ids}
        value={'source':self.currentSource,'assets':assets}
        return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

    def _check_queue_context(self):
        if self._cuts and self._queue_context and self._queue_context!=self._context():
            raise ValueError('Fonte ou mídia mudou. Revise a fila e confirme Revalidar antes de aplicar.')

    def _remember(self,cuts=None):
        if self._source_id:
            self._sessions[self._source_id]={'angle':self._active_angle_id,
                'cuts':deepcopy(self._cuts if cuts is None else cuts),'context':self._queue_context}

    def _save_draft(self,cuts=None):
        if not self._project_id or not self._draft_writable:return
        self._remember(cuts)
        try:self._suite.save_multicam_draft(self._project_id,{'schemaVersion':1,'projectId':self._project_id,
            'preferredSource':self._source_id,'sessions':deepcopy(self._sessions)})
        except Exception as exc:self._fail(f'Não foi possível salvar a fila multicam: {exc}'[:300])

    @Slot(result=bool)
    def revalidateCuts(self):
        self._live.stop()
        try:
            from desktop.controllers.multicam_live_take import validate_cuts
            self._cuts=validate_cuts(self._angles,self._cuts);self._queue_context=self._context()
        except Exception as exc:self._fail(str(exc));return False
        self._last_error='';self.cutsChanged.emit();return True

    @Slot(int,str,float,float,result=bool)
    def editCut(self,index,angle,start,duration):
        self._live.stop()
        try:
            if not 0<=index<len(self._cuts):raise ValueError('Corte não existe mais.')
            from desktop.controllers.multicam_live_take import validate_cuts
            cuts=deepcopy(self._cuts)
            # A camera replacement uses that camera's configured original stream.
            selected=next(a for a in self._angles if a['angleId']==angle)
            stream=cuts[index].get('audioStream',-1) if cuts[index]['angleId']==angle else selected.get('audioStream',0)
            cuts[index]={'angleId':angle,'start':start,'duration':duration,'audioStream':stream}
            self._cuts=validate_cuts(self._angles,cuts)
        except Exception as exc:self._fail(str(exc));return False
        self._last_error='';self.cutsChanged.emit();return True

    # -- internos -------------------------------------------------------
    def _set_busy(self, value: bool) -> None:
        value = bool(value)
        if value != self._busy:
            self._busy = value
            self.busyChanged.emit()

    def _fail(self, message: str) -> None:
        self._last_error = str(message or "")
        self.sourcesChanged.emit()
        self.errorOccurred.emit(self._last_error)
