"""Gera dist/PemaraVideoStudio/BUILD_INFO.txt (chamado pelo BUILD_WINDOWS.bat)."""

from __future__ import annotations

import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main() -> int:
    try:
        import PySide6

        pyside = PySide6.__version__
    except ImportError:
        pyside = "ausente"
    try:
        out = subprocess.run(
            ["ffmpeg", "-version"], capture_output=True, text=True, timeout=15
        )
        ffmpeg = (out.stdout.splitlines() or [""])[0].replace("ffmpeg version", "").strip()
    except (OSError, subprocess.SubprocessError):
        ffmpeg = "fora do PATH (app usa bin/ ou sistema)"
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=15, cwd=str(REPO),
        ).stdout.strip() or "sem-git"
    except (OSError, subprocess.SubprocessError):
        commit = "sem-git"
    info = (
        "Produto: Pemara Video Studio\n"
        "Versao: 0.1.0-desktop-alpha\n"
        f"Build: {datetime.now().isoformat(timespec='seconds')}\n"
        f"Data: {datetime.now().date().isoformat()}\n"
        f"Python: {sys.version.split()[0]}\n"
        f"PySide6: {pyside}\n"
        f"FFmpeg: {ffmpeg}\n"
        f"Arquitetura: {platform.machine()}\n"
        "Modo: onedir-console (portable; windowed apos gauntlet final)\n"
        f"Commit: {commit}\n"
    )
    target = REPO / "dist" / "PemaraVideoStudio" / "BUILD_INFO.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(info, encoding="utf-8")
    print(info)
    return 0 if target.is_file() else 1


if __name__ == "__main__":
    raise SystemExit(main())
