"""Ponte entre o copiloto do editor e a camada de provedores de IA.

O `EditorSuite` original falava apenas com o Ollama. Esta subclasse redireciona
o copiloto para qualquer provedor configurado no assistente de instalação:
Ollama/LM Studio na sua GPU ou OpenAI, Claude, Gemini, Groq, OpenRouter,
DeepSeek e afins na nuvem. Toda a validação de ações continua a do núcleo.
"""

from __future__ import annotations

import json
import hashlib
import os
import logging
import threading
import time
from dataclasses import replace
from typing import Any, Dict, List

from config import is_configured, load_config
from editor_suite import AssistantCreate, EditorSuite, EditorSuiteError
from providers import CATALOG, BaseProvider, ProviderError, build_provider

try:
    from jev import filter_hallucinated_actions, triage_edit_request
except ImportError:  # rodando com backend/ fora do path raiz
    try:
        from backend.jev import (  # type: ignore[no-redef]
            filter_hallucinated_actions,
            triage_edit_request,
        )
    except ImportError:
        triage_edit_request = None  # type: ignore[assignment]
        filter_hallucinated_actions = lambda actions, known: (actions, 0)  # type: ignore[assignment]


def _provider_label(provider_id: str) -> str:
    """Rotulo humano do provedor ativo.

    A interface nao pode mais escrever "Ollama" no braco: nesta maquina o
    provedor e `local-openai` (llama.cpp). Quando o provedor nao esta no
    catalogo (endpoint proprio), mostramos o id em vez de mentir.
    """
    info = CATALOG.get(str(provider_id or "").strip().lower())
    if info and info.label:
        return info.label
    return str(provider_id or "").strip() or "IA local"


# 0.1: listar modelos custa ate 15 s num provedor de nuvem. Isso ficava no
# caminho do boot e o editor abria travado. Agora respondemos com o que esta
# em cache e sondamos em segundo plano.
MODEL_CACHE_TTL_SECONDS = 120.0

_copilot_log = logging.getLogger("pvs.copilot")


def _log_jev(
    instruction: str,
    jev_info: Dict[str, Any],
    *,
    model: str = "",
    kept: int = 0,
    tokens: int = 0,
    total_ms: int = 0,
    short_circuited: bool = False,
) -> None:
    """Uma linha estruturada por chamada em copilot.log: como medir o ganho.

    Compare antes/depois: `dropped_invalid` (alucinacoes barradas),
    `triage_ms` vs `total_ms` (custo da triagem), `tokens` (teto aplicado).
    Nunca quebra o fluxo: tudo em try/except e sem dados do projeto.
    """
    try:
        _copilot_log.info(
            "jev via=%s route=%s complexity=%s conf=%.2f triage_ms=%s "
            "total_ms=%s model=%s tokens=%s kept=%s dropped=%s trunc=%s "
            "short=%s instr=%r",
            jev_info.get("via"),
            jev_info.get("route"),
            jev_info.get("complexity"),
            float(jev_info.get("confidence") or 0),
            jev_info.get("latency_ms"),
            total_ms,
            model,
            tokens,
            kept,
            jev_info.get("dropped_invalid", 0),
            jev_info.get("truncated", 0),
            short_circuited,
            (instruction or "")[:120],
        )
    except Exception:
        pass

