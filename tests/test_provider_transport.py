"""Servidor HTTP em loopback: sem modelos, chaves reais ou tráfego externo."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from config import AiSettings  # noqa: E402
from provider_responses import MAX_RESPONSE_BYTES, ResponseError, parse_chat_response  # noqa: E402
from providers import CATALOG, ProviderError, build_provider  # noqa: E402


def frame(content=None, reason=None, **delta):
    if content is not None:
        delta['content'] = content
    return 'data: ' + json.dumps({'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}]}, ensure_ascii=False) + '\n\n'


@pytest.fixture
def gateway():
    class Handler(BaseHTTPRequestHandler):
        replies = []
        requests = []

        def do_GET(self):
            self.respond(None)

        def do_POST(self):
            size = int(self.headers.get('Content-Length', 0))
            self.respond(json.loads(self.rfile.read(size)))

        def respond(self, payload):
            self.requests.append((self.path, dict(self.headers), payload))
            reply = self.replies.pop(0)
            status, body, content_type = reply[:3]
            body = body.encode('utf-8') if isinstance(body, str) else body
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            if len(reply) > 3:
                for name, value in reply[3].items():
                    self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    settings = AiSettings(provider='dsh', mode='cloud', base_url=f'http://127.0.0.1:{server.server_port}/v1',
                          api_key='test-loopback-key', model='combo:editor', max_tokens=1536)
    yield build_provider(settings), Handler
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def test_dsh_is_online_and_has_no_frozen_model_list():
    info = CATALOG['dsh']
    assert info.kind == 'cloud' and info.needs_key and not info.models
    assert 'online' in info.note and not info.free


@pytest.mark.parametrize('content_type', ['application/json', 'text/event-stream'])
def test_sse_with_wrong_header_and_reasoning_stays_valid(gateway, content_type):
    provider, handler = gateway
    body = ': thinking\n\n' + frame(reasoning_content='private reasoning')
    body += frame('{"summary":"Olá",') + frame('"actions":[]}')
    body += frame(reason='stop') + 'data: [DONE]\n\n'
    handler.replies.append((200, body, content_type))
    assert provider.chat_json([{'role': 'user', 'content': 'Teste'}]) == {'summary': 'Olá', 'actions': []}
    request = handler.requests[0]
    assert request[0] == '/v1/chat/completions'
    assert request[1]['Authorization'] == 'Bearer test-loopback-key'
    assert request[2]['model'] == 'combo:editor'
    assert request[2]['max_tokens'] == 1536 and request[2]['stream'] is False
    assert len(handler.requests) == 1


def test_json_reply_is_accepted_even_with_sse_header(gateway):
    provider, handler = gateway
    body = {'choices': [{'message': {'content': '{"actions":[]}'}, 'finish_reason': 'stop'}]}
    handler.replies.append((200, json.dumps(body), 'text/event-stream'))
    assert provider.chat_json([]) == {'actions': []}


@pytest.mark.parametrize('status,retryable', [(401, False), (403, False), (404, False), (429, True), (500, True), (503, True)])
def test_failures_do_not_repeat_paid_requests(gateway, status, retryable):
    provider, handler = gateway
    handler.replies.append((status, '{"error":"provider failure"}', 'application/json'))
    with pytest.raises(ProviderError) as error:
        provider.chat([])
    assert error.value.status == status and error.value.retryable is retryable
    assert len(handler.requests) == 1


def test_response_format_negotiation_only_when_explicitly_rejected(gateway):
    provider, handler = gateway
    handler.replies.extend([(400, '{"error":"unsupported response_format"}', 'application/json'),
                            (200, json.dumps({'choices': [{'message': {'content': '{"actions":[]}'}}]}), 'application/json')])
    assert provider.chat_json([]) == {'actions': []}
    assert len(handler.requests) == 2
    assert 'response_format' in handler.requests[0][2]
    assert 'response_format' not in handler.requests[1][2]


@pytest.mark.parametrize('status,body', [(400, '{"error":"invalid model"}'), (422, '{"error":"invalid messages"}')])
def test_invalid_requests_are_not_retried(gateway, status, body):
    provider, handler = gateway
    handler.replies.append((status, body, 'application/json'))
    with pytest.raises(ProviderError):
        provider.chat([])
    assert len(handler.requests) == 1


def test_model_discovery_is_live_and_preserves_full_ids(gateway):
    provider, handler = gateway
    handler.replies.extend([(200, '{"data":[{"id":"combo:editor"},{"id":"kilo/model/free"}]}', 'application/json'),
                            (200, '{"data":[{"id":"new/model"}]}', 'application/json')])
    assert provider.list_models() == ['combo:editor', 'kilo/model/free']
    assert provider.list_models() == ['new/model']
    assert all(request[0] == '/v1/models' for request in handler.requests)


def test_dsh_model_discovery_does_not_claim_offline_gateway_is_ready(gateway):
    provider, handler = gateway
    handler.replies.append((401, '{"error":"unauthorized"}', 'application/json'))
    with pytest.raises(ProviderError) as error:
        provider.test()
    assert error.value.status == 401


def test_provider_does_not_forward_credentials_on_redirect(gateway):
    provider, handler = gateway
    handler.replies.append((302, 'redirect', 'text/plain', {'Location': '/redirected'}))
    with pytest.raises(ProviderError) as error:
        provider.list_models()
    assert error.value.status == 302
    assert len(handler.requests) == 1


def test_echoed_key_is_removed_from_http_error_details(gateway):
    provider, handler = gateway
    handler.replies.append((401, '{"error":"Bearer test-loopback-key is invalid"}', 'application/json'))
    with pytest.raises(ProviderError) as error:
        provider.chat([])
    assert 'test-loopback-key' not in error.value.details
    assert 'credencial ocultada' in error.value.details


@pytest.mark.parametrize('body,code', [
    (frame('{"actions":[]}'), 'INCOMPLETE_RESPONSE'),
    (frame('{"actions":[]}', reason='length') + 'data: [DONE]\n\n', 'TRUNCATED_RESPONSE'),
    ('data: {broken}\n\n', 'BAD_STREAM'),
    ('event: error\ndata: {"error":{"message":"quota"}}\n\n', 'PROVIDER_FAILED'),
    ('data: {"choices":[]}', 'INCOMPLETE_RESPONSE'),
    ('<html>gateway error</html>', 'BAD_JSON'),
    ('[]', 'BAD_JSON'),
    ('{"error":"failure"}', 'PROVIDER_FAILED'),
    (json.dumps({'choices': [{'message': {'content': '{"actions":[]}'}, 'finish_reason': 'length'}]}), 'TRUNCATED_RESPONSE'),
])
def test_partial_and_invalid_responses_are_not_delivered(body, code):
    with pytest.raises(ResponseError) as error:
        parse_chat_response(body)
    assert error.value.code == code


def test_sse_multiline_crlf_and_usage():
    body = 'data: {"choices": [\r\ndata: {"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}]}\r\n\r\n'
    body += 'data: {"choices":[],"usage":{"total_tokens":42}}\r\n\r\ndata: [DONE]\r\n\r\n'
    result = parse_chat_response(body)
    assert result['choices'][0]['message']['content'] == 'ok'
    assert result['usage']['total_tokens'] == 42


def test_response_size_is_bounded(gateway):
    provider, handler = gateway
    handler.replies.append((200, b' ' * (MAX_RESPONSE_BYTES + 1), 'application/json'))
    with pytest.raises(ProviderError) as error:
        provider.chat([])
    assert error.value.code == 'RESPONSE_TOO_LARGE'


def test_settings_refresh_reuses_key_only_for_same_provider_and_endpoint(tmp_path, monkeypatch):
    from desktop.controllers.settings_controller import SettingsController
    import config
    import providers
    monkeypatch.setattr(config, 'CONFIG_PATH', tmp_path / 'config.json')
    config.update_config(ai={'provider': 'dsh', 'mode': 'cloud', 'base_url': 'http://127.0.0.1:18900/v1',
                             'api_key': 'loopback-private-key', 'model': 'combo:editor'})
    seen = []

    class Probe:
        def __init__(self, settings):
            seen.append(settings.api_key)

        def list_models(self, timeout):
            return ['combo:editor']

    monkeypatch.setattr(providers, 'build_provider', Probe)
    controller = SettingsController()
    assert controller.listModels('dsh', 'http://127.0.0.1:18900/v1/', '') == ['combo:editor']
    controller.listModels('dsh', 'http://127.0.0.1:18901/v1', '')
    controller.listModels('openai', 'http://127.0.0.1:18900/v1', '')
    assert seen == ['loopback-private-key', '', '']
    assert controller.saveAi('cloud', 'dsh', 'http://127.0.0.1:18900/v1', '', 'combo:editor')
    assert not controller.saveAi('cloud', 'dsh', 'http://127.0.0.1:18901/v1', '', 'combo:editor')
