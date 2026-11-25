"""Triagem local do copiloto; não lê credenciais nem chama serviços externos.

O Jev TypeSafe é usado pelo agente de desenvolvimento para revisar o editor.
Dentro do produto, esta camada aplica regras determinísticas locais.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Literal, Tuple

Complexity = Literal["trivial", "routine", "moderate", "architectural"]
Effort = Literal["standard", "high", "xhigh"]
Route = Literal["clarify", "transcribe_first", "verify", "direct"]

# Acoes que NAO exigem clipId existente (criam algo novo ou agem no projeto).
NO_CLIP_ACTIONS = frozenset({"add_text", "rename_project"})

# Orcamento de LLM por complexidade: (temperature, max_tokens, max_actions).
# trivial economiza VRAM/tempo; architectural libera teto total do schema (20).
BUDGETS: Dict[Complexity, Tuple[float, int, int]] = {
    "trivial": (0.0, 512, 3),
    "routine": (0.0, 768, 8),
    "moderate": (0.0, 1024, 12),
    "architectural": (0.0, 1536, 20),
}


@dataclass
class JevDecision:
    complexity: Complexity = "routine"
    confidence: float = 0.0
    needs_transcript: bool = False
    effort: Effort = "standard"
    high_risk: bool = False
    latency_ms: int = 0
    via: str = "local-rules"
    reason: str = ""
    # Roteamento pronto para o copiloto:
    route: Route = "direct"
    temperature: float = 0.0
    max_tokens: int = 768
    max_actions: int = 8
    short_circuit: bool = False
    vague: bool = False
    requires_review: bool = False
    judgments: dict = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def budget_for(complexity: Complexity) -> Tuple[float, int, int]:
    return BUDGETS.get(complexity, BUDGETS["routine"])


def _score(text: str, keys: Tuple[str, ...]) -> int:
    return sum(1 for k in keys if k in text)


_TRANSCRIPT_KEYS = (
    "legenda", "legendas", "transcrev", "transcri", "resum",
    "roteiro", "titulo", "título", "descrev", "descri", "narr",
)
_DESTRUCTIVE_KEYS = (
    "delet", "exclu", "apagar", "remover tudo", "limpar tudo",
    "limpar", "zerar", "descart",
)
_VISUAL_CLAIM_KEYS = (
    "pessoa", "cena", "aparece no video", "aparece no vídeo",
    "reconhec", "assistiu", "quem aparece", "o que aparece",
    "identific", "rosto",
)
_MULTI_KEYS = (
    "transic", "efeito", "velocidade", "speed", "split", "dividir",
    "multi", "sincron", "trilha", "integra", "migra", "todos os clipe",
    "todos os áudio", "todos os audio", "reorden",
)
_TRIVIAL_KEYS = (
    "renome", "volume", "nome do projeto", "titulo do projeto",
    "título do projeto", "aumentar volume", "abaixar volume",
)
_VAGUE = ("arruma", "melhora", "ajeita", "faz ai", "faz aí", "deixa bom")


def _fallback(instruction: str, reason: str, latency_ms: int = 0) -> JevDecision:
    """Heuristica local PT-BR: 0ms, custo zero, sem rede (padrao offline)."""
    raw = (instruction or "").strip()
    text = raw.lower()

    if not text:
        temp, tokens, actions = budget_for("trivial")
        return JevDecision(
            complexity="trivial", confidence=0.0, needs_transcript=False,
            effort="standard", high_risk=False, latency_ms=int(latency_ms),
            via="local-rules", reason=reason, route="clarify",
            temperature=temp, max_tokens=tokens, max_actions=actions,
            short_circuit=True, vague=True,
        )

    needs_transcript = _score(text, _TRANSCRIPT_KEYS) > 0
    destructive = _score(text, _DESTRUCTIVE_KEYS) > 0
    visual_claim = _score(text, _VISUAL_CLAIM_KEYS) > 0
    multi = _score(text, _MULTI_KEYS) > 0
    trivial_hit = _score(text, _TRIVIAL_KEYS) > 0
    vague = len(text.split()) <= 2 or any(k in text for k in _VAGUE)

    high_risk = bool(destructive or visual_claim or (needs_transcript and vague))

    if trivial_hit and not (needs_transcript or multi or destructive):
        complexity: Complexity = "trivial"
        effort: Effort = "standard"
    elif multi or needs_transcript:
        complexity = "moderate"
        effort = "high"
    elif high_risk or len(text.split()) > 40:
        complexity = "architectural"
        effort = "xhigh"
    elif vague:
        complexity = "routine"
        effort = "standard"
    else:
        complexity = "routine"
        effort = "standard"

    temp, tokens, actions = budget_for(complexity)
    if needs_transcript:
        route: Route = "transcribe_first"
    elif short_circuit_needed(high_risk, complexity):
        route = "verify"
    else:
        route = "direct"

    return JevDecision(
        complexity=complexity,
        confidence=0.0,  # Heurística local não tem confiança medida pelo modelo.
        needs_transcript=needs_transcript,
        effort=effort,
        high_risk=high_risk,
        latency_ms=int(latency_ms),
        via="local-rules",
        reason=reason,
        route=route,
        temperature=temp,
        max_tokens=tokens,
        max_actions=actions,
        short_circuit=False,
        vague=bool(vague and not needs_transcript),
        requires_review=bool(high_risk or (vague and not trivial_hit)),
    )


def short_circuit_needed(high_risk: bool, complexity: Complexity) -> bool:
    return bool(high_risk or complexity in ("moderate", "architectural"))


def triage_edit_request(instruction: str, *, context_summary: str = "",
                        timeout: float = 2.5) -> JevDecision:
    """Classifica localmente; argumentos legados não acionam rede nem credenciais."""
    del context_summary, timeout
    return _fallback(instruction, "local-rules")


def filter_hallucinated_actions(
    actions: list,
    known_clip_ids: set,
) -> Tuple[list, int]:
    """Remove acoes com clipId inexistente (fora NO_CLIP_ACTIONS).

    O `_apply_assistant_actions` ja ignora clipe ausente na hora de aplicar,
    mas a proposta continuava poluida. Aqui limpamos a proposta e contamos
    quantas foram descartadas para telemetria (`jev.dropped_invalid`).
    """
    kept = []
    dropped = 0
    for action in actions:
        if not isinstance(action, dict):
            dropped += 1
            continue
        kind = action.get("type")
        clip_id = action.get("clipId")
        if kind in NO_CLIP_ACTIONS:
            # Demais ações operam sobre clipes reais, mesmo que o schema
            # permita omitir clipId. Ausência também é uma proposta inválida.
            kept.append(action)
        elif str(clip_id) in known_clip_ids:
            kept.append(action)
        else:
            dropped += 1
    return kept, dropped
