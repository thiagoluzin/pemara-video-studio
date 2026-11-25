"""Camada de provedores de IA do editor.

Um unico contrato atende IA local (Ollama, LM Studio) e nuvem paga
(OpenAI, Anthropic/Claude, Google Gemini, Groq, OpenRouter, DeepSeek,
Together). Tudo via urllib, sem dependencias extras.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from config import AiSettings
from provider_responses import MAX_RESPONSE_BYTES, ResponseError, parse_chat_response

DEFAULT_TIMEOUT = 180


class _NoProviderRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Não encaminhar a credencial de uma ponte local para outro endereço.
        return None


def _safe_detail(text: str, url: str, headers: dict) -> str:
    secrets = []
    for name, value in headers.items():
        if name.lower() in ("authorization", "x-api-key", "api-key") and value:
            secrets.append(str(value))
            if str(value).lower().startswith("bearer "):
                secrets.append(str(value)[7:])
    for name, value in urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query):
        if name.lower() in ("key", "api_key", "apikey", "access_token") and value:
            secrets.append(value)
    for secret in sorted(set(secrets), key=len, reverse=True):
        text = text.replace(secret, "[credencial ocultada]")
    return text


class ProviderError(RuntimeError):
    """Falha ao falar com um provedor de IA."""

    def __init__(self, code: str, message: str, details: str = "", *, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.status = status
        self.retryable = status == 429 or (status is not None and status >= 500) or code in ("OFFLINE", "TIMEOUT")


@dataclass
class ProviderInfo:
    id: str
    label: str
    kind: str  # "local" | "cloud"
    base_url: str
    models: List[str] = field(default_factory=list)
    needs_key: bool = True
    note: str = ""
    # Tier gratuito: o que o cliente ganha sem pagar nada. Serve para ordenar a
    # lista e para avisar antes de ele criar a conta.
    free: bool = False
    free_note: str = ""
    # Onde pegar a chave. Sem isso o leigo trava na primeira tela.
    key_url: str = ""
    # P396: capacidades de geração de mídia. Padrão False — a existência do
    # adaptador nunca habilita uma capacidade por si só.
    imageGeneration: bool = False
    videoGeneration: bool = False
    voiceGeneration: bool = False


# Catalogo de provedores conhecidos. "custom" permite qualquer endpoint
# compativel com a API da OpenAI.
#
# Ordem importa: os locais vem primeiro e, entre os de nuvem, os que tem tier
# gratuito util vem antes dos pagos. O assistente usa a primeira opcao como
# padrao, entao o cliente cai no caminho que nao custa nada.
CATALOG: Dict[str, ProviderInfo] = {
    "ollama": ProviderInfo(
        id="ollama", label="Ollama (local, na sua placa de vídeo)", kind="local",
        base_url="http://127.0.0.1:11434", needs_key=False,
        note="Roda na sua GPU. Requer o Ollama instalado e um modelo baixado.",
    ),
    "lmstudio": ProviderInfo(
        id="lmstudio", label="LM Studio (local)", kind="local",
        base_url="http://127.0.0.1:1234/v1", needs_key=False,
        note="Servidor local compatível com a API da OpenAI.",
    ),
    "local-openai": ProviderInfo(
        id="local-openai", label="Servidor local (llama.cpp / Hermes / KoboldCpp)", kind="local",
        base_url="http://127.0.0.1:8080/v1", needs_key=False,
        note="Qualquer servidor local com a API da OpenAI. Não precisa de chave.",
    ),
    # --- Nuvem com tier gratuito aproveitavel (ordem de preferencia) ---
    "groq": ProviderInfo(
        id="groq", label="Groq — grátis e o mais rápido", kind="cloud",
        base_url="https://api.groq.com/openai/v1",
        models=["llama-3.3-70b-versatile", "llama-3.1-8b-instant",
                "qwen/qwen3-32b", "openai/gpt-oss-120b"],
        free=True,
        free_note="Plano gratuito sem cartão de crédito: cerca de 30 requisições por "
                  "minuto e 100 mil a 500 mil tokens por dia, dependendo do modelo. "
                  "É o tier gratuito mais estável hoje.",
        key_url="https://console.groq.com/keys",
        note="Responde em menos de um segundo. Modelos abertos (Llama, Qwen). "
             "O plano gratuito tem limite diário — para uso intenso, é pago.",
    ),
    "gemini": ProviderInfo(
        id="gemini", label="Google Gemini — grátis", kind="cloud",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        models=["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
        free=True,
        free_note="Plano gratuito sem cartão, mas o Google cortou as cotas em 50% a 80% "
                  "no fim de 2025. Ainda serve para uso leve, com limite por minuto e por dia.",
        key_url="https://aistudio.google.com/apikey",
        note="Melhor qualidade de texto em português entre os gratuitos.",
    ),
    "cerebras": ProviderInfo(
        id="cerebras", label="Cerebras — grátis, cota diária alta", kind="cloud",
        base_url="https://api.cerebras.ai/v1",
        models=["llama3.1-8b", "llama-3.3-70b", "qwen-3-235b-a22b-instruct-2507",
                "gpt-oss-120b"],
        free=True,
        free_note="Cerca de 1 milhão de tokens por dia no plano gratuito — a maior cota "
                  "gratuita conhecida. Os termos mudam com frequência; vale conferir.",
        key_url="https://cloud.cerebras.ai",
        note="Inferência muito rápida. Termos do tier gratuito mudam bastante.",
    ),
    "nvidia": ProviderInfo(
        id="nvidia", label="NVIDIA NIM (build.nvidia.com)", kind="cloud",
        base_url="https://integrate.api.nvidia.com/v1",
        models=["meta/llama-3.3-70b-instruct", "nvidia/llama-3.3-nemotron-super-49b-v1",
                "mistralai/mistral-nemotron", "qwen/qwen2.5-coder-32b-instruct"],
        free=True,
        free_note="Não pede cartão, mas o acesso gratuito é para PROTOTIPAGEM e gira em "
                  "torno de 1.000 créditos iniciais (cerca de 40 requisições por minuto). "
                  "Acaba. A própria NVIDIA não publica a cota de forma clara — não conte "
                  "com isso para uso contínuo do cliente.",
        key_url="https://build.nvidia.com/settings/api-keys",
        note="Serve para testar, não para operar. O crédito inicial se esgota e não há "
             "renovação automática. Se o cliente depender disso, ele para de funcionar.",
    ),
    "mistral": ProviderInfo(
        id="mistral", label="Mistral AI", kind="cloud",
        base_url="https://api.mistral.ai/v1",
        models=["mistral-large-latest", "mistral-small-latest", "codestral-latest"],
        free=True,
        free_note="O antigo plano gratuito (2 req/min, 1 bi de tokens/mês) foi substituído "
                  "por cerca de US$ 10/mês em créditos. Trate como pago com bônus inicial.",
        key_url="https://console.mistral.ai/api-keys",
        note="Modelos europeus, bons em multilíngue.",
    ),
    "openrouter": ProviderInfo(
        id="openrouter", label="OpenRouter — muitos modelos, um chave só", kind="cloud",
        base_url="https://openrouter.ai/api/v1",
        models=["deepseek/deepseek-chat", "meta-llama/llama-3.3-70b-instruct",
                "google/gemini-2.5-flash", "openai/gpt-4o-mini"],
        free=True,
        free_note="Atenção: o plano gratuito caiu para cerca de 50 requisições por DIA. "
                  "Serve para testar, não para o cliente trabalhar.",
        key_url="https://openrouter.ai/keys",
        note="Uma chave dá acesso a dezenas de modelos. Os modelos marcados com :free "
             "têm limite diário baixo.",
    ),
    "cloudflare": ProviderInfo(
        id="cloudflare", label="Cloudflare Workers AI", kind="cloud",
        base_url="https://api.cloudflare.com/client/v4/accounts/SEU_ACCOUNT_ID/ai/v1",
        models=["@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                "@cf/qwen/qwen3-30b-a3b-fp8"],
        free=True,
        free_note="Cerca de 10 mil Neurons por dia no plano gratuito. Em setembro de 2026 "
                  "o serviço foi reestruturado e alguns modelos passaram a exigir plano pago.",
        key_url="https://dash.cloudflare.com/profile/api-tokens",
        note="Precisa trocar SEU_ACCOUNT_ID no endereço pelo ID da conta Cloudflare.",
    ),
    # --- Nuvem paga ---
    "openai": ProviderInfo(
        id="openai", label="OpenAI (GPT)", kind="cloud",
        base_url="https://api.openai.com/v1",
        models=["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"],
        key_url="https://platform.openai.com/api-keys",
        note="Pago por uso. Sem tier gratuito desde que os créditos de teste acabaram.",
    ),
    "anthropic": ProviderInfo(
        id="anthropic", label="Anthropic (Claude)", kind="cloud",
        base_url="https://api.anthropic.com/v1",
        models=["claude-sonnet-4-5", "claude-haiku-4-5", "claude-opus-4-1"],
        key_url="https://console.anthropic.com/settings/keys",
        note="Pago por uso. Excelente em texto longo, sem opção gratuita.",
    ),
    "deepseek": ProviderInfo(
        id="deepseek", label="DeepSeek — barato", kind="cloud",
        base_url="https://api.deepseek.com/v1",
        models=["deepseek-chat", "deepseek-reasoner"],
        key_url="https://platform.deepseek.com/api_keys",
        note="Não é gratuito, mas é o mais barato por token entre os pagos. Bom para "
             "quem quer previsibilidade de custo.",
    ),
    "xai": ProviderInfo(
        id="xai", label="xAI (Grok)", kind="cloud",
        base_url="https://api.x.ai/v1",
        models=["grok-4", "grok-4-fast", "grok-3-mini"],
        key_url="https://console.x.ai",
        note="Créditos de boas-vindas, sem tier gratuito contínuo.",
    ),
    "qwen": ProviderInfo(
        id="qwen", label="Alibaba Qwen (DashScope)", kind="cloud",
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        models=["qwen-plus", "qwen-max", "qwen-turbo", "qwen3-235b-a22b"],
        key_url="https://bailian.console.alibabacloud.com",
        note="Família Qwen, muito boa em português. Tem cota gratuita de boas-vindas.",
    ),
    "zhipu": ProviderInfo(
        id="zhipu", label="Zhipu GLM", kind="cloud",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        models=["glm-4.5", "glm-4.5-flash", "glm-4-flash"],
        key_url="https://open.bigmodel.cn/usercenter/apikeys",
        note="O modelo glm-4.5-flash costuma ser liberado sem custo.",
    ),
    "moonshot": ProviderInfo(
        id="moonshot", label="Moonshot (Kimi)", kind="cloud",
        base_url="https://api.moonshot.cn/v1",
        models=["kimi-k2-0905-preview", "moonshot-v1-8k"],
        key_url="https://platform.moonshot.cn/console/api-keys",
        note="Contexto longo. Créditos iniciais gratuitos.",
    ),
    "together": ProviderInfo(
        id="together", label="Together AI", kind="cloud",
        base_url="https://api.together.xyz/v1",
        models=["meta-llama/Llama-3.3-70B-Instruct-Turbo",
                "Qwen/Qwen2.5-72B-Instruct-Turbo"],
        key_url="https://api.together.xyz/settings/api-keys",
        note="Modelos abertos hospedados, pago por uso.",
    ),
    "custom": ProviderInfo(
        id="custom", label="Outro endpoint compatível com OpenAI", kind="cloud",
        base_url="", needs_key=True,
        note="Cole a URL base (ex.: https://meu-servidor/v1) e a chave, se exigir. "
             "Serve para servidores próprios, proxies e provedores novos.",
    ),
    "dsh": ProviderInfo(
        id="dsh", label="dsh Our Free Model — ponte para IA online", kind="cloud",
        base_url="http://127.0.0.1:18899/v1", needs_key=True,
        voiceGeneration=True,
        note="No dsh, ative Our Free Model → Local forward e copie o endereço e a chave. "
             "A porta pode mudar. Clique em Atualizar para consultar os modelos atuais. "
             "Os pedidos são enviados aos provedores online do dsh; alguns podem registrar o conteúdo. "
             "Disponibilidade, gratuidade e limites dependem do provedor escolhido.",
    ),
}

# Provedores que valem a pena recomendar a um cliente que nao quer pagar nada.
# A ordem e a preferencia, do melhor para o pior.
FREE_CLOUD_RANKING = ("groq", "gemini", "cerebras", "nvidia", "mistral", "openrouter")


def list_providers() -> List[Dict[str, Any]]:
    """Catalogo para o assistente: locais primeiro, depois os gratuitos.

    A ordenacao nao e cosmetica: o assistente usa o primeiro item como padrao,
    entao o cliente cai naturalmente numa opcao que nao custa nada.
    """
    items = [
        {
            "id": info.id,
            "label": info.label,
            "kind": info.kind,
            "baseUrl": info.base_url,
            "models": list(info.models),
            "needsKey": info.needs_key,
            "note": info.note,
            "free": info.free,
            "freeNote": info.free_note,
            "keyUrl": info.key_url,
        }
        for info in CATALOG.values()
    ]
    items.sort(key=lambda item: 0 if item["kind"] == "local" else (1 if item["free"] else 2))
    return items


def recommended_cloud() -> List[Dict[str, Any]]:
    """Sugestoes de nuvem na ordem em que valem a pena, do melhor para o pior."""
    found = []
    for provider_id in FREE_CLOUD_RANKING:
        info = CATALOG.get(provider_id)
        if info:
            found.append(
                {
                    "id": info.id,
                    "label": info.label,
                    "freeNote": info.free_note,
                    "keyUrl": info.key_url,
                }
            )
    return found


# Portas onde servidores locais de IA costumam aparecer.
LOCAL_AI_PORTS = (8080, 1234, 8000, 5000, 8081, 11434)


def _short_model_name(raw: str) -> str:
    """De um caminho/nome longo, extrai algo legível para mostrar ao usuário."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    for sufixo in (".gguf", ".GGUF"):
        if name.endswith(sufixo):
            name = name[: -len(sufixo)]
    return name


