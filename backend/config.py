"""Configuracao persistente do Editor IA local da Pemara.

Guarda em `dados/config.json` a escolha de IA (local ou nuvem), o provedor, a
chave de API (quando o usuario optar por nuvem), o modelo e preferencias de
midia. Nada disso sai da maquina: o arquivo fica dentro da pasta do editor.
"""

from __future__ import annotations

import json
import math
import os
import stat
import tempfile
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("PEMARA_EDITOR_DATA", BASE_DIR / "dados"))


def _default_config_path() -> Path:
    """Caminho do `config.json`, resolvido pelo `app.paths`.

    Em dev isto da `<repo>/dados/config.json` — o mesmo de antes. Num onefile
    do PyInstaller, porem, `BASE_DIR` cai dentro da pasta temporaria `_MEIxxxx`
    (que o bootloader APAGA ao sair): o config do usuario se perdia a cada
    execucao e o assistente de instalacao reaparecia toda vez, mesmo com a IA
    ja configurada. `app.paths` resolve para `%APPDATA%\\PemaraVideoStudio`.

    O `import` fica dentro da funcao de proposito: `backend/config.py` tambem e
    importado por quem so tem `backend/` no `sys.path` (scripts antigos), e
    nesse caso vale o fallback.
    """
    explicit = os.environ.get("PEMARA_EDITOR_CONFIG", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    try:
        from app.paths import config_path

        return config_path()
    except Exception:
        return DATA_DIR / "config.json"


CONFIG_PATH = _default_config_path()

DEFAULT_LOCAL_URL = "http://127.0.0.1:11434"


@dataclass
class AiSettings:
    """Como o editor conversa com a IA."""

    mode: str = ""  # "" (nao configurado) | "local" | "cloud"
    provider: str = "ollama"  # ollama | openai | anthropic | gemini | groq | openrouter | deepseek | together | lmstudio | custom
    base_url: str = DEFAULT_LOCAL_URL
    api_key: str = ""
    model: str = ""
    temperature: float = 0.2
    max_tokens: int = 1024
    # Ollama: None = padrao do servidor; False desliga o thinking (traducao
    # de legenda nao precisa raciocinar, e o thinking come os tokens).
    think: Optional[bool] = None


@dataclass
class MediaSettings:
    """Preferencias de exportacao e trabalho."""

    default_container: str = "mp4"
    default_encoder: str = "cpu"  # cpu | nvenc
    default_resolution: str = "1920x1080"
    default_fps: float = 30.0
    audio_format: str = "mp3"
    audio_bitrate: str = "192k"


TEXT_SCALE_MIN = 0.9
TEXT_SCALE_MAX = 1.5


def _clamp_text_scale(value: Any) -> float:
    if isinstance(value, bool):
        return 1.0
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return 1.0
    if not math.isfinite(parsed):
        return 1.0
    return round(max(TEXT_SCALE_MIN, min(TEXT_SCALE_MAX, parsed)), 2)


@dataclass
class UiSettings:
    """Preferencias de interface e acessibilidade visual."""

    text_scale: float = 1.0


@dataclass
class AppConfig:
    schema_version: int = 1
    initialized: bool = False
    ai: AiSettings = field(default_factory=AiSettings)
    media: MediaSettings = field(default_factory=MediaSettings)
    ui: UiSettings = field(default_factory=UiSettings)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def public_dict(self, reveal_key: bool = False) -> Dict[str, Any]:
        """Versao segura para o navegador (nunca vaza a chave completa)."""
        data = self.to_dict()
        key = data["ai"].get("api_key") or ""
        data["ai"]["api_key"] = key if reveal_key else ("*" * len(key) if key else "")
        data["ai"]["has_api_key"] = bool(key)
        return data


_LOCK = threading.Lock()


def _atomic_write(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="config-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass


def _coerce(cls, data: Dict[str, Any]):
    # Um `config.json` de versao antiga pode trazer uma secao com outro tipo
    # (`"ai": "..."`, `"media": [...]`). Isso nao pode impedir a abertura.
    if not isinstance(data, dict):
        return cls()
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in known})


def _schema_version(value: Any) -> int:
    """F15.04: aceita `1`, `1.0` e `"1.0"` das versoes anteriores."""
    try:
        if not isinstance(value, bool) and isinstance(value, (int, float, str)):
            parsed = int(float(str(value).strip()))
            if parsed >= 1:
                return parsed
    except (TypeError, ValueError, OverflowError):
        pass
    return 1


