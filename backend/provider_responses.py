"""Respostas OpenAI compatíveis: JSON ou SSE identificado pelo corpo.

Adaptação independente dos contratos analisados no dsh-our-free-model.
Nunca entrega uma resposta parcial/truncada ao executor do copiloto.
"""

from __future__ import annotations

import json

MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class ResponseError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def parse_chat_response(raw: str) -> dict:
    text = raw.lstrip('\ufeff \t\r\n')
    if text.startswith(('{', '[')):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ResponseError('BAD_JSON', 'O provedor respondeu JSON inválido.') from exc
        if not isinstance(payload, dict):
            raise ResponseError('BAD_JSON', 'O provedor não retornou um objeto de resposta.')
        if payload.get('error'):
            raise ResponseError('PROVIDER_FAILED', 'O provedor informou uma falha na resposta.')
        _validate_choices(payload)
        return payload
    if not text.startswith(('data:', 'event:', 'id:', 'retry:', ':')):
        raise ResponseError('BAD_JSON', 'O provedor respondeu algo que não é JSON ou SSE.')
    # SSE aceita CR, CRLF e LF; cada evento só termina na linha vazia.
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    data = []
    content = []
    complete = False
    finished = False
    finish_reason = None
    usage = None

    def consume(fields):
        nonlocal complete, finished, finish_reason, usage
        if not fields:
            return
        value = '\n'.join(fields)
        if complete:
            raise ResponseError('BAD_STREAM', 'O provedor enviou dados após encerrar a resposta.')
        if value.strip() == '[DONE]':
            complete = True
            return
        try:
            event = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ResponseError('BAD_STREAM', 'O provedor enviou um evento de resposta inválido.') from exc
        if not isinstance(event, dict):
            raise ResponseError('BAD_STREAM', 'Evento de resposta inválido.')
        if event.get('error') or event.get('type') == 'error':
            raise ResponseError('PROVIDER_FAILED', 'A transmissão de resposta falhou.')
        if event.get('usage') is not None:
            usage = event['usage']
        choices = event.get('choices')
        if choices is None:
            raise ResponseError('BAD_STREAM', 'Evento incompatível com chat/completions.')
        if not isinstance(choices, list):
            raise ResponseError('BAD_STREAM', 'Lista de respostas inválida.')
        for choice in choices:
            if not isinstance(choice, dict):
                raise ResponseError('BAD_STREAM', 'Resposta de modelo inválida.')
            if choice.get('index', 0) != 0:
                continue
            delta = choice.get('delta') or choice.get('message') or {}
            if not isinstance(delta, dict):
                raise ResponseError('BAD_STREAM', 'Fragmento de resposta inválido.')
            value = delta.get('content')
            if value is not None:
                if not isinstance(value, str) or finished:
                    raise ResponseError('BAD_STREAM', 'Fragmento de resposta inválido.')
                content.append(value)
            # reasoning_content/reasoning/tool_calls não são texto de edição.
            reason = choice.get('finish_reason')
            if reason:
                finish_reason = reason
                finished = True

    for line in lines:
        if not line:
            consume(data)
            data = []
        elif line.startswith('data:'):
            field = line[5:]
            data.append(field[1:] if field.startswith(' ') else field)
        elif not line.startswith((':', 'event:', 'id:', 'retry:')):
            raise ResponseError('BAD_STREAM', 'Linha de transmissão inválida.')
    if data:
        raise ResponseError('INCOMPLETE_RESPONSE', 'A transmissão foi interrompida antes de terminar.')
    if not finished:
        raise ResponseError('INCOMPLETE_RESPONSE', 'O modelo não confirmou o fim da resposta.')
    result = {'choices': [{'message': {'content': ''.join(content)}, 'finish_reason': finish_reason}]}
    if usage is not None:
        result['usage'] = usage
    _validate_choices(result)
    return result


def _validate_choices(payload: dict) -> None:
    choices = payload.get('choices') or []
    if not isinstance(choices, list) or any(not isinstance(choice, dict) for choice in choices):
        raise ResponseError('BAD_JSON', 'Lista de respostas inválida.')
    if choices:
        reason = choices[0].get('finish_reason')
        if reason in ('length', 'max_tokens'):
            raise ResponseError('TRUNCATED_RESPONSE', 'A IA atingiu o limite de saída. A proposta não foi aplicada.')
        if reason in ('content_filter', 'tool_calls', 'function_call'):
            raise ResponseError('UNSUPPORTED_RESPONSE', 'A IA não concluiu uma resposta de texto para edição.')