def _probe_port(
    porta: int, timeout: int, include_empty: bool = False
) -> Optional[Dict[str, Any]]:
    """Sonda uma porta. Ollama primeiro (/api/tags), depois OpenAI (/v1/models).

    `models` traz os identificadores **crus**, exatamente como o servidor os
    aceita em `chat/completions`. Num llama.cpp o id e o caminho completo do
    `.gguf`, e mandar o nome curto faz a requisicao falhar — por isso o nome
    bonito vai em `modelLabels`, alinhado por indice com `models`. Quem salva
    usa `models`; quem desenha a tela usa `modelLabels`.

    Com `include_empty=True` devolve tambem servidor que responde mas nao tem
    modelo nenhum baixado. E o caso do Ollama recem-instalado, e sem isso o
    assistente so consegue dizer "nao encontrei nada" quando o problema real e
    "encontrei o Ollama, falta baixar um modelo".
    """
    base = f"http://127.0.0.1:{porta}"

    # --- Ollama ---------------------------------------------------------
    # Se `/api/tags` responde, a porta E um Ollama e nao vale seguir para
    # `/v1/models`: o proprio Ollama tambem atende esse caminho, e o servidor
    # sairia rotulado como "local-openai", que e falso.
    try:
        tags = _http_json(f"{base}/api/tags", method="GET", timeout=timeout)
    except Exception:  # noqa: BLE001
        pass
    else:
        modelos = sorted(
            str(m.get("name")) for m in (tags.get("models") or []) if m.get("name")
        )
        if modelos or include_empty:
            return {
                "provider": "ollama",
                "baseUrl": base,
                "models": modelos,
                # No Ollama o proprio id (`qwen3:4b`) ja e legivel.
                "modelLabels": list(modelos),
                "label": f"Ollama na porta {porta}",
            }
        return None

    # --- Servidor compativel com a API da OpenAI ------------------------
    try:
        payload = _http_json(f"{base}/v1/models", method="GET", timeout=timeout)
    except Exception:  # noqa: BLE001
        return None
    pares: List[tuple] = []
    for item in payload.get("data") or payload.get("models") or []:
        ident = str(item.get("id") or item.get("model") or item.get("name") or "")
        if ident:
            pares.append((ident, _short_model_name(ident)))
    pares.sort(key=lambda par: par[1].casefold())
    if pares or include_empty:
        return {
            "provider": "local-openai",
            "baseUrl": f"{base}/v1",
            "models": [par[0] for par in pares],
            "modelLabels": [par[1] for par in pares],
            "label": f"Servidor OpenAI-compatível na porta {porta}",
        }
    return None


