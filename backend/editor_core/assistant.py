"""Copiloto: schema, contexto, validacao, aplicacao."""

from __future__ import annotations

from .common import *  # noqa: F401,F403

__all__ = ["AssistantMixin"]

# Mesmo piso do endpoint de split: cada lado precisa de mais de 0,1 s.
MIN_SPLIT_SECONDS = 0.1


class AssistantMixin:
    def _ollama_models(self) -> List[str]:
        try:
            req = urllib.request.Request(f"{self.ollama_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=3) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return [
                str(item.get("name") or item.get("model") or "")
                for item in payload.get("models", [])
                if str(item.get("name") or item.get("model") or "").strip()
            ]
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            return []

    @staticmethod
    def _assistant_schema() -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "reply": {"type": "string"},
                "summary": {"type": "string"},
                "actions": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": sorted(ASSISTANT_ACTIONS)},
                            "clipId": {"type": ["string", "null"]},
                            "name": {"type": ["string", "null"]},
                            "text": {"type": ["string", "null"]},
                            "start": {"type": ["number", "null"]},
                            "end": {"type": ["number", "null"]},
                            "duration": {"type": ["number", "null"]},
                            "volume": {"type": ["number", "null"]},
                            "order": {"type": ["integer", "null"]},
                            "atSeconds": {"type": ["number", "null"]},
                            "speed": {"type": ["number", "null"]},
                            "transitionType": {
                                "type": ["string", "null"],
                                "enum": list(ASSISTANT_TRANSITIONS),
                            },
                            "transitionDuration": {"type": ["number", "null"]},
                            "effectType": {
                                "type": ["string", "null"],
                                "enum": list(ASSISTANT_EFFECTS),
                            },
                            "effectValue": {"type": ["number", "null"]},
                        },
                        "required": ["type"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["reply", "summary", "actions"],
            "additionalProperties": False,
        }

    # Pedidos em que o usuario quer que o copiloto ESCREVA a partir do
    # conteudo do video. Nesses casos ele nao pode devolver a pergunta:
    # tem de transcrever se preciso e propor as acoes.
    _CAPTION_INTENT = (
        "legenda",
        "legendas",
        "caption",
        "transcrev",
        "transcri",
        "descritiv",
        "descrev",
        "descri",
        "roteiro",
        "resum",
        "titulo",
        "título",
    )

    @classmethod
    def _wants_captions(cls, instruction: str) -> bool:
        text = str(instruction or "").lower()
        return any(word in text for word in cls._CAPTION_INTENT)

    def _duplica_legenda_asr(
        self,
        project: Dict[str, Any],
        text: str,
        start: float,
        duration: float,
    ) -> bool:
        """Diz se o texto proposto repete uma legenda que o ASR ja deixou ali.

        O copiloto transcreve o video para poder "ler" o conteudo, e essa
        transcricao ja entra na timeline como legenda. Sem esta guarda o texto
        aparece duas vezes sobreposto: o do ASR e o que o modelo propos.
        """
        novo = _caption_key(text)
        if not novo:
            return False
        fim = start + duration
        for clip in self._asr_captions(project):
            existente = _caption_key(clip.get("text"))
            if not existente:
                continue
            if existente == novo:
                parecido = True
            elif min(len(existente), len(novo)) >= 8:
                # O modelo costuma encurtar a frase ("...desabe!" vs "...desabe
                # sobre ele."), entao um prefixo do outro conta como repeticao.
                parecido = existente.startswith(novo) or novo.startswith(existente)
            else:
                parecido = False
            if not parecido:
                continue
            outro_inicio = _float(clip.get("timelineStart"), 0.0)
            outro_fim = outro_inicio + max(0.0, _float(clip.get("duration"), 0.0))
            if outro_inicio < fim and start < outro_fim:
                return True
        return False

    def _asr_captions(self, project: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Clipes de texto gerados pela transcricao offline (a "leitura" do video)."""
        return [
            clip
            for clip in project.get("clips", [])
            if clip.get("track") in ("text", "caption")
            and clip.get("generatedBy") == "offline_cpu_asr"
        ]

    def _auto_transcribe(
        self,
        project_id: str,
        revision: int,
        wait_seconds: float = 150.0,
        parent_job_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Analisa a fala sem inserir clipes; cancela ao exceder o prazo."""
        outcome: Dict[str, Any] = {"started": False, "segments": 0, "status": "", "error": ""}
        try:
            job = self.start_captions(
                project_id,
                CaptionCreate(expectedRevision=revision, source="project", language="pt", mode="analyze"),
            )
        except EditorSuiteError as exc:
            outcome["error"] = exc.code
            outcome["status"] = "unavailable"
            return outcome
        outcome["started"] = True
        job_id = job.get("jobId") or ""
        if parent_job_id:
            self._update_job(parent_job_id, childJobId=job_id, progress=20, message="Transcrevendo o audio para entender seu pedido. Sem alterar a timeline.")
        deadline = time.time() + max(0.0, wait_seconds)
        while time.time() < deadline:
            if parent_job_id and self.job_service.is_canceled(parent_job_id):
                self.cancel_job(job_id)
                raise EditorSuiteError("JOB_CANCELED", "Pedido cancelado.", 409)
            current = self.get_job(job_id)
            outcome["status"] = str(current.get("status") or "")
            if outcome["status"] in TERMINAL_JOB_STATES:
                outcome["segments"] = len(((current.get("result") or {}).get("analysis") or {}).get("segments", []))
                err = current.get("error") or ""
                if err and not outcome["error"]:
                    outcome["error"] = str(err)
                break
            time.sleep(1.0)
        if outcome["status"] not in TERMINAL_JOB_STATES:
            self.cancel_job(job_id)
            outcome["status"] = "timeout"
        return outcome

    def _project_context(self, project: Dict[str, Any]) -> Dict[str, Any]:
        assets = {
            asset["assetId"]: {
                "name": asset["name"],
                "kind": asset["kind"],
                "duration": asset.get("duration", 0),
            }
            for asset in project.get("assets", [])
        }
        clips = [
            {
                "clipId": clip["clipId"],
                "track": clip["track"],
                "asset": assets.get(clip.get("assetId"), {}).get("name"),
                "timelineStart": clip.get("timelineStart"),
                "duration": clip.get("duration"),
                "sourceStart": clip.get("sourceStart"),
                "sourceEnd": clip.get("sourceEnd"),
                "volume": clip.get("volume"),
                "text": clip.get("text"),
                "order": clip.get("order"),
                "speed": clip.get("speed", 1),
                "effects": clip.get("effects") or [],
                "transitionIn": clip.get("transitionIn"),
                "fromAsr": clip.get("generatedBy") == "offline_cpu_asr",
            }
            for clip in project.get("clips", [])
        ]
        # O que o copiloto "leu" do video: a transcricao offline, que mora em
        # clipes de texto marcados. Sem isso ele nao tem conteudo e acaba
        # pedindo o texto para o usuario.
        transcript = " ".join(
            str(clip.get("text") or "").strip()
            for clip in sorted(
                self._asr_captions(project),
                key=lambda item: _float(item.get("timelineStart"), 0.0),
            )
        ).strip()
        analysis = self.project_analysis(project["projectId"], project=project).get("analysis")
        if analysis:
            transcript = " ".join(str(segment.get("text") or "").strip() for segment in analysis.get("segments", []))
        # A biblioteca tambem e conteudo do projeto. Sem ela, o copiloto
        # olhava so para "clips" e respondia "o projeto esta vazio" para
        # quem tinha acabado de enviar o video — o arquivo estava la, so
        # nao tinha descido para a timeline.
        on_timeline = {
            clip.get("assetId") for clip in project.get("clips", []) if clip.get("assetId")
        }
        library = [
            {
                "assetId": asset.get("assetId"),
                "name": asset.get("name"),
                "kind": asset.get("kind"),
                "duration": asset.get("duration", 0),
                "hasAudio": bool(asset.get("hasAudio")),
                "onTimeline": asset.get("assetId") in on_timeline,
            }
            for asset in project.get("assets", [])
        ]
        return {
            "projectId": project["projectId"],
            "name": project["name"],
            "settings": project["settings"],
            "duration": self._timeline_duration(project),
            "hasTranscript": bool(transcript),
            "transcript": transcript[:6000],
            "clips": clips,
            "assets": library,
        }

    def _validate_assistant_actions(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise EditorSuiteError("LLM_INVALID_RESPONSE", "O copiloto retornou resposta invalida.", 502)
        raw_actions = payload.get("actions")
        if not isinstance(raw_actions, list) or len(raw_actions) > 20:
            raise EditorSuiteError("LLM_INVALID_RESPONSE", "A lista de acoes do copiloto e invalida.", 502)
        actions = []
        for raw in raw_actions:
            if not isinstance(raw, dict) or raw.get("type") not in ASSISTANT_ACTIONS:
                raise EditorSuiteError('LLM_INVALID_RESPONSE','A proposta contém uma ação inválida. Gere outra proposta.',502)
            try:
                actions.append(AssistantAction.model_validate(raw).model_dump(exclude_none=True))
            except ValueError as exc:
                raise EditorSuiteError('LLM_INVALID_RESPONSE','A proposta contém campos inválidos. Gere outra proposta.',502) from exc
        return {
            "reply": str(payload.get("reply") or "")[:4000],
            "summary": str(payload.get("summary") or "")[:1000],
            "actions": actions,
        }

    def _apply_assistant_actions(
        self,
        project: Dict[str, Any],
        actions: Iterable[Dict[str, Any]],
    ) -> Dict[str, Any]:
        from .assistant_edits import apply_actions_in_project
        return apply_actions_in_project(self,project,actions)

    def assist(self, project_id: str, spec: AssistantCreate, *, job_id: Optional[str] = None) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            context = self._project_context(project)
        models = self._ollama_models()
        model = spec.model if spec.model in models else ""
        if not model:
            preferred = os.environ.get("MAESTRO_EDITOR_LLM_MODEL", "").strip()
            default_order = (
                preferred,
                "qwen3.5:4b",
                "qwen3:4b",
                "gemma3:4b",
            )
            model = next((item for item in default_order if item and item in models), "")
            if not model:
                model = models[0] if models else ""
        if not model:
            raise EditorSuiteError(
                "OLLAMA_UNAVAILABLE",
                "Ollama esta offline ou nao possui um modelo instalado.",
                503,
            )
        schema = self._assistant_schema()
        system = (
            "Voce e o editor assistente do Pemara Maestro. Proponha apenas acoes do schema. "
            "Nunca invente clipId, arquivo, pessoa, caminho ou comando de sistema. "
            "O CapCut Local recebe o mesmo projeto, assets e timeline por manifesto; "
            "nao invente um formato paralelo. Voz cloud e Chatterbox so podem ser "
            "iniciados por uma acao explicita do usuario, nunca pelo copiloto. "
            "A trilha video e sequencial; move_clip nela usa order. "
            "Nas trilhas de audio/texto, move_clip usa start em segundos. "
            "Um projeto com 'assets' na biblioteca e 'clips' vazio NAO esta vazio: "
            "a midia existe e apenas nao desceu para a timeline. Nesse caso, "
            "transcreva/legendas a partir da biblioteca em vez de pedir midia "
            "ao usuario. "
            "Responda em portugues brasileiro, de forma curta e concreta."
        )
        user = (
            f"Projeto atual:\n{json.dumps(context, ensure_ascii=False)}\n\n"
            f"Pedido do usuario:\n{spec.instruction}\n\n"
            f"Schema obrigatorio:\n{json.dumps(schema, ensure_ascii=False)}"
        )
        request_payload = {
            "model": model,
            "stream": False,
            "think": False,
            "keep_alive": "90s",
            "format": schema,
            "options": {
                "temperature": 0,
                "num_ctx": 8192,
                "num_predict": 768,
            },
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        req = urllib.request.Request(
            f"{self.ollama_url}/api/chat",
            data=json.dumps(request_payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as response:
                result = json.loads(response.read().decode("utf-8"))
            content = ((result.get("message") or {}).get("content") or "").strip()
            proposal = self._validate_assistant_actions(json.loads(content))
        except urllib.error.HTTPError as exc:
            try:
                raw_error = exc.read().decode("utf-8", errors="replace")
                parsed_error = json.loads(raw_error)
                upstream_error = str(parsed_error.get("error") or raw_error).strip()
            except (OSError, json.JSONDecodeError, AttributeError):
                upstream_error = ""
            details = f"HTTP {exc.code}"
            if upstream_error:
                details = f"{details}: {upstream_error[:1800]}"
            raise EditorSuiteError(
                "OLLAMA_REQUEST_FAILED",
                "O modelo local recusou o pedido.",
                502,
                details,
            ) from exc
        except urllib.error.URLError as exc:
            raise EditorSuiteError("OLLAMA_UNAVAILABLE", "Ollama nao respondeu.", 503) from exc
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise EditorSuiteError(
                "LLM_INVALID_RESPONSE",
                "O copiloto retornou uma resposta que nao passou na validacao.",
                502,
            ) from exc
        response: Dict[str, Any] = {
            "ok": True,
            "model": model,
            "applied": False,
            "proposal": proposal,
        }
        if spec.apply and proposal["actions"]:
            applied=self.apply_assistant_proposal(project_id,AssistantApply(expectedRevision=spec.expectedRevision,
                actions=[AssistantAction.model_validate(action) for action in proposal['actions']]))
            response['project']=applied['project'];response['applied']=applied['applied']
        return response

    def apply_assistant_proposal(
        self,
        project_id: str,
        spec: AssistantApply,
    ) -> Dict[str, Any]:
        """Apply exactly the reviewed actions with one atomic revision."""
        self.validate_proposal_origin(project_id, spec)
        proposal = self._validate_assistant_actions(
            {
                "reply": "",
                "summary": "",
                "actions": [
                    action.model_dump(exclude_none=True)
                    for action in spec.actions
                ],
            }
        )
        if not proposal["actions"]:
            raise EditorSuiteError(
                "EMPTY_ASSISTANT_PROPOSAL",
                "A proposta revisada nao possui acoes aplicaveis.",
                422,
            )
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            from .assistant_edits import effective_edit_state
            before=_clone(project)
            updated = self._apply_assistant_actions(project, proposal["actions"])
            changed=effective_edit_state(self,before)!=effective_edit_state(self,updated)
            saved = self._save_project(updated) if changed else before
        return {
            "ok": True,
            "applied": changed,
            "actions": proposal["actions"],
            "project": self._decorate_project(saved),
        }
