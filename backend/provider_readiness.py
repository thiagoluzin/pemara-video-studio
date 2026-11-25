"""Observed readiness of one explicit provider/model; no media is sent."""
from datetime import datetime, timezone
import uuid
from urllib.parse import urlsplit

from app.log_safety import redact_text, register_secret
from providers import CATALOG, ProviderError, build_provider


def verify_readiness(settings):
    register_secret(settings.api_key)
    report = dict(state='unknown', ok=False, model=settings.model,
                  provider=settings.provider, models=[], modelListed=False,
                  checkedAt=datetime.now(timezone.utc).isoformat(),
                  capabilities=dict(textJson=False, vision=False, imageGeneration=False,
                                    videoGeneration=False, voiceGeneration=False),
                  capabilityNote='Este teste verifica resposta JSON de texto. Visão e geração de imagem/vídeo/voz não são habilitadas por ele.')
    if settings.mode == 'none':
        return dict(report, state='disabled', message='IA desligada; nenhuma conexão foi iniciada.')
    if settings.mode not in ('local', 'cloud') or settings.provider not in CATALOG:
        return dict(report, state='invalid', message='Escolha um modo e provedor conhecidos.')
    try:
        url = urlsplit(settings.base_url)
        valid_url = url.scheme in ('http', 'https') and bool(url.hostname)
    except ValueError:
        valid_url = False
    if not valid_url:
        return dict(report, state='invalid', message='Informe um endereço HTTP ou HTTPS válido.')
    if not settings.model.strip():
        return dict(report, state='no_model', message='Escolha o modelo que deseja verificar.')
    try:
        provider = build_provider(settings)
        inventory = provider.model_inventory(timeout=6)
        models = list(inventory['models'])
        report.update(models=models, modelListed=settings.model in models, modelSource=inventory['source'])
        challenge = uuid.uuid4().hex
        result = provider.chat_json([
            dict(role='system', content='Responda somente com o objeto JSON solicitado, sem texto adicional.'),
            dict(role='user', content='Devolva exatamente {"pemaraProbe":"'+challenge+'"}.')], timeout=12)
        if not isinstance(result, dict) or result != {'pemaraProbe': challenge}:
            return dict(report, state='incompatible', message='O modelo não devolveu o JSON solicitado. A conexão não foi aprovada.')
        report['capabilities']['textJson'] = True
        return dict(report, ok=True, state='ready', message='Modelo respondeu ao teste JSON. Instruções de edição podem ser propostas e revisadas; o teste não avalia a qualidade geral das respostas.')
    except ProviderError as exc:
        state = 'offline' if exc.code in ('OFFLINE','TIMEOUT') else 'error'
        return dict(report, state=state, code=exc.code, message=redact_text(exc.message)[:300])
    except Exception:
        # Do not leak an arbitrary server body, endpoint credentials or key.
        return dict(report, state='error', code='VERIFICATION_FAILED', message='Não foi possível verificar a resposta do modelo.')