def _number(value: Any, default: Any, cast, minimum=None):
    """Converte numeros legados serializados como texto sem aceitar NaN/inf/bool."""
    if isinstance(value, bool):
        return default
    try:
        if cast is int:
            if isinstance(value, int):
                parsed = value
            elif isinstance(value, (float, str)):
                text = value.strip() if isinstance(value, str) else value
                as_float = float(text)
                if not math.isfinite(as_float) or not as_float.is_integer():
                    return default
                parsed = int(as_float)
            else:
                return default
        else:
            parsed = cast(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if isinstance(parsed, float) and not math.isfinite(parsed):
        return default
    if minimum is not None and parsed < minimum:
        return default
    return parsed


def _string(value: Any, default: str) -> str:
    """Garante campo textual em preferencias migradas sem quebrar public_dict."""
    return value if isinstance(value, str) else default


def _normalize_config(config: AppConfig) -> AppConfig:
    config.schema_version = _schema_version(config.schema_version)
    config.initialized = bool(config.initialized)
    for name in ("mode", "provider", "base_url", "api_key", "model"):
        setattr(config.ai, name, _string(getattr(config.ai, name), getattr(AiSettings, name)))
    config.ai.temperature = _number(config.ai.temperature, AiSettings.temperature, float, 0.0)
    config.ai.max_tokens = _number(config.ai.max_tokens, AiSettings.max_tokens, int, 1)
    if config.ai.think is not None and not isinstance(config.ai.think, bool):
        config.ai.think = None
    for name in (
        "default_container",
        "default_encoder",
        "default_resolution",
        "audio_format",
        "audio_bitrate",
    ):
        setattr(config.media, name, _string(getattr(config.media, name), getattr(MediaSettings, name)))
    config.media.default_fps = _number(config.media.default_fps, MediaSettings.default_fps, float, 1e-6)
    config.ui.text_scale = _clamp_text_scale(config.ui.text_scale)
    return config


def load_config() -> AppConfig:
    with _LOCK:
        if not CONFIG_PATH.exists():
            return AppConfig()
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AppConfig()
        if not isinstance(raw, dict):
            return AppConfig()
        env_key = os.environ.get("PEMARA_EDITOR_API_KEY", "").strip()
        cfg = _normalize_config(
            AppConfig(
                schema_version=raw.get("schema_version"),
                initialized=bool(raw.get("initialized")),
                ai=_coerce(AiSettings, raw.get("ai") or {}),
                media=_coerce(MediaSettings, raw.get("media") or {}),
                ui=_coerce(UiSettings, raw.get("ui") or {}),
            )
        )
        if env_key:
            cfg.ai.api_key = env_key
        return cfg


def save_config(config: AppConfig) -> AppConfig:
    with _LOCK:
        _atomic_write(CONFIG_PATH, config.to_dict())
    return config


def update_config(**changes: Any) -> AppConfig:
    config = load_config()
    ai_changes = changes.pop("ai", None)
    media_changes = changes.pop("media", None)
    ui_changes = changes.pop("ui", None)
    for key, value in changes.items():
        if hasattr(config, key):
            setattr(config, key, value)
    if isinstance(ai_changes, dict):
        for key, value in ai_changes.items():
            if hasattr(config.ai, key):
                setattr(config.ai, key, value)
    if isinstance(media_changes, dict):
        for key, value in media_changes.items():
            if hasattr(config.media, key):
                setattr(config.media, key, value)
    if isinstance(ui_changes, dict):
        for key, value in ui_changes.items():
            if hasattr(config.ui, key):
                setattr(config.ui, key, value)
    config = _normalize_config(config)
    return save_config(config)


def is_configured(config: Optional[AppConfig] = None) -> bool:
    config = config or load_config()
    if not config.initialized:
        return False
    if config.ai.mode == "none":
        # Maquina sem IA local viavel: esta configurada para funcionar sem
        # copiloto. Nao faz sentido prender o usuario no assistente.
        return True
    if config.ai.mode == "local":
        return bool(config.ai.base_url)
    if config.ai.mode == "cloud":
        return bool(config.ai.api_key or os.environ.get("PEMARA_EDITOR_API_KEY"))
    return False
