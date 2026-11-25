"""CaptionController — Whisper existente na interface Qt (FASE 17).

Transcrever (analyze: so texto) e Legendar (apply: cria clipes de texto
na timeline) usam `start_captions` do core (job async, CPU int8). Buscar
frase e ir ate ela leem os segmentos com timestamp — dos clipes criados
(goto exato) ou do resultado do job (analyze). Nada de HTTP.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from desktop.local_paths import local_path
from desktop.polling import poll_interval
from editor_core.caption_style import DEFAULT_CAPTION_STYLE, normalize_caption_style
from editor_suite import CaptionCreate, CaptionExport, CaptionImport

TERMINAL_STATES = {"completed", "failed", "canceled", "interrupted"}


class CaptionController(QObject):
    """Ponte QML <-> CaptionsMixin para transcricao e legendas."""

    projectChanged = Signal()
    transcriptChanged = Signal()
    searchChanged = Signal()
    fillersChanged = Signal()
    silencesChanged = Signal()
    translationChanged = Signal()
    granularityChanged = Signal()
    stateChanged = Signal()
    progressChanged = Signal()
    phraseFound = Signal(float)  # Main conecta em timeline.setPlayhead
    projectChangedExternally = Signal()
    errorOccurred = Signal(str)
    # Item 121: emitido quando o estilo das legendas muda (mutacao ou padrao),
    # para a previsualizacao (Player) re-ler o caption ativo.
    captionStyleChanged = Signal()

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._state = "idle"
        self._job_id = ""
        self._review_context = {}
        self._word_edit = {}
        self._progress = 0
        self._message = ""
        self._transcript: list[dict] = []
        self._results: list[dict] = []
        self._fillers: list[dict] = []
        self._fillerLanguage = "pt"
        self._silences: list[dict] = []
        self._silenceBusy = False
        self._translation: list[dict] = []
        self._translationLanguage = ""
        self._translationBusy = False
        self._showTranslated = False
        self._transcriptOrigin: dict = {"source": "", "assetId": ""}
        self._granularity = "segment"
        self._poller = QTimer(self)
        self._poller.setInterval(poll_interval(1000))
        self._poller.timeout.connect(self._poll)

    # -- projeto ------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            self._review_context = {}
            self._word_edit = {}
            self._project_id = value
            self._transcript = []
            self._results = []
            self._fillers = []
            self._silences = []
            self._silenceBusy = False
            self._translation = []
            self._translationLanguage = ""
            self._translationBusy = False
            self._showTranslated = False
            self._transcriptOrigin = {"source": "", "assetId": ""}
            self.projectChanged.emit()
            self.transcriptChanged.emit()
            self.searchChanged.emit()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    # -- leitura --------------------------------------------------------
    def _get_transcript(self) -> list[dict]:
        return self._transcript

    def _get_results(self) -> list[dict]:
        return self._results

    def _get_state(self) -> str:
        return self._state

    def _get_progress(self) -> int:
        return self._progress

    def _get_message(self) -> str:
        return self._message

    transcript = Property("QVariantList", _get_transcript, notify=transcriptChanged)
    searchResults = Property("QVariantList", _get_results, notify=searchChanged)
    state = Property(str, _get_state, notify=stateChanged)

    def _get_transcript_origin(self) -> dict:
        return dict(self._transcriptOrigin)

    # Origem da transcricao atual: {"source": "asset"|"project"|"", "assetId"}.
    # A UI so oferece "excluir da timeline" quando sabe mapear o tempo.
    transcriptSource = Property(
        "QVariantMap", _get_transcript_origin, notify=transcriptChanged
    )

    def _get_fillers(self) -> list[dict]:
        return self._fillers

    def _get_filler_language(self) -> str:
        return self._fillerLanguage

    def _get_silences(self) -> list[dict]:
        return self._silences

    def _get_silence_busy(self) -> bool:
        return self._silenceBusy

    # Muletas detectadas (item 26): [{start, end, text, ...}].
    fillers = Property("QVariantList", _get_fillers, notify=fillersChanged)
    fillerLanguage = Property(str, _get_filler_language, notify=fillersChanged)
    # Silencios detectados (item 27): [{start, end}].
    silences = Property("QVariantList", _get_silences, notify=silencesChanged)
    silenceBusy = Property(bool, _get_silence_busy, notify=silencesChanged)

    def _get_translation(self) -> list[dict]:
        return self._translation

    def _get_translation_language(self) -> str:
        return self._translationLanguage

    def _get_translation_busy(self) -> bool:
        return self._translationBusy

    def _get_show_translated(self) -> bool:
        return self._showTranslated

    # Traducao (item 29): mesmos tempos, texto no idioma alvo.
    translation = Property(
        "QVariantList", _get_translation, notify=translationChanged
    )
    translationLanguage = Property(
        str, _get_translation_language, notify=translationChanged
    )
    translationBusy = Property(
        bool, _get_translation_busy, notify=translationChanged
    )
    showTranslated = Property(
        bool, _get_show_translated, notify=translationChanged
    )

    @Slot(bool)
    def setShowTranslated(self, show: bool) -> None:
        self._showTranslated = bool(show)
        self.translationChanged.emit()

    def _get_granularity(self) -> str:
        return self._granularity

    granularity = Property(str, _get_granularity, notify=granularityChanged)

    @Slot(str)
    def setGranularity(self, value: str) -> None:
        """Item 120: "segment" (frases) ou "word" (karaoke)."""
        value = str(value or "segment").strip().lower()
        if value not in ("segment", "word"):
            value = "segment"
        if value != self._granularity:
            self._granularity = value
            self.granularityChanged.emit()

    @Slot(str, str, result=bool)
    def translateTranscript(self, asset_id: str, target_language: str) -> bool:
        """Traduz via LLM local em worker (item 29: pode levar minutos)."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        if self._translationBusy:
            self.errorOccurred.emit("Ja ha uma traducao em andamento.")
            return False
        self._translationBusy = True
        self.translationChanged.emit()
        threading.Thread(
            target=self._translation_worker,
            args=(str(asset_id or ""), str(target_language or "")),
            name="pvs-translate",
            daemon=True,
        ).start()
        return True

    def _translation_worker(self, asset_id: str, target_language: str) -> None:
        try:
            project = self._suite.get_project(self._project_id)
            result = self._suite.translate_transcript(
                self._project_id,
                asset_id,
                target_language,
                int(project.get("revision") or 0),
            )
            self._translation = [
                {
                    "start": float(s.get("start") or 0.0),
                    "end": float(s.get("end") or 0.0),
                    "text": str(s.get("text") or ""),
                    "speaker": str(s.get("speaker") or "Speaker 1"),
                    "clipId": "",
                }
                for s in (result.get("segments") or [])
            ]
            self._translationLanguage = str(result.get("language") or "")
            self._showTranslated = True
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            self.errorOccurred.emit(f"Traduzir [{code}]: {exc}"[:300])
        self._translationBusy = False
        self.translationChanged.emit()

    @Slot(str, str, result=bool)
    def detectFillers(self, asset_id: str, language: str = "") -> bool:
        """Lista as muletas do asset com tempo (item 26)."""
        if not self._project_id:
            return False
        try:
            result = self._suite.detect_asset_fillers(
                self._project_id, str(asset_id or ""), str(language or "")
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self._fillers = list(result.get("fillers") or [])
        self._fillerLanguage = str(result.get("language") or "pt")
        self.fillersChanged.emit()
        return True

    @Slot(str, float, result=bool)
    def detectSilences(self, asset_id: str, min_seconds: float = 0.8) -> bool:
        """Detecta silencios do asset em worker (item 27: FFmpeg fora da UI)."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        if self._silenceBusy:
            self.errorOccurred.emit("Ja ha uma deteccao em andamento.")
            return False
        self._silenceBusy = True
        self.silencesChanged.emit()
        threading.Thread(
            target=self._silence_worker,
            args=(str(asset_id or ""), float(min_seconds or 0.8)),
            name="pvs-silence",
            daemon=True,
        ).start()
        return True

    def _silence_worker(self, asset_id: str, min_seconds: float) -> None:
        try:
            result = self._suite.detect_asset_silences(
                self._project_id, asset_id, min_seconds
            )
            self._silences = list(result.get("silences") or [])
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            self._silences = []
        self._silenceBusy = False
        self.silencesChanged.emit()
    progress = Property(int, _get_progress, notify=progressChanged)
    message = Property(str, _get_message, notify=progressChanged)

    @Slot(result="QVariantList")
    def transcribableAssets(self) -> list:
        """Audios/videos com faixa de audio + pseudo-entrada da timeline."""
        if not self._project_id:
            return []
        try:
            project = self._suite.get_project(self._project_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return []
        items = [
            {"assetId": a.get("assetId", ""), "name": a.get("name", ""), "kind": a.get("kind", "")}
            for a in project.get("assets", [])
            if a.get("hasAudio")
        ]
        return [{"assetId": "", "name": "Timeline inteira", "kind": "timeline"}] + items

    @Slot(result="QVariantMap")
    def whisperStatus(self) -> dict:
        """Modelo offline pronto? (sem baixar nada aqui)."""
        try:
            info = self._suite.capabilities().get("captions", {})
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}
        return {
            "ready": bool(info.get("offlineCpuAsr")),
            "models": list(info.get("models") or []),
            "model": str(info.get("model") or ""),
        }

    # -- escrita ----------------------------------------------------------
    def _set_state(self, value: str) -> None:
        if value != self._state:
            self._state = value
            self.stateChanged.emit()

    @Slot(str, result=bool)
    def startTranscription(self, asset_id: str) -> bool:
        """Analyze: so texto (nada entra na timeline)."""
        return self._start(str(asset_id or ""), "analyze")

    @Slot(str, result=bool)
    def createCaptions(self, asset_id: str) -> bool:
        """Apply: cria clipes de legenda na timeline."""
        return self._start(str(asset_id or ""), "apply")

    def _start(self, asset_id: str, mode: str) -> bool:
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        if self._state == "working":
            self.errorOccurred.emit("Ja ha uma transcricao em andamento.")
            return False
        try:
            revision = int(self._suite.get_project(self._project_id).get("revision") or 0)
            # Item 121: as legendas novas ja nascem com o estilo padrao atual.
            estilo = self._suite.get_default_caption_style(self._project_id)
            # Item 120: granularidade so entra no apply (analyze nao gera clipes).
            granularity = self._granularity if mode == "apply" else "segment"
            if asset_id:
                spec = CaptionCreate(
                    expectedRevision=revision, source="asset", assetId=asset_id,
                    mode=mode, style=estilo, granularity=granularity,
                )  # type: ignore[arg-type]
            else:
                spec = CaptionCreate(
                    expectedRevision=revision, source="project", mode=mode,
                    style=estilo, granularity=granularity,
                )  # type: ignore[arg-type]
            job = self._suite.start_captions(self._project_id, spec)
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            self.errorOccurred.emit(f"Transcrever [{code}]: {exc}"[:300])
            return False
        self._job_id = str(job.get("jobId", ""))
        self._progress, self._message = 0, "Na fila."
        self._set_state("working")
        self.progressChanged.emit()
        self._poller.start()
        return True

    @Slot(result=bool)
    def cancelTranscription(self) -> bool:
        if self._state != "working" or not self._job_id:
            return False
        try:
            self._suite.cancel_job(self._job_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        return True

    @Slot(str, result="QVariantList")
    def searchPhrase(self, query: str) -> list:
        """Busca case-insensitive; cada match tem start p/ goto."""
        text = str(query or "").strip().lower()
        if not text:
            self._results = []
        else:
            self._results = [
                seg for seg in self._transcript if text in str(seg.get("text") or "").lower()
            ]
        self.searchChanged.emit()
        return self._results

    @Slot(float)
    def gotoPhrase(self, seconds: float) -> None:
        try:
            from editor_core.transcript_edit import checked
            from editor_core.sequence_transcript import ruler_time
            if self._transcriptOrigin.get('source')=='project':
                with self._suite.lock:
                    if not self._review_context:raise ValueError('Carregue a transcrição salva antes de navegar.')
                    project=checked(self._suite,self._review_context)
                    seconds=ruler_time(project,seconds,self._review_context['duration'])
            elif self._transcriptOrigin.get('source')=='asset':
                from editor_core.transcript_ranges import point
                if not self._review_context:raise ValueError('Carregue a transcrição salva antes de navegar.')
                with self._suite.lock:
                    project=checked(self._suite,self._review_context)
                    seconds=point(project,self._review_context['assetId'],seconds)
            self.phraseFound.emit(max(0.0, float(seconds or 0.0)))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])

    @Slot(float,float,result=bool)
    def deleteAssetPhrase(self,start: float,end: float) -> bool:
        try:
            from editor_core.transcript_edit import checked
            from editor_core.transcript_ranges import extract
            from copilot.task_groups import get_history
            from editor_core.edit_publication import atomic_publication
            with self._suite.lock, atomic_publication(self._suite,self._project_id):
                if not self._review_context or self._review_context.get('source')!='asset':
                    raise ValueError('Carregue a transcrição salva antes de excluir.')
                project=checked(self._suite,self._review_context)
                history=get_history(self._suite);before=history.capture(self._suite,self._project_id)
                extract(self._suite,self._project_id,project['revision'],self._review_context['assetId'],start,end)
                history.commit(self._suite,self._project_id,'Excluir frase do arquivo',before)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        self._review_context={};self._word_edit={}
        self.projectChangedExternally.emit()
        return True

    @Slot(float,float,result=bool)
    def deleteProgramPhrase(self,start: float,end: float) -> bool:
        try:
            from editor_core.transcript_edit import extract_program
            if not self._review_context:raise ValueError('Carregue a transcrição salva antes de excluir.')
            extract_program(self._suite,self._review_context,start,end)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        self._review_context={};self._word_edit={}
        self.projectChangedExternally.emit()
        return True

    # -- polling ------------------------------------------------------------
    def _poll(self) -> None:
        if not self._job_id:
            self._poller.stop()
            return
        try:
            job = self._suite.get_job(self._job_id)
        except Exception as exc:
            self._finish_failed(str(exc)[:300])
            return
        progress = int(job.get("progress") or 0)
        message = str(job.get("message") or "")
        if (progress, message) != (self._progress, self._message):
            self._progress, self._message = progress, message
            self.progressChanged.emit()
        status = str(job.get("status") or "")
        if status not in TERMINAL_STATES:
            return
        self._poller.stop()
        if status == "completed":
            self._ingest(job.get("result") or {})
            self._set_state("done")
        elif status == "canceled":
            self._message = "Transcricao cancelada."
            self.progressChanged.emit()
            self._set_state("idle")
        else:
            error = job.get("error") or {}
            self._finish_failed(str(error.get("message") or message or status)[:300])

    def _ingest(self, result: dict) -> None:
        """Segmentos com timestamp: do job (analyze) ou dos clipes (apply).

        Item 23: palavras, confianca e locutor atravessam junto (a UI mostra
        e a edicao por texto usa); o que vem dos clipes nao tem palavra
        (legenda nao guarda timing de palavra).
        """
        self._review_context={};self._word_edit={}
        segments: list = []
        analysis = result.get("analysis") or {}
        for seg in analysis.get("segments") or []:
            words = [
                {
                    "start": float(w.get("start") or 0.0),
                    "end": float(w.get("end") or 0.0),
                    "text": str(w.get("text") or ""),
                    "probability": float(w.get("probability") or 0.0),
                }
                for w in (seg.get("words") or [])
                if isinstance(w, dict)
            ]
            segments.append(
                {
                    "start": float(seg.get("start") or 0.0),
                    "end": float(seg.get("end") or 0.0),
                    "text": str(seg.get("text") or ""),
                    "words": words,
                    "confidence": float(seg.get("confidence") or 0.0),
                    "speaker": str(seg.get("speaker") or "Speaker 1"),
                    "clipId": "",
                }
            )
        if not segments and result.get("captionClipIds"):
            try:
                project = self._suite.get_project(self._project_id)
                by_id = {c.get("clipId"): c for c in project.get("clips", [])}
                for clip_id in result.get("captionClipIds") or []:
                    clip = by_id.get(clip_id) or {}
                    segments.append(
                        {
                            "start": float(clip.get("timelineStart") or 0.0),
                            "end": float(clip.get("timelineStart") or 0.0)
                            + float(clip.get("duration") or 0.0),
                            "text": str(clip.get("text") or ""),
                            "words": [],
                            "confidence": 0.0,
                            "speaker": "Speaker 1",
                            "clipId": str(clip_id),
                        }
                    )
            except Exception:
                pass
        segments.sort(key=lambda s: s["start"])
        self._transcript = segments
        self._results = []
        # Origem para a edicao por texto (item 24): analise de asset mapeia
        # fonte->timeline; analise da timeline ja esta em tempo de timeline;
        # clipes de legenda nao tem mapeamento (sem botao de excluir).
        if analysis.get("segments"):
            self._transcriptOrigin = {
                "source": str(analysis.get("source") or ""),
                "assetId": str(analysis.get("assetId") or ""),
            }
        else:
            self._transcriptOrigin = {"source": "", "assetId": ""}
        if analysis.get('segments'):
            try:
                from editor_core.transcript_edit import capture
                from editor_core.sequence_transcript import capture as capture_program
                context=(capture(self._suite,self._project_id,str(analysis['assetId']))
                         if analysis.get('source')=='asset' else capture_program(self._suite,self._project_id))
                if self._suite.normalize_transcript(analysis['segments'])==context['transcript']['segments']:
                    self._review_context=context
            except Exception:
                pass  # Text remains readable; a stale source cannot be applied.
        self.transcriptChanged.emit()
        self.searchChanged.emit()
        if result.get("captionClipIds"):
            self.projectChangedExternally.emit()

    @Slot(str, result=bool)
    def loadTranscript(self, asset_id: str) -> bool:
        """Le a transcricao GRAVADA no asset (item 23): sem transcrever de
        novo. False = o asset nunca foi transcrito."""
        self._review_context={};self._word_edit={}
        if not self._project_id:
            return False
        try:
            from editor_core.transcript_edit import capture
            from editor_core.sequence_transcript import capture as capture_program
            context=capture(self._suite,self._project_id,str(asset_id)) if asset_id else capture_program(self._suite,self._project_id)
            stored=context['transcript']
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        segments = stored.get("segments") or []
        if not segments:
            return False
        self._transcript = [
            {
                "start": float(s.get("start") or 0.0),
                "end": float(s.get("end") or 0.0),
                "text": str(s.get("text") or ""),
                "words": list(s.get("words") or []),
                "confidence": float(s.get("confidence") or 0.0),
                "speaker": str(s.get("speaker") or "Speaker 1"),
                "clipId": "",
            }
            for s in segments
        ]
        self._transcriptOrigin = {"source": context.get('source','asset'), "assetId": str(asset_id or ""),"sequenceId":context['sequenceId']}
        self._review_context = context
        self._word_edit = {}
        self._results = []
        self.transcriptChanged.emit()
        self.searchChanged.emit()
        return True

    @Slot(str, result="QVariantMap")
    def transcriptInfo(self, asset_id: str) -> dict:
        """Metadados da transcricao gravada (idioma, modelo, data)."""
        if not self._project_id:
            return {}
        try:
            stored = self._suite.get_transcript(self._project_id, str(asset_id or ""))
        except Exception:
            return {}
        return {
            "language": str(stored.get("language") or ""),
            "engine": str(stored.get("engine") or ""),
            "model": str(stored.get("model") or ""),
            "createdAt": str(stored.get("createdAt") or ""),
            "segments": len(stored.get("segments") or []),
        }

    @Slot(int,result='QVariantMap')
    def beginTranscriptWordEdit(self,segment_index):
        import copy,uuid
        from editor_core.transcript_edit import checked
        try:
            if not self._review_context:raise ValueError('Carregue a transcrição salva antes de corrigir.')
            with self._suite.lock:checked(self._suite,self._review_context)
            words=self._review_context['transcript']['segments'][segment_index]['words']
            if segment_index<0 or not words:raise ValueError('Este trecho não tem palavras com tempo.')
            token=uuid.uuid4().hex
            self._word_edit=dict(token=token,context=copy.deepcopy(self._review_context),segment=segment_index)
            return dict(token=token,words=copy.deepcopy(words),clock=self._review_context.get('source','asset'))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return {}

    @Slot(str,int,str,float,float,result=bool)
    def saveTranscriptWord(self,token,word_index,text,start,end):
        from editor_core.transcript_edit import edit_word
        try:
            draft=self._word_edit
            if not draft or token!=draft['token']:raise ValueError('Reabra a correção da palavra.')
            edit_word(self._suite,draft['context'],draft['segment'],word_index,text,start,end)
            self.loadTranscript(draft['context']['assetId'])
            self.projectChangedExternally.emit();return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(float,result=bool)
    def applyReviewedTranscript(self,offset):
        from editor_core.transcript_edit import apply
        try:
            if not self._review_context:raise ValueError('Carregue a transcrição salva antes de aplicar.')
            apply(self._suite,self._review_context,offset,self._granularity)
            self.loadTranscript(self._review_context['assetId'])
            self.projectChangedExternally.emit();return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False

    def _finish_failed(self, message: str) -> None:
        self._poller.stop()
        self._set_state("failed")
        self.errorOccurred.emit(message)

    @Slot(str, result=bool)
    def importCaptionFile(self, caminho: str) -> bool:
        """Item 123: importa SRT/VTT/ASS/SSA do disco para a faixa de legendas."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        origem = local_path(caminho)
        if not origem:
            self.errorOccurred.emit("Informe o arquivo de legenda.")
            return False
        try:
            conteudo = Path(origem).read_text(encoding="utf-8-sig", errors="replace")
            revision = int(
                self._suite.get_project(self._project_id).get("revision") or 0
            )
            info = self._suite.import_captions(
                self._project_id,
                CaptionImport(
                    expectedRevision=revision,
                    filename=Path(origem).name,
                    content=conteudo,
                    replaceExisting=True,
                ),
            )
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            self.errorOccurred.emit(f"Importar legenda [{code}]: {exc}"[:300])
            return False
        self._ingest({"captionClipIds": list(info.get("captionClipIds") or [])})
        self._message = (
            f"{info.get('imported', 0)} legendas importadas ({info.get('format', '')})."
        )
        self.progressChanged.emit()
        return True

    @Slot(str, result=bool)
    def exportCaptionFile(self, caminho: str) -> bool:
        """Item 124: exporta as legendas do projeto (SRT/VTT/ASS/SSA)."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        destino = local_path(caminho)
        if not destino:
            self.errorOccurred.emit("Informe o arquivo de destino.")
            return False
        try:
            info = self._suite.export_captions(
                self._project_id,
                CaptionExport(filename=Path(destino).name, destination=destino),
            )
        except Exception as exc:
            code = getattr(exc, "code", "ERRO")
            self.errorOccurred.emit(f"Exportar legenda [{code}]: {exc}"[:300])
            return False
        self._message = (
            f"{info.get('count', 0)} legendas exportadas ({info.get('format', '')})."
        )
        self.progressChanged.emit()
        return True

    # -- item 121: estilo das legendas ---------------------------------
    @staticmethod
    def _qml_color(hex_color: str) -> str:
        """#RRGGBBAA -> #AARRGGBB (forma que o QML aceita sem falhar)."""
        value = str(hex_color or "").strip()
        if not value.startswith("#"):
            value = "#" + value
        h = value[1:]
        if len(h) == 6:
            return "#ff" + h
        if len(h) == 8:
            return "#" + h[6:] + h[0:6]
        return "#ffffffff"

    @Slot(result="QVariantMap")
    def getDefaultCaptionStyle(self) -> dict:
        """Estilo padrao do projeto (item 121), normalizado. A UI usa para
        preencher o painel de estilo ao abrir o dialogo."""
        if not self._project_id:
            return dict(DEFAULT_CAPTION_STYLE)
        try:
            return dict(self._suite.get_default_caption_style(self._project_id))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return dict(DEFAULT_CAPTION_STYLE)

    @Slot("QVariantMap", result=bool)
    def setDefaultCaptionStyle(self, style: dict) -> bool:
        """Define o estilo padrao do projeto (item 121): afeta as novas
        legendas e as existentes que nao tem estilo proprio."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        try:
            from editor_core.edit_commands import EditCommandManager,SetCaptionStyleCommand
            from copilot.task_groups import get_history
            EditCommandManager(self._suite,get_history(self._suite)).execute(self._project_id,
                SetCaptionStyleCommand(style=style,default=True,label='Estilo padrão de legendas'))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.captionStyleChanged.emit()
        self.projectChangedExternally.emit()
        return True

    @Slot("QVariantList", "QVariantMap", result=bool)
    def setCaptionStyle(self, clip_ids: list, style: dict) -> bool:
        """Aplica `style` aos clipes de legenda indicados (item 121).

        `clip_ids` vazio/None = todas as legendas do projeto.
        """
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        try:
            from editor_core.edit_commands import EditCommandManager,SetCaptionStyleCommand
            from copilot.task_groups import get_history
            EditCommandManager(self._suite,get_history(self._suite)).execute(self._project_id,
                SetCaptionStyleCommand(style=style,clip_ids=list(clip_ids or [])))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.captionStyleChanged.emit()
        self.projectChangedExternally.emit()
        return True

    @Slot(result="QVariantList")
    def captionClipIds(self) -> list:
        """Ids de todos os clipes de texto (legenda) do projeto."""
        if not self._project_id:
            return []
        try:
            project = self._suite.get_project(self._project_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return []
        return [
            str(c.get("clipId") or "")
            for c in project.get("clips", [])
            if str(c.get("track") or "") in ("text", "caption")
        ]

    @Slot("QVariantMap", result=bool)
    def applyCaptionStyle(self,style: dict) -> bool:
        """Apply defaults and all caption overrides as one atomic history step."""
        if not self._project_id:return False
        try:
            from editor_core.edit_commands import EditCommandManager,SetCaptionStyleCommand
            from copilot.task_groups import get_history
            EditCommandManager(self._suite,get_history(self._suite)).execute(self._project_id,
                SetCaptionStyleCommand(style=style,apply_all=True,label='Estilo de todas as legendas'))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        self.captionStyleChanged.emit();self.projectChangedExternally.emit()
        return True

    @Slot(float, result="QVariantMap")
    def captionForTime(self, seconds: float) -> dict:
        """Legenda ativa no instante `seconds` (WYSIWYG no Program Monitor).

        Devolve {text, clipId, start, duration, style} onde `style` ja traz
        as cores convertidas para QML (#AARRGGBB). Vazio se nenhuma legenda
        estiver visivel ali.
        """
        if not self._project_id:
            return {}
        try:
            project = self._suite.get_project(self._project_id)
        except Exception:
            return {}
        t = float(seconds or 0.0)
        ativo = None
        for clip in project.get("clips", []):
            if str(clip.get("track") or "") not in ("text", "caption"):
                continue
            start = float(clip.get("timelineStart") or 0.0)
            dur = float(clip.get("duration") or 0.0)
            if start <= t < start + dur:
                ativo = clip
                break
        if ativo is None:
            return {}
        estilo = normalize_caption_style(
            ativo.get("captionStyle") or project.get("captionStyle")
        )
        # Cores para QML (alpha primeiro) sem quebrar o formato do FFmpeg.
        estilo = dict(estilo)
        estilo["fontColorQml"] = self._qml_color(estilo.get("fontColor", "#FFFFFFFF"))
        estilo["backgroundColorQml"] = self._qml_color(
            estilo.get("backgroundColor", "#000000B2")
        )
        estilo["strokeColorQml"] = self._qml_color(
            estilo.get("strokeColor", "#000000FF")
        )
        return {
            "text": str(ativo.get("text") or ""),
            "clipId": str(ativo.get("clipId") or ""),
            "start": float(ativo.get("timelineStart") or 0.0),
            "duration": float(ativo.get("duration") or 0.0),
            "style": estilo,
        }
