"""Logs do Pemara Video Studio (spec: logs/pvs.log, render.log, copilot.log).

`setup_logging(data_root)`: RotatingFileHandler 2 MB x3 por arquivo.
Nenhum erro fecha o app sem explicacao: `log_exception` grava traceback
com contexto.Detalhes tecnicos ficam escondidos (modo dev mostra).
"""

from __future__ import annotations

import logging
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from app.log_safety import redact_text, register_secret

_LOGGERS: dict[str, logging.Logger] = {}


class SafeFormatter(logging.Formatter):
    def format(self, record):
        return redact_text(super().format(record))


def log_dir_for(data_root: str | Path) -> Path:
    """`editor_suite/` -> irmao `logs/` (portavel com PVS_DATA_DIR)."""
    return Path(data_root).expanduser().parent / "logs"


def setup_logging(data_root: str | Path) -> Path:
    """Idempotente por diretorio: reaponta se o data_root mudou (testes,
    --data-dir). Loggers sao globais; sem isso grudam no primeiro dir."""
    log_dir = log_dir_for(data_root)
    log_dir.mkdir(parents=True, exist_ok=True)
    try:
        import config
        register_secret(config.load_config().ai.api_key)
    except Exception:
        # A broken settings file must not disable the diagnostic channel.
        pass
    for name in ("pvs", "render", "copilot"):
        logger = logging.getLogger(f"pvs.{name}")
        logger.setLevel(logging.DEBUG)
        for handler in [h for h in logger.handlers if isinstance(h, RotatingFileHandler)]:
            if Path(getattr(handler, "baseFilename", "")) != log_dir / f"{name}.log":
                logger.removeHandler(handler)
                try:
                    handler.close()
                except Exception:
                    pass
        formatter = SafeFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        existing = [h for h in logger.handlers if isinstance(h, RotatingFileHandler)]
        if existing:
            for handler in existing:
                handler.setFormatter(formatter)
            continue
        handler = RotatingFileHandler(
            log_dir / f"{name}.log",
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False
        # Handler rotativo so materializa o arquivo no 1o registro.
        logger.debug("log iniciado em %s", log_dir)
    return log_dir


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(f"pvs.{name}")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    return logger


def log_exception(logger_name: str, context: str, exc: BaseException) -> None:
    get_logger(logger_name).error(
        "%s: %s\n%s",
        context,
        exc,
        "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
    )
