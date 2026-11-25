"""FINAL/logs: arquivos criados e traceback gravado (sem FFmpeg/Qt)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.logging_setup import get_logger, log_dir_for, log_exception, setup_logging  # noqa: E402


def test_logs_criados_e_com_traceback(tmp_path):
    data_root = tmp_path / "editor_suite"
    log_dir = setup_logging(data_root)
    assert log_dir == data_root.parent / "logs"
    for name in ("pvs", "render", "copilot"):
        assert (log_dir / f"{name}.log").is_file()
    try:
        raise RuntimeError("boom de teste")
    except RuntimeError as exc:
        log_exception("pvs", "contexto-teste", exc)
    content = (log_dir / "pvs.log").read_text(encoding="utf-8")
    assert "contexto-teste" in content and "boom de teste" in content
    assert "Traceback" in content
    assert log_dir_for(data_root) == log_dir
    get_logger("render").info("ok")