def detect_local_servers(
    timeout: int = 2, include_empty: bool = False
) -> List[Dict[str, Any]]:
    """Procura servidores de IA locais ativos nas portas mais comuns.

    As portas sao sondadas em paralelo: sondar em serie podia levar dezenas de
    segundos quando alguma porta aceita a conexao e fica sem responder.

    `include_empty=True` inclui servidor vivo sem modelo baixado (ver
    `_probe_port`), para o assistente poder explicar o que falta.

    Cada item tem `provider`, `baseUrl`, `label`, `models` (ids crus, prontos
    para salvar) e `modelLabels` (os mesmos, so que legiveis, para a tela).
    """
    from concurrent.futures import ThreadPoolExecutor

    encontrados: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=len(LOCAL_AI_PORTS)) as pool:
        for resultado in pool.map(
            lambda p: _probe_port(p, timeout, include_empty), LOCAL_AI_PORTS
        ):
            if resultado:
                encontrados.append(resultado)
    return encontrados


def _http_json(
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    method: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    allow_chat_sse: bool = False,
) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method=method or ("POST" if data is not None else "GET"),
    )
    try:
        opener = urllib.request.build_opener(_NoProviderRedirect())
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ProviderError("RESPONSE_TOO_LARGE", "A resposta do provedor excedeu o limite de 4 MiB.")
            raw = body.decode("utf-8-sig", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = _safe_detail(exc.read(16384).decode("utf-8", errors="replace"), url, headers or {})[:800]
        except Exception:  # noqa: BLE001
            detail = ""
        raise ProviderError("HTTP_ERROR", f"O provedor respondeu HTTP {exc.code}.", detail, status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ProviderError("OFFLINE", "Não foi possível alcançar o provedor.", str(exc.reason)) from exc
    except TimeoutError as exc:
        raise ProviderError("TIMEOUT", "O provedor demorou demais para responder.") from exc
    if not raw.strip():
        return {}
    if allow_chat_sse:
        try:
            return parse_chat_response(raw)
        except ResponseError as exc:
            raise ProviderError(exc.code, str(exc)) from exc
    try:
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ProviderError("BAD_JSON", "O provedor não retornou um objeto JSON.")
        return result
    except json.JSONDecodeError as exc:
        raise ProviderError("BAD_JSON", "O provedor respondeu algo que não é JSON.", _safe_detail(raw, url, headers or {})[:400]) from exc


def extract_json(text: str) -> Dict[str, Any]:
    """Puxa o primeiro objeto JSON válido de uma resposta em texto."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        candidate = cleaned[start : end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise ProviderError("BAD_JSON", "A IA respondeu fora do formato esperado.", candidate[:400]) from exc
    raise ProviderError("BAD_JSON", "A IA não respondeu em JSON.", cleaned[:400])


class BaseProvider:
    """Contrato comum de todos os provedores."""

    id = "base"

    def __init__(self, settings: AiSettings):
        self.settings = settings

    @property
    def base_url(self) -> str:
        return (self.settings.base_url or "").rstrip("/")

    @property
    def api_key(self) -> str:
        return (self.settings.api_key or os.environ.get("PEMARA_EDITOR_API_KEY", "")).strip()

    def list_models(self, timeout: int = 20) -> List[str]:
        raise NotImplementedError

    def model_inventory(self, timeout: int = 20) -> Dict[str, Any]:
        """Discovery provenance, separate from static selection suggestions."""
        return dict(models=self.list_models(timeout=timeout), source='server')

    def chat(self, messages: List[Dict[str, str]], timeout: int = DEFAULT_TIMEOUT) -> str:
        raise NotImplementedError

    def chat_json(self, messages: List[Dict[str, str]], timeout: int = DEFAULT_TIMEOUT) -> Dict[str, Any]:
        return extract_json(self.chat(messages, timeout=timeout))

    def test(self) -> Dict[str, Any]:
        models = self.list_models(timeout=15)
        return {"ok": True, "models": models}


class OllamaProvider(BaseProvider):
    id = "ollama"

    def list_models(self, timeout: int = 20) -> List[str]:
        payload = _http_json(f"{self.base_url}/api/tags", method="GET", timeout=timeout)
        names: List[str] = []
        for item in payload.get("models") or []:
            name = item.get("name") or item.get("model")
            if name:
                names.append(str(name))
        return sorted(names)

    def chat(self, messages: List[Dict[str, str]], timeout: int = DEFAULT_TIMEOUT) -> str:
        model = self.settings.model or ""
        if not model:
            available = self.list_models(timeout=20)
            if not available:
                raise ProviderError("NO_MODEL", "Nenhum modelo local encontrado no Ollama.")
            model = available[0]
        payload = {
            "model": model,
            "stream": False,
            # Libera a VRAM pouco depois do uso para não atrapalhar o render.
            "keep_alive": "120s",
            "messages": messages,
            "options": {
                "temperature": float(self.settings.temperature or 0),
                "num_predict": int(self.settings.max_tokens or 1024),
            },
        }
        # AiSettings.think=None = padrao do servidor (copiloto raciocina);
        # False desliga (traducao: thinking comeria os tokens da resposta).
        think = getattr(self.settings, "think", None)
        if think is not None:
            payload["think"] = bool(think)
        result = _http_json(f"{self.base_url}/api/chat", payload, timeout=timeout)
        content = ((result.get("message") or {}).get("content") or "").strip()
        if not content:
            raise ProviderError("EMPTY", "O modelo local respondeu vazio.")
        return content


class OpenAICompatProvider(BaseProvider):
    """OpenAI, Groq, OpenRouter, DeepSeek, Together, LM Studio e afins."""

    id = "openai"

    def model_inventory(self, timeout: int = 20) -> Dict[str, Any]:
        payload = _http_json(f'{self.base_url}/models',method='GET',headers=self._headers(),timeout=timeout)
        names = sorted(str(item['id']) for item in payload.get('data') or [] if item.get('id'))
        return dict(models=names,source='server')

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def list_models(self, timeout: int = 20) -> List[str]:
        try:
            payload = _http_json(
                f"{self.base_url}/models", method="GET", headers=self._headers(), timeout=timeout
            )
        except ProviderError:
            if self.settings.provider == "dsh":
                raise
            info = CATALOG.get(self.settings.provider)
            return list(info.models) if info else []
        names = [str(item.get("id")) for item in (payload.get("data") or []) if item.get("id")]
        return sorted(names)

    def chat(self, messages: List[Dict[str, str]], timeout: int = DEFAULT_TIMEOUT) -> str:
        model = self.settings.model or ""
        if not model:
            available = self.list_models(timeout=20)
            if not available:
                raise ProviderError("NO_MODEL", "Nenhum modelo disponível no provedor.")
            model = available[0]
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": float(self.settings.temperature or 0),
            "max_tokens": int(self.settings.max_tokens or 1024),
            "stream": False,
        }
        try:
            payload["response_format"] = {"type": "json_object"}
            result = _http_json(
                f"{self.base_url}/chat/completions", payload, headers=self._headers(), timeout=timeout,
                allow_chat_sse=True,
            )
        except ProviderError as exc:
            # Repetir 401/429/5xx ou erro do modelo gera custo e esconde a causa.
            # Só negociar o formato quando o endpoint rejeitar esse parâmetro.
            detail = exc.details.lower()
            format_rejected = "response_format" in detail and any(
                word in detail for word in ("unsupported", "not supported", "unknown", "unrecognized", "not allowed", "invalid")
            )
            if exc.code != "HTTP_ERROR" or exc.status not in (400, 422) or not format_rejected:
                raise
            payload.pop("response_format", None)
            result = _http_json(
                f"{self.base_url}/chat/completions", payload, headers=self._headers(), timeout=timeout,
                allow_chat_sse=True,
            )
        choices = result.get("choices") or []
        if not choices:
            raise ProviderError("EMPTY", "O provedor não retornou resposta.")
        message = choices[0].get("message") or {}
        content = message.get("content") if isinstance(message, dict) else None
        if content is not None and not isinstance(content, str):
            raise ProviderError("BAD_JSON", "O provedor retornou texto em formato inválido.")
        content = (content or "").strip()
        if not content:
            raise ProviderError("EMPTY", "O provedor retornou resposta vazia.")
        return content


class AnthropicProvider(BaseProvider):
    id = "anthropic"

    def model_inventory(self, timeout: int = 20) -> Dict[str, Any]:
        return dict(models=self.list_models(timeout=timeout),source='catalog')

    def list_models(self, timeout: int = 20) -> List[str]:
        info = CATALOG.get("anthropic")
        return list(info.models) if info else []

    def chat(self, messages: List[Dict[str, str]], timeout: int = DEFAULT_TIMEOUT) -> str:
        model = self.settings.model or "claude-sonnet-4-5"
        system = "\n".join(
            item.get("content", "") for item in messages if item.get("role") == "system"
        )
        conversation = [
            {"role": item.get("role"), "content": item.get("content", "")}
            for item in messages
            if item.get("role") in ("user", "assistant")
        ] or [{"role": "user", "content": " Responda apenas JSON válido."}]
        payload = {
            "model": model,
            "max_tokens": int(self.settings.max_tokens or 1024),
            "temperature": float(self.settings.temperature or 0),
            "messages": conversation,
        }
        if system:
            payload["system"] = system
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        result = _http_json(f"{self.base_url}/messages", payload, headers=headers, timeout=timeout)
        blocks = result.get("content") or []
        text = "\n".join(str(block.get("text", "")) for block in blocks if block.get("type") == "text")
        if not text.strip():
            raise ProviderError("EMPTY", "A Anthropic retornou resposta vazia.")
        return text.strip()


class GeminiProvider(BaseProvider):
    id = "gemini"

    def model_inventory(self, timeout: int = 20) -> Dict[str, Any]:
        return dict(models=self.list_models(timeout=timeout),source='catalog')

    def list_models(self, timeout: int = 20) -> List[str]:
        info = CATALOG.get("gemini")
        return list(info.models) if info else []

    def chat(self, messages: List[Dict[str, str]], timeout: int = DEFAULT_TIMEOUT) -> str:
        model = self.settings.model or "gemini-2.5-flash"
        system = "\n".join(
            item.get("content", "") for item in messages if item.get("role") == "system"
        )
        contents = []
        for item in messages:
            role = item.get("role")
            if role == "system":
                continue
            contents.append(
                {"role": "user" if role == "user" else "model", "parts": [{"text": item.get("content", "")}]}
            )
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": float(self.settings.temperature or 0),
                "maxOutputTokens": int(self.settings.max_tokens or 1024),
                "responseMimeType": "application/json",
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        url = f"{self.base_url}/models/{model}:generateContent?key={self.api_key}"
        result = _http_json(url, payload, timeout=timeout)
        candidates = result.get("candidates") or []
        if not candidates:
            raise ProviderError("EMPTY", "O Gemini retornou resposta vazia.")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "\n".join(str(part.get("text", "")) for part in parts)
        if not text.strip():
            raise ProviderError("EMPTY", "O Gemini retornou resposta vazia.")
        return text.strip()


_REGISTRY = {
    "dsh": OpenAICompatProvider,
    "ollama": OllamaProvider,
    "lmstudio": OpenAICompatProvider,
    "local-openai": OpenAICompatProvider,
    "openai": OpenAICompatProvider,
    "groq": OpenAICompatProvider,
    "cerebras": OpenAICompatProvider,
    "nvidia": OpenAICompatProvider,
    "mistral": OpenAICompatProvider,
    "openrouter": OpenAICompatProvider,
    "cloudflare": OpenAICompatProvider,
    "deepseek": OpenAICompatProvider,
    "xai": OpenAICompatProvider,
    "qwen": OpenAICompatProvider,
    "zhipu": OpenAICompatProvider,
    "moonshot": OpenAICompatProvider,
    "together": OpenAICompatProvider,
    "custom": OpenAICompatProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
}


def build_provider(settings: AiSettings) -> BaseProvider:
    provider_id = (settings.provider or "ollama").strip().lower()
    info = CATALOG.get(provider_id)
    if info and not settings.base_url:
        settings.base_url = info.base_url
    if info and not settings.model and info.models and info.kind == "cloud":
        settings.model = info.models[0]
    cls = _REGISTRY.get(provider_id, OpenAICompatProvider)
    return cls(settings)


def provider_from_config(config) -> BaseProvider:
    return build_provider(config.ai)
