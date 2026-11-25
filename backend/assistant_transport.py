"""Seal the configured destination, disclose text transport without secrets."""
import hashlib
import ipaddress
import json
import os
from dataclasses import asdict
from urllib.parse import urlsplit

from providers import CATALOG


def context_token(ai):
    fields=asdict(ai)
    fields['api_key']=ai.api_key or os.environ.get('PEMARA_EDITOR_API_KEY','')
    return hashlib.sha256(json.dumps(fields,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def describe(ai):
    info=CATALOG.get(ai.provider)
    try:
        host=urlsplit(ai.base_url).hostname or ''
        loopback=host.lower()=='localhost'
        try:loopback=loopback or ipaddress.ip_address(host).is_loopback
        except ValueError:pass
    except ValueError:host='';loopback=False
    scope='cloud' if ai.mode=='cloud' or (info and info.kind=='cloud') else ('loopback' if loopback else 'network')
    label=info.label if info else ai.provider
    destination=f'{label} ({host})' if host else label
    message=('IA desligada; nenhum envio ao provedor.' if ai.mode=='none' else
        f'Ao enviar, {destination} recebe seu pedido e contexto textual do projeto, incluindo nomes, cortes, textos e transcrições quando disponíveis. '
        'O copiloto não envia os arquivos originais de áudio/vídeo/imagem. A transcrição automática, quando necessária, é feita localmente.')
    return dict(provider=ai.provider,model=ai.model,destination=destination,scope=scope,
                originalMediaSent=False,textContextSent=ai.mode!='none',message=message,
                contextToken=context_token(ai))
