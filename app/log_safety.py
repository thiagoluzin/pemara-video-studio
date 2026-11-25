"""Remove credentials from formatted diagnostics, including exception chains."""
from __future__ import annotations

import re
import threading
from urllib.parse import quote, quote_plus

REDACTED = '[REDACTED]'
_LOCK = threading.RLock()
_SECRETS: set[str] = set()
_FIELD = re.compile(
    r'''(?ix)(["']?(?:x[-_]api[-_]key|api[-_]?key|authorization|proxy[-_]authorization|
    access[-_]?token|refresh[-_]?token|client[-_]?secret|password|passwd|secret|token)["']?\s*[:=]\s*)
    ("(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|[^\s,;}\]&]+)''')
_AUTH = re.compile(r'(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=:-]+')
_USERINFO = re.compile(r'(?i)([a-z][a-z0-9+.-]*://)[^\s/@]+@')
_PROVIDER_KEY = re.compile(r'\b(?:sk-[A-Za-z0-9_-]{12,}|hf_[A-Za-z0-9]{12,}|AIza[A-Za-z0-9_-]{20,})\b')
_SECRET_NAME = re.compile(r'(?i)(?:api[-_]?key|authorization|password|passwd|secret|token)$')


def register_secret(value) -> None:
    """Keep current and previous configured keys in memory only."""
    text = str(value or '')
    if 4 <= len(text) <= 4096:
        with _LOCK:
            _SECRETS.update((text, quote(text, safe=''), quote_plus(text, safe='')))


def redact_text(value) -> str:
    text = str(value)
    with _LOCK:
        secrets = sorted(_SECRETS, key=len, reverse=True)
    for secret in secrets:
        text = text.replace(secret, REDACTED)
    text = _USERINFO.sub(lambda m: m[1]+REDACTED+'@', text)
    text = _AUTH.sub(lambda m: m[1]+' '+REDACTED, text)
    text = _FIELD.sub(lambda m: m[1]+('"'+REDACTED+'"' if m[2].startswith('"')
                                    else "'"+REDACTED+"'" if m[2].startswith("'") else REDACTED), text)
    return _PROVIDER_KEY.sub(REDACTED, text)


def redact_metadata(value):
    if isinstance(value, dict):
        return {str(k): REDACTED if _SECRET_NAME.search(str(k)) else redact_metadata(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_metadata(v) for v in value]
    return redact_text(value) if isinstance(value, str) else value
