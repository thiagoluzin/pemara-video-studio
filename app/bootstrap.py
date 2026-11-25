"""Bootstrap do nucleo sem HTTP (Fase 0 / secao 89 do plano).

Cria `PemaraEditorSuite` (copiloto ligado) diretamente no processo,
sem FastAPI, sem localhost, sem abrir navegador. E o que o futuro
`desktop/` + QML vai chamar via controllers Qt.

IMPORTANTE: `backend/server.py` e `backend/config.py` leem envs no
`import` (constantes de modulo). Por isso este modulo NAO importa o
backend no topo: `ensure_backend_on_path()` primeiro, imports do
backend sempre dentro das funcoes, depois do `sys.path` pronto.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

from .paths import REPO_ROOT

BACKEND_DIR = REPO_ROOT / "backend"
BIN_DIR = REPO_ROOT / "bin"
_DLL_DIRECTORIES: dict[str, Any] = {}
_DLL_SEARCH_LOCK = threading.Lock()


def _close_dll_directories() -> None:
    with _DLL_SEARCH_LOCK:
        handles = list(_DLL_DIRECTORIES.values())
        _DLL_DIRECTORIES.clear()
    for handle in handles:
        try:
            handle.close()
        except OSError:
            pass


atexit.register(_close_dll_directories)


def ensure_backend_on_path() -> None:
    """Garante `import ai_bridge / editor_suite / diagnostics` sem instalar."""
    backend = str(BACKEND_DIR)
    if backend not in sys.path:
        sys.path.insert(0, backend)
    ensure_bin_on_path()


def ensure_bin_on_path() -> None:
    """`bin/` (ffmpeg, libmpv-2.dll) no PATH + DLL search do Windows.

    FASE 5: `python-mpv` resolve `libmpv-2.dll` via PATH; no Windows ainda
    precisa de `os.add_dll_directory`. Idempotente e silencioso.
    """
    folders = [BIN_DIR]
    if getattr(sys, 'frozen', False):
        folders.append(Path(sys.executable).resolve().parent / 'bin')
    for folder in folders:
        if not folder.is_dir():
            continue
        entry = str(folder)
        path = os.environ.get("PATH", "")
        entries = {os.path.normcase(os.path.abspath(p)) for p in path.split(os.pathsep) if p}
        if os.path.normcase(os.path.abspath(entry)) not in entries:
            os.environ["PATH"] = entry + os.pathsep + path
        if os.name != 'nt':
            continue
        try:
            # Windows accumulates search entries even for the same directory.
            # Keep one cookie per path; repeated suite opens must not exhaust
            # the DLL search path and make later PyAV/Whisper imports fail.
            key = os.path.normcase(os.path.abspath(entry))
            with _DLL_SEARCH_LOCK:
                if key not in _DLL_DIRECTORIES:
                    _DLL_DIRECTORIES[key] = os.add_dll_directory(entry)  # type: ignore[attr-defined]
        except (OSError, AttributeError):
            pass


def resolve_ffmpeg() -> str:
    """Localiza o ffmpeg: PATH, depois `bin/ffmpeg.exe` (igual server.py)."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = BIN_DIR / "ffmpeg.exe"
    if local.exists():
        return str(local)
    return "ffmpeg"


def resolve_ffprobe() -> str:
    """Localiza o ffprobe: PATH, depois `bin/ffprobe.exe`, depois irmao do ffmpeg."""
    found = shutil.which("ffprobe")
    if found:
        return found
    local = BIN_DIR / "ffprobe.exe"
    if local.exists():
        return str(local)
    ffmpeg = resolve_ffmpeg()
    if ffmpeg not in ("ffmpeg", ""):
        sibling = Path(ffmpeg).with_name("ffprobe.exe")
        if sibling.exists():
            return str(sibling)
    return "ffprobe"


def create_suite(
    data_root: str | Path | None = None,
    *,
    ollama_url: str = "http://127.0.0.1:11434",
    max_upload_bytes: int = 64 * 1024 * 1024 * 1024,
):
    """Instancia o nucleo. `data_root=None` usa `app.paths.editor_data_root()`."""
    ensure_backend_on_path()
    if data_root is None:
        from .paths import editor_data_root

        data_root = editor_data_root()
    from .logging_setup import get_logger, setup_logging  # noqa: E402

    try:
        setup_logging(data_root)
    except Exception:
        pass
    # Import tardio de proposito (ver docstring do modulo).
    from ai_bridge import PemaraEditorSuite  # noqa: E402

    suite = PemaraEditorSuite(
        str(data_root),
        ffmpeg=resolve_ffmpeg(),
        ffprobe=resolve_ffprobe(),
        ollama_url=ollama_url,
        max_upload_bytes=max_upload_bytes,
    )
    atexit.register(_best_effort_shutdown, suite)
    get_logger("pvs").info("suite pronta em %s", data_root)
    return suite


def shutdown_suite(suite: Any) -> None:
    """Encerra processos filhos (FFmpeg orfao segura GPU/arquivo no Windows)."""
    for method in ("shutdown", "shutdown_all", "kill_all"):
        fn = getattr(suite, method, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
            return
    # Fallback: o JobService expoe `processes`; o EditorSuite delega a ele.
    service = getattr(suite, "job_service", None)
    if service is not None:
        shutdown = getattr(service, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:
                pass


def _best_effort_shutdown(suite: Any) -> None:
    try:
        shutdown_suite(suite)
    except Exception:
        pass