SYSTEM_PROMPT = (
    "Voce e o assistente de edicao da Pemara. PROPOE alteracoes para revisao; nada foi aplicado ainda. "
    "Use a transcricao e os metadados fornecidos. Nomes de arquivos nao provam o conteudo das cenas. "
    "Voce nao recebeu imagens do video: nao afirme que assistiu ou reconheceu pessoas/cenas. "
    "Quando faltar informacao essencial, explique o limite e nao invente falas nem fatos. "
    "Nunca invente clipId, arquivo, pessoa, caminho ou comando de sistema. "
    "Acoes: rename_project, trim_clip, move_clip, set_volume, delete_clip, "
    "add_text, split_clip, set_speed, add_transition, clear_transition, "
    "set_effect, clear_effects, reorder_clip. "
    "add_transition: apenas trilha video, com transitionType e "
    "transitionDuration (0,2 a 2 segundos). "
    "set_effect: effectType (brightness, contrast, saturation, temperature, "
    "blur, vignette) e effectValue. "
    "split_clip: atSeconds medido a partir do inicio do clipe. "
    "set_speed: 0,25 a 4 (1 = normal). "
    "Para pedido de legenda, descricao, titulo ou roteiro: escreva o texto "
    "voce mesmo (use transcript quando existir) e crie clipes de texto com "
    "add_text, cada um com start e duration em segundos, sem sobrepor o que "
    "ja existe na trilha de texto. "
    "A trilha video tem POSICAO LIVRE: move_clip usa start em segundos tambem "
    "nela, e um clipe pode ficar solto (com vazio antes ou depois). "
    "reorder_clip e a unica acao que reencadeia a V1: ela usa order (indice "
    "de destino) e encosta os clipes um no outro, apagando os vazios. "
    "Nas trilhas de audio e texto, move_clip usa start em segundos. "
    "Responda em portugues brasileiro com reply de no maximo duas frases "
    "dizendo o que propoe e por que."
)


class AiNotConfigured(EditorSuiteError):
    def __init__(self) -> None:
        super().__init__(
            "AI_NOT_CONFIGURED",
            "A IA ainda nao foi configurada. Abra o assistente de instalacao.",
            409,
        )


