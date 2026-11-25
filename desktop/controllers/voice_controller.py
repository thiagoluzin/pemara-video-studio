"""Aba Voz: referencias PT-BR e narracao local, com trabalho fora da UI."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot
from starlette.datastructures import UploadFile

from desktop.local_paths import local_path
from desktop.polling import poll_interval
from editor_suite import VoiceCreate, VoiceConvert
from desktop.controllers.recording_controller import RecordingController


class VoiceController(QObject):
    projectChanged = Signal()
    stateChanged = Signal()
    errorOccurred = Signal(str)
    assetReady = Signal(str)
    _finished = Signal(object)
    referenceTextReady = Signal(str)
    narrationSaved = Signal(str)
    recordingReady = Signal(str,float)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._state: dict = {"profiles": [], "systemVoices": [], "cloneReady": False}
        self._busy = False
        self._closed = False
        self._message = "Atualize para consultar suas vozes locais."
        self._job: dict = {}
        self._job_project = ""
        self._asset_id = ""
        self._preview_asset_id = ""
        self._result_kind = ""
        self._recording = RecordingController(suite,self)
        self._recording.stateChanged.connect(self.stateChanged)
        self._recording.errorOccurred.connect(self.errorOccurred)
        self._recording.assetReady.connect(self._recording_ready)
        self._finished.connect(self._accept_result)
        self._capability_poller=QTimer(self)
        self._capability_poller.setInterval(poll_interval(1000))
        self._capability_poller.timeout.connect(self._poll_capabilities)
        self._poller = QTimer(self)
        self._poller.setInterval(poll_interval(1000))
        self._poller.timeout.connect(self._poll_job)

    projectId = Property(str, lambda self: self._project_id, notify=projectChanged)
    profiles = Property("QVariantList", lambda self: self._state.get("profiles", []), notify=stateChanged)
    systemVoices = Property("QVariantList", lambda self: self._state.get("systemVoices", []), notify=stateChanged)
    cloneReady = Property(bool, lambda self: bool(self._state.get("cloneReady")), notify=stateChanged)
    cloneMessage = Property(str, lambda self: str(self._state.get("cloneMessage", "")), notify=stateChanged)
    busy = Property(bool, lambda self: self._busy or bool(self._job.get("jobId")) or self._recording.busy, notify=stateChanged)
    recording = Property(QObject, lambda self: self._recording, constant=True)
    message = Property(str, lambda self: self._message, notify=stateChanged)
    progress = Property(int, lambda self: int(self._job.get("progress") or 0), notify=stateChanged)
    resultAssetId = Property(str, lambda self: self._asset_id, notify=stateChanged)
    resultPreviewAssetId = Property(str, lambda self: self._preview_asset_id or self._asset_id, notify=stateChanged)
    resultKind = Property(str, lambda self: self._result_kind, notify=stateChanged)
    conversionReady = Property(bool, lambda self: bool(self._state.get('conversionReady')), notify=stateChanged)
    conversionMessage = Property(str, lambda self: str(self._state.get('conversionMessage','')), notify=stateChanged)
    canCancel = Property(bool, lambda self: bool(self._job.get("jobId"))
                         and self._job.get("status") != "canceling", notify=stateChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        if project_id != self._project_id:
            self._recording.setProjectId(project_id)
            self._project_id = str(project_id or "")
            self._asset_id = ""
            self._preview_asset_id = ""
            self._result_kind = ""
            self.projectChanged.emit()
            self.stateChanged.emit()

    @Slot(str,str,float)
    def _recording_ready(self, project_id: str, asset_id: str, at_seconds: float):
        if project_id == self._project_id:
            self._asset_id=asset_id;self._preview_asset_id='';self._result_kind='voice-recording'
            self.assetReady.emit(asset_id)
            self.recordingReady.emit(asset_id,at_seconds)
        self.stateChanged.emit()

    def _run(self, operation: str, work) -> None:
        if self._closed:return
        self._busy = True
        self.stateChanged.emit()

        def worker():
            try:
                result = {"operation": operation, "value": work()}
            except Exception as exc:
                result = {"operation": operation, "error": str(exc)[:300]}
            try:self._finished.emit(result)
            except RuntimeError:pass

        threading.Thread(target=worker, name=f"pvs-voice-{operation}", daemon=True).start()

    @Slot()
    def refresh(self) -> None:
        if not self.busy and not self._closed:
            self._message = "Consultando vozes PT-BR…"
            self._run("refresh", getattr(self._suite,'refresh_voice_devices',self._suite.voice_workspace_state))

    @Slot()
    def _poll_capabilities(self):
        if not self.busy and not self._closed:self._run('refresh',self._suite.voice_workspace_state)

    @Slot()
    def shutdown(self):
        self._closed=True
        self._capability_poller.stop();self._poller.stop();self._recording.shutdown()

    @Slot(str, str, bool, result=bool)
    def importProfile(self, path: str, name: str, confirmed: bool) -> bool:
        return self._import_profile(path, name, confirmed, None, False)

    @Slot(str, str, bool, str, bool, result=bool)
    def importProfileWithText(self, path: str, name: str, confirmed: bool,
                              reference_text: str, verified: bool) -> bool:
        if not reference_text.strip() or len(reference_text) > 5000 or not verified:
            self.errorOccurred.emit("Confira a transcrição da amostra antes de cadastrar o perfil para clonagem.")
            return False
        return self._import_profile(path, name, confirmed, reference_text, verified)

    @Slot(str, str, bool, str, bool, float, float, int, result=bool)
    def importProfileSegment(self, path: str, name: str, confirmed: bool,
                             text: str, verified: bool, start: float, end: float,
                             audio_stream: int) -> bool:
        if text.strip() and not verified:
            self.errorOccurred.emit("Confira a transcrição do trecho selecionado.")
            return False
        return self._import_profile(path, name, confirmed, text or None, verified,
                                    start, None if end == 0 else end, audio_stream)

    @Slot(str, str, str, bool, int, result=bool)
    def updateProfile(self, profile_id: str, name: str, text: str,
                      verified: bool, revision: int) -> bool:
        if self.busy:
            return False
        def update():
            self._suite.update_voice_profile(profile_id, name, text, verified, revision)
            return self._suite.voice_workspace_state()
        self._message = "Salvando perfil de voz…"
        self._run("update_profile", update)
        return True

    @Slot(str, int, bool, result=bool)
    def archiveProfile(self, profile_id: str, revision: int, confirmed: bool) -> bool:
        if self.busy or not confirmed:
            return False
        def archive():
            self._suite.archive_voice_profile(profile_id, revision)
            return self._suite.voice_workspace_state()
        self._message = "Arquivando perfil; narrações existentes serão preservadas…"
        self._run("archive_profile", archive)
        return True

    def _import_profile(self, path: str, name: str, confirmed: bool,
                        reference_text: str | None, verified: bool,
                        sample_start: float = 0, sample_end: float | None = None,
                        audio_stream: int = 0) -> bool:
        if self.busy:
            return False
        source = Path(local_path(path))
        if not confirmed or not name.strip() or not source.is_file():
            self.errorOccurred.emit("Informe o nome, uma amostra PT-BR e confirme a autorização.")
            return False

        def import_sample():
            with source.open("rb") as stream:
                options = {"locale":"pt-BR"}
                if reference_text is not None:
                    options.update(reference_text=reference_text,reference_text_verified=verified)
                if sample_start != 0 or sample_end is not None or audio_stream != 0:
                    options.update(sample_start=sample_start, sample_end=sample_end, audio_stream=audio_stream)
                self._suite.create_voice_profile(name.strip(),True,UploadFile(stream,filename=source.name),**options)
            return self._suite.voice_workspace_state()

        self._message = "Preparando referência brasileira…"
        self._run("import", import_sample)
        return True

    @Slot(str, result=bool)
    def transcribeReference(self, path: str) -> bool:
        if self.busy:
            return False
        source = Path(local_path(path))
        if not source.is_file():
            self.errorOccurred.emit("Selecione uma amostra de voz primeiro.")
            return False
        self._message = "Transcrevendo a amostra localmente..."

        def transcribe():
            result = self._suite.transcribe_short_audio(source,language="pt",max_duration_seconds=30)
            text = str(result.get("text") or "").strip()
            if not text:
                raise ValueError("Não foi encontrada fala utilizável na amostra.")
            return text

        self._run("reference_transcript",transcribe)
        return True

    @Slot(str, float, float, int, result=bool)
    def transcribeReferenceSegment(self, path: str, start: float, end: float,
                                   audio_stream: int) -> bool:
        if self.busy:
            return False
        source = Path(local_path(path))
        if not source.is_file():
            self.errorOccurred.emit("Selecione uma amostra de voz primeiro.")
            return False
        def transcribe():
            result = self._suite.transcribe_voice_reference(source, sample_start=start,
                sample_end=None if end == 0 else end, audio_stream=audio_stream)
            text = str(result.get("text") or "").strip()
            if not text:
                raise ValueError("Não foi encontrada fala utilizável neste trecho.")
            return text
        self._message = "Transcrevendo o trecho e a faixa selecionados…"
        self._run("reference_transcript", transcribe)
        return True

    @Slot(str, str, result=bool)
    def generateSystem(self, text: str, voice_name: str) -> bool:
        """Narracao SAPI explicitamente escolhida; nunca finge clonagem."""
        if self.busy:
            return False
        if not self._project_id or not text.strip():
            self.errorOccurred.emit("Abra um projeto e escreva a narração.")
            return False
        if voice_name not in self._state.get("systemVoices", []):
            self.errorOccurred.emit("Selecione uma voz do Windows em português brasileiro.")
            return False
        project_id = self._project_id
        self._asset_id = ""
        self._message = "Preparando narração PT-BR…"
        self._preview_asset_id = ""
        self._result_kind = ""

        def start():
            # Revalida a cultura no momento de gerar; nao usa voz estrangeira.
            if voice_name not in self._suite._system_voices(language="pt-BR"):
                raise ValueError("A voz PT-BR selecionada não está disponível.")
            project = self._suite.get_project(project_id)
            spec = VoiceCreate(expectedRevision=project["revision"], text=text.strip(),
                               engine="system", systemVoice=voice_name, language="pt",
                               mode="final", addToTimeline=False)
            return {"projectId": project_id, "job": self._suite.start_voice(project_id, spec)}

        self._run("generate", start)
        return True

    @Slot(str, str, str, bool, str, result=bool)
    def generateClone(self, text: str, profile_id: str, reference_text: str,
                       reference_verified: bool, mode: str) -> bool:
        if self.busy:
            return False
        if not self._project_id or not 0 < len(text.strip()) <= 5000:
            self.errorOccurred.emit("Abra um projeto e escreva uma narração de até 5000 caracteres.")
            return False
        if not self.cloneReady:
            self.errorOccurred.emit(self.cloneMessage)
            return False
        if mode not in {"preview","final"} or not reference_verified or not reference_text.strip():
            self.errorOccurred.emit("Confira a transcrição da referência antes de gerar.")
            return False
        profiles = self._state.get("profiles",[])
        if not any(p.get("voiceProfileId")==profile_id for p in profiles):
            self.errorOccurred.emit("Selecione um perfil de voz cadastrado.")
            return False
        project_id = self._project_id
        self._asset_id = ""
        self._message = "Preparando o perfil escolhido..."
        self._preview_asset_id = ""
        self._result_kind = ""

        def start():
            project = self._suite.get_project(project_id)
            spec = VoiceCreate(expectedRevision=project["revision"],text=text.strip(),engine="omnivoice",
                               voiceProfileId=profile_id,referenceText=reference_text.strip(),
                               referenceTextVerified=True,language="pt",mode=mode,addToTimeline=False)
            return {"projectId":project_id,"job":self._suite.start_voice(project_id,spec)}

        self._run("generate",start)
        return True

    @Slot(str, bool, result=bool)
    def saveNarration(self, path: str, overwrite_confirmed: bool = False) -> bool:
        if self.busy:
            return False
        if not self._project_id or not self._asset_id:
            self.errorOccurred.emit("Gere uma narração antes de salvar o WAV.")
            return False
        destination = local_path(path)
        if not destination:
            return False
        project_id, asset_id = self._project_id, self._preview_asset_id or self._asset_id
        self._message = "Salvando narração WAV…"
        self._run("save_wav", lambda: self._suite.save_voice_audio(
            project_id, asset_id, destination, overwrite=overwrite_confirmed))
        return True

    @Slot(str, str, bool, bool, result=bool)
    def convertSelectedClip(self, clip_id: str, profile_id: str,
                            preserve_background: bool, single_speaker: bool) -> bool:
        if self.busy:
            return False
        if not self._project_id or not clip_id or not profile_id:
            self.errorOccurred.emit('Selecione um clipe e o perfil de voz de destino.')
            return False
        if not self.conversionReady:
            self.errorOccurred.emit(self.conversionMessage)
            return False
        if not single_speaker:
            self.errorOccurred.emit('Confirme que o trecho tem uma pessoa falando.')
            return False
        project_id=self._project_id
        self._asset_id='';self._preview_asset_id='';self._result_kind=''
        def start():
            project=self._suite.get_project(project_id)
            spec=VoiceConvert(expectedRevision=project['revision'],clipId=clip_id,voiceProfileId=profile_id,
                              singleSpeakerConfirmed=single_speaker,preserveBackground=preserve_background)
            return {'projectId':project_id,'job':self._suite.start_voice_conversion(project_id,spec)}
        self._message='Preparando conversão local da fala…'
        self._run('generate',start)
        return True

    @Slot(object)
    def _accept_result(self, result: dict) -> None:
        if self._closed:return
        self._busy = False
        if result.get("error"):
            self._capability_poller.stop()
            self._message = result["error"]
            self.errorOccurred.emit(self._message)
        elif result["operation"] == "generate":
            value = result["value"]
            self._job_project = value["projectId"]
            self._job = value["job"]
            self._message = str(self._job.get("message") or "Narração na fila.")
            self._poller.start()
            self._poll_job()
        elif result["operation"] == "save_wav":
            value = result["value"]
            if value["projectId"] == self._project_id:
                self._message = "Narração WAV salva: " + str(value["outputPath"])
            self.narrationSaved.emit(str(value["outputPath"]))
        elif result["operation"] == "reference_transcript":
            self._message = "Transcrição pronta. Confira o texto com a amostra antes de cadastrar."
            self.referenceTextReady.emit(str(result["value"]))
        else:
            self._state = result["value"]
            if self._state.get('deviceChecking'):self._capability_poller.start()
            else:self._capability_poller.stop()
            self._message = ("Referência PT-BR cadastrada." if result["operation"] == "import"
                             else "Perfil salvo." if result["operation"] == "update_profile"
                             else "Perfil arquivado. As narrações foram preservadas." if result["operation"] == "archive_profile"
                             else "Vozes locais atualizadas.")
        self.stateChanged.emit()

    @Slot()
    def _poll_job(self) -> None:
        try:
            job = self._suite.get_job(self._job["jobId"])
        except Exception as exc:
            self._message = str(exc)[:300]
            self.errorOccurred.emit(self._message)
            self._poller.stop()
            self._job = {}
            self.stateChanged.emit()
            return
        self._job = dict(job)
        self._message = str(job.get("message") or "")
        if job.get("status") in {"completed", "failed", "canceled", "interrupted"}:
            self._poller.stop()
            if job["status"] == "completed" and self._job_project == self._project_id:
                self._asset_id = str(job.get("result", {}).get("asset", {}).get("assetId") or "")
                self._preview_asset_id = str(job.get('result',{}).get('previewAsset',{}).get('assetId') or '')
                self._result_kind = str(job.get('result',{}).get('asset',{}).get('source') or '')
                self.assetReady.emit(self._asset_id)
            elif job["status"] in {"failed","interrupted"}:
                self.errorOccurred.emit(self._message)
            self._job = {}
        self.stateChanged.emit()

    @Slot(result=bool)
    def cancel(self) -> bool:
        if not self._job.get("jobId"):
            return False
        try:
            self._suite.cancel_job(self._job["jobId"])
            self._poll_job()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