class PemaraEditorSuite(EditorSuite):
    """EditorSuite com copiloto ligado à camada de provedores."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._model_cache_lock = threading.RLock()
        self._model_cache: Dict[str, Any] = {
            "models": [],
            "at": 0.0,
            "refreshing": False,
            "context": None,
            "state": "unknown",
        }

    def _ensure_model_context(self, config=None):
        config = config or load_config()
        ai = config.ai
        key = (ai.mode, ai.provider, ai.base_url.rstrip('/'),
               hashlib.sha256(str(ai.api_key or os.environ.get('PEMARA_EDITOR_API_KEY','')).encode()).digest())
        with self._model_cache_lock:
            if self._model_cache.get('config_key') != key:
                self._model_cache.update(context=object(),config_key=key,models=[],at=0.0,refreshing=False,
                                         state='disabled' if ai.mode=='none' else 'unknown')
            return self._model_cache['context']

    def _cached_models(self) -> List[str]:
        self._ensure_model_context()
        with self._model_cache_lock:
            return list(self._model_cache["models"])

    def _refresh_models_async(self, config=None) -> None:
        """Sonda o provedor numa thread; nunca bloqueia quem perguntou."""
        config = config or load_config()
        context = self._ensure_model_context(config)
        if config.ai.mode == 'none':
            return
        settings = replace(config.ai)
        with self._model_cache_lock:
            if self._model_cache["refreshing"]:
                return
            self._model_cache["refreshing"] = True
            self._model_cache['state'] = 'checking'

        def worker() -> None:
            try:
                try:
                    inventory = build_provider(settings).model_inventory(timeout=15)
                    models = inventory['models']
                    state = 'catalog' if inventory['source']=='catalog' else ('listed' if models else 'empty')
                except Exception:
                    models = []
                    state = 'unavailable'
                with self._model_cache_lock:
                    if self._model_cache['context'] == context:
                        self._model_cache.update(models=list(models),at=time.time(),state=state)
            finally:
                with self._model_cache_lock:
                    if self._model_cache['context'] == context:
                        self._model_cache["refreshing"] = False

        try:
            threading.Thread(target=worker,name="pemara-model-probe",daemon=True).start()
        except RuntimeError:
            with self._model_cache_lock:
                if self._model_cache['context'] == context:
                    self._model_cache.update(refreshing=False,state='unavailable',models=[],at=time.time())

    def _probe_models_now(self, timeout: float = 15.0, config=None) -> List[str]:
        """Sondagem sincrona, usada pelo copiloto (que precisa da resposta)."""
        config = config or load_config()
        context = self._ensure_model_context(config)
        if config.ai.mode == 'none':
            return []
        try:
            inventory = build_provider(replace(config.ai)).model_inventory(timeout=timeout)
            models = inventory['models']
            state = 'catalog' if inventory['source']=='catalog' else ('listed' if models else 'empty')
        except (ProviderError, EditorSuiteError):
            models = []
            state = 'unavailable'
        with self._model_cache_lock:
            if self._model_cache['context'] != context:
                return []
            self._model_cache.update(models=list(models),at=time.time(),state=state)
            return list(self._model_cache["models"])

    def validate_assistant_enabled(self):
        """No job, autonomous worker or local triage is dispatched in manual mode."""
        config = load_config()
        if config.ai.mode == "none":
            raise EditorSuiteError(
                "AI_DISABLED",
                "A IA está desligada. Para usar o copiloto, "
                "escolha um provedor em Configurações.",
                409,
            )
        return config

    def start_assistant(self, project_id, spec):
        config=self.validate_assistant_enabled()
        spec=self._seal_assistant_request(spec,config)
        return super().start_assistant(project_id, spec)

    def _seal_assistant_request(self,spec,config):
        from assistant_transport import context_token
        token=context_token(config.ai)
        if spec.providerContextToken and spec.providerContextToken!=token:
            raise EditorSuiteError('PROVIDER_CHANGED','O provedor ou modelo mudou. Confira o destino e envie um novo pedido.',409)
        return spec.model_copy(update={'providerContextToken':token})

    def assistant_data_disclosure(self,token=None):
        from assistant_transport import describe
        config=load_config();disclosure=describe(config.ai)
        if token and token!=disclosure['contextToken']:
            raise EditorSuiteError('PROVIDER_CHANGED','O destino da IA mudou. Confira e envie novamente.',409)
        return disclosure

    def _provider(self) -> BaseProvider:
        config = self.validate_assistant_enabled()
        if not is_configured(config):
            raise AiNotConfigured()
        return build_provider(config.ai)

    def _ollama_models(self, config=None) -> List[str]:
        """Modelos disponíveis no provedor ativo (local ou nuvem).

        0.1: devolve o cache na hora e atualiza em segundo plano. Nunca
        deixa quem chamou esperando a rede.
        """
        config = config or load_config()
        self._ensure_model_context(config)
        if config.ai.mode == 'none':
            return []
        with self._model_cache_lock:
            cached = list(self._model_cache["models"])
            age = time.time() - float(self._model_cache["at"] or 0.0)
            refreshing = bool(self._model_cache["refreshing"])
        if not refreshing and age > MODEL_CACHE_TTL_SECONDS:
            self._refresh_models_async(config)
        return cached

    def assist(self, project_id: str, spec: AssistantCreate, *, job_id=None) -> Dict[str, Any]:
        config=self.validate_assistant_enabled()
        spec=self._seal_assistant_request(spec,config)
        assist_start = time.time()
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            revision = int(project["revision"])
        # Triagem determinística local, sem credenciais e sem rede. O
        # resultado traz roteamento e limites; nunca bloqueia o fluxo.
        jev_info: Dict[str, Any] = {"via": "off"}
        jev_decision = None
        if triage_edit_request is not None:
            try:
                ctx = self._project_context(project)
                summary = (
                    f"clips={len(ctx.get('clips', []))} "
                    f"assets={len(ctx.get('assets', []))} "
                    f"hasTranscript={bool(ctx.get('hasTranscript'))} "
                    f"duration={ctx.get('duration')}"
                )
                jev_decision = triage_edit_request(
                    spec.instruction, context_summary=summary
                )
                jev_info = jev_decision.to_dict()
            except Exception:
                jev_info = {"via": "local-rules", "reason": "triage-exception"}
        # Rede fora do lock: a edição e o cancelamento continuam disponíveis.
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, revision)
            if job_id and self.job_service.is_canceled(job_id):
                raise EditorSuiteError("JOB_CANCELED", "Pedido cancelado.", 409)
            requires_review = bool(jev_decision is None or jev_decision.requires_review
                                   or jev_decision.high_risk)
            jev_needs_transcript = bool(
                jev_decision.needs_transcript if jev_decision else False
            )
            jev_high_risk = bool(
                jev_decision.high_risk if jev_decision else False
            )
            jev_budget_tokens = int(
                jev_decision.max_tokens if jev_decision else 1024
            )
            jev_max_actions = int(
                jev_decision.max_actions if jev_decision else 20
            )
            # Pedido vazio/vago demais: responde sem chamar o LLM (economiza
            # segundos de GPU e VRAM). Mantem revision/sourceRevision p/ o front.
            if jev_decision is not None and jev_decision.short_circuit:
                _log_jev(
                    spec.instruction,
                    jev_info,
                    total_ms=int((time.time() - assist_start) * 1000),
                    short_circuited=True,
                )
                return {
                    "ok": True,
                    "model": "",
                    "applied": False,
                    "sourceRevision": revision,
                    "autoCaptions": {},
                    "proposal": {
                        "reply": "Pode descrever o que quer mudar? Ex.: "
                        "\"aumentar o volume\", \"colocar legenda\", "
                        "\"dividir o clipe ao meio\".",
                        "summary": "Pedido vago: sem acoes.",
                        "actions": [],
                    },
                    "jev": jev_info,
                }
            # Consulta sem efeito colateral na timeline; a transcricao fica
            # separada e vinculada a revisao do projeto.
            needs_transcript = (
                self._wants_captions(spec.instruction)
                or jev_needs_transcript
            ) and not self._project_context(project).get("hasTranscript")
            context = {} if needs_transcript else self._project_context(project)

        auto_captions: Dict[str, Any] = {}
        if needs_transcript:
            auto_captions = self._auto_transcribe(project_id, revision, parent_job_id=job_id)
            with self.lock:
                project = self._load_project(project_id)
                context = self._project_context(project)
        if job_id and self.job_service.is_canceled(job_id):
            raise EditorSuiteError("JOB_CANCELED", "Pedido cancelado.", 409)

        provider = build_provider(replace(config.ai))
        # Aqui a lista e realmente necessaria: sem ela nao ha modelo para
        # chamar. Se o cache ainda esta vazio, esperamos uma vez so.
        models = self._ollama_models(config) or self._probe_models_now(config=config)
        if spec.model and spec.model not in models:
            raise EditorSuiteError("MODEL_UNAVAILABLE", "O modelo selecionado nao esta disponivel. Atualize os recursos.", 422)
        model = spec.model if spec.model in models else ""
        if not model:
            model = config.ai.model if config.ai.model in models else ""
        if not model:
            model = models[0] if models else ""
        if not model:
            raise EditorSuiteError("MODEL_UNAVAILABLE", "Nenhum modelo disponivel no provedor configurado.", 503)
        # Copia por chamada: respeita a escolha sem alterar a configuracao global.
        # Teto de tokens da triagem: trivial usa 512 (economiza VRAM/tempo),
        # routine 768, moderate 1024, architectural 1536. Nunca amplia o que o
        # usuario configurou, so reduz. Alto risco força temperatura 0.
        try:
            configured_tokens = int(provider.settings.max_tokens or 1024)
        except (TypeError, ValueError):
            configured_tokens = 1024
        capped_tokens = max(128, min(configured_tokens, jev_budget_tokens))
        forced_temp = 0.0 if jev_high_risk else None
        provider.settings = replace(
            provider.settings,
            model=model,
            max_tokens=capped_tokens,
            **(
                {"temperature": forced_temp}
                if forced_temp is not None
                else {}
            ),
        )
        if job_id:
            self._update_job(job_id, progress=60, message="Preparando alteracoes para voce revisar.")

        schema = self._assistant_schema()
        if jev_decision is not None and jev_decision.complexity == "trivial":
            # Pedido trivial nao precisa da timeline inteira: corta contexto
            # para responder mais rapido e gastar menos tokens.
            try:
                context = dict(context)
                if isinstance(context.get("clips"), list):
                    context["clips"] = context["clips"][:10]
                if isinstance(context.get("transcript"), str):
                    context["transcript"] = context["transcript"][:1000]
            except Exception:
                pass
        guard = (
            "\n\nREGRA EXTRA (triagem de risco): este pedido foi marcado como "
            "alto risco de alucinacao. So use clipId que exista no contexto. "
            "Se o clipe nao existir, nao invente: devolva actions=[]."
            if jev_high_risk
            else ""
        )
        user = (
            f"Projeto atual:\n{json.dumps(context, ensure_ascii=False)}\n\n"
            f"Pedido do usuario:\n{spec.instruction}{guard}\n\n"
            f"Schema obrigatorio (responda apenas JSON valido):\n{json.dumps(schema, ensure_ascii=False)}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]

        try:
            self._seal_assistant_request(spec,self.validate_assistant_enabled())
            if job_id and self.job_service.is_canceled(job_id):
                raise EditorSuiteError('JOB_CANCELED','Pedido cancelado antes do envio ao provedor.',409)
            raw = provider.chat_json(messages)
            proposal = self._validate_assistant_actions(raw)
        except ProviderError as exc:
            raise EditorSuiteError(exc.code, exc.message, 502, exc.details) from exc

        # Pos-filtro anti-alucinacao: descarta acoes com clipId inexistente e
        # limita ao teto da triagem. O apply ja ignorava clipe ausente, mas a
        # proposta continuava poluida; agora a resposta vem limpa + telemetria.
        dropped_invalid = 0
        truncated = 0
        try:
            known_ids = {
                str(c.get("clipId"))
                for c in (project.get("clips") or [])
                if c.get("clipId")
            }
            cleaned, dropped_invalid = filter_hallucinated_actions(
                proposal.get("actions") or [], known_ids
            )
            if len(cleaned) > jev_max_actions:
                truncated = len(cleaned) - jev_max_actions
                cleaned = cleaned[:jev_max_actions]
            proposal = dict(proposal, actions=cleaned)
            jev_info = dict(
                jev_info,
                dropped_invalid=int(dropped_invalid),
                truncated=int(truncated),
            )
        except Exception:
            requires_review = True

        _log_jev(
            spec.instruction,
            jev_info,
            model=model or getattr(provider.settings, "model", ""),
            kept=len(proposal.get("actions") or []),
            tokens=capped_tokens,
            total_ms=int((time.time() - assist_start) * 1000),
        )

        response: Dict[str, Any] = {
            "ok": True,
            "model": model or getattr(provider.settings, "model", ""),
            "applied": False,
            "sourceRevision": revision,
            "autoCaptions": auto_captions,
            "requiresReview": bool(requires_review or dropped_invalid or truncated),
            "reviewMessage": "Revise a proposta antes de aplicar: a interpretação exige conferência."
                if requires_review or dropped_invalid or truncated else "",
            "proposal": proposal,
            "jev": jev_info,
        }
        if spec.apply and proposal["actions"] and not response["requiresReview"]:
            from editor_suite import AssistantApply,AssistantAction
            applied=self.apply_assistant_proposal(project_id,AssistantApply(expectedRevision=revision,
                actions=[AssistantAction.model_validate(action) for action in proposal['actions']]))
            response['project']=applied['project'];response['applied']=applied['applied']
        return response

    def capabilities(self) -> Dict[str, Any]:
        payload = super().capabilities()
        config = load_config()
        self._ensure_model_context(config)
        configured = is_configured(config) and config.ai.mode != "none"
        models = self._ollama_models(config) if configured else []
        with self._model_cache_lock:
            probing = bool(self._model_cache["refreshing"])
            connection_state = self._model_cache.get('state','unknown')
        payload["assistant"] = {
            "configured": configured,
            "disabled": config.ai.mode == "none",
            "mode": config.ai.mode,
            "provider": config.ai.provider,
            # A interface mostra este rotulo no lugar do "Ollama" fixo.
            "providerLabel": _provider_label(config.ai.provider),
            "providerKind": getattr(
                CATALOG.get(str(config.ai.provider or "").strip().lower()),
                "kind",
                "local" if config.ai.mode == "local" else "cloud",
            ),
            "baseUrl": config.ai.base_url,
            "model": config.ai.model,
            "ollama": config.ai.provider in ("ollama", "lmstudio"),
            "models": models,
            "defaultModel": config.ai.model or (models[0] if models else ""),
            # A interface usa isto para saber que deve perguntar de novo.
            "probing": probing,
            "connectionState": connection_state if configured else 'disabled',
            "modelListingIsGenerationProof": False,
        }
        payload["setup"] = {"initialized": config.initialized, "configured": configured}
        payload["jev"] = {
            # A classificação do copiloto roda localmente e não lê chaves.
            "enabled": True,
            "via": "local-rules",
        }
        payload.setdefault("tools", {})["containers"] = sorted(
            ["mp4", "mov", "mkv", "webm", "gif", "mp3", "wav"]
        )
        return payload
