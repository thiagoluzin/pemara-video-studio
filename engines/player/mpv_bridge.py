"""Ponte libmpv (plano, secoes 24 e 110).

FASE 5: `MpvBridge` — engine de transporte real sobre `libmpv`
(`bin/libmpv-2.dll`, descoberta via `app.bootstrap.ensure_bin_on_path`).
Cobre play/pause/seek/scrub/frame-step/loop/volume com observacao de
posicao — tudo provado headless (`vo=null`, `ao=null`).

Superficie de video: o acoplamento do frame mpv na cena Qt (render API)
entra na fase da timeline; ate la o `PlayerController` usa QtMultimedia
(nada fake: cada botao mostra video de verdade). `probe_mpv()` e o
diagnostico usado por Settings e packaging.
"""

from __future__ import annotations

import ctypes.util
import importlib.util
import shutil
import threading
import time
from pathlib import Path


def _bin_dll() -> str:
    roots = [Path(__file__).resolve().parent.parent.parent / "bin"]
    mpv_bin = shutil.which("mpv")
    if mpv_bin:
        roots.append(Path(mpv_bin).parent)
    for base in roots:
        for name in ("libmpv-2.dll", "mpv-2.dll", "libmpv.dll", "mpv-1.dll"):
            candidate = base / name
            if candidate.is_file():
                return str(candidate)
    return ""


def probe_mpv() -> dict:
    """Sonda libmpv sem importar nada pesado (seguro em qualquer thread)."""
    dll = ctypes.util.find_library("mpv") or _bin_dll()
    return {
        "available": bool(dll),
        "dll": dll,
        "mpvBinary": shutil.which("mpv") or "",
        "pythonMpv": importlib.util.find_spec("mpv") is not None,
        "backend": "qtmultimedia",  # superficie atual; engine mpv pronta abaixo
    }


class MpvNotAvailable(RuntimeError):
    """libmpv ausente: rode o packaging com `bin/libmpv-2.dll`."""


class MpvBridge:
    """Transporte libmpv via polling (command + get_property).

    DECISAO (FASE 5, provada em crash): os caminhos de decodificacao
    ctypes do python-mpv 1.0.8 (`observe_property`, `as_dict` de eventos)
    dao fastfail contra o libmpv 0.41. Leitura direta (`time_pos`,
    `duration`, `pause`, `eof-reached`) e comandos nunca crashearam em
    nenhuma execucao. EOF sai por polling (`snapshot()["eof"]`), nunca
    por callback.
    """

    def __init__(self) -> None:
        try:
            import mpv  # noqa: E402
        except (ImportError, OSError) as exc:
            raise MpvNotAvailable(f"libmpv indisponivel: {exc}") from exc
        self._lock = threading.RLock()
        self._player = mpv.MPV(vo="null", ao="null", ytdl=False)

    # -- transporte ------------------------------------------------------
    def play_file(self, path: str) -> None:
        origin = Path(str(path)).expanduser()
        if not origin.is_file():
            raise FileNotFoundError(f"Midia nao encontrada: {path}")
        self.stop()  # load com playback ativo derruba a event-thread (libmpv 0.41)
        self._player.play(str(origin))
        self._player.pause = False

    def play(self) -> None:
        self._player.pause = False

    def pause(self) -> None:
        self._player.pause = True

    def stop(self) -> None:
        player = self._player
        if player is None:
            return
        try:
            player.command("stop")
        except Exception:
            pass

    def seek(self, seconds: float) -> None:
        self._player.seek(float(seconds), reference="absolute")

    def frame_step(self, backward: bool = False) -> None:
        """Frame a frame (secao 24): pausa e anda 1 frame."""
        self._player.pause = True
        self._player.command("frame-back-step" if backward else "frame-step")

    def set_loop(self, enabled: bool) -> None:
        self._player.loop_file = "inf" if enabled else "no"

    def set_volume(self, level: float) -> None:
        self._player.volume = max(0.0, min(100.0, float(level) * 100.0))

    # -- leitura -----------------------------------------------------------
    def snapshot(self) -> dict:
        player = self._player
        if player is None:
            return {"position": 0.0, "duration": 0.0, "paused": True, "eof": False}
        with self._lock:
            try:
                pos = player.time_pos
            except Exception:
                pos = None
            try:
                duration = player.duration
            except Exception:
                duration = None
            try:
                paused = bool(player.pause)
            except Exception:
                paused = True
            try:
                eof = bool(player.eof_reached)
            except Exception:
                eof = False
            return {
                "position": float(pos) if pos is not None else 0.0,
                "duration": float(duration) if duration is not None else 0.0,
                "paused": paused,
                "eof": eof,
            }

    def wait_position(self, minimum: float, timeout: float = 15.0) -> float:
        """Bloqueia ate `time-pos >= minimum` (testes; nunca na UI thread)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            pos = self.snapshot()["position"]
            if pos >= minimum:
                return pos
            time.sleep(0.1)
        raise TimeoutError(f"posicao {minimum}s nao alcancada em {timeout}s")

    def terminate(self) -> None:
        """Shutdown sem crash: pede `quit`, espera a event-thread sair e
        so entao destroi o handle (destruir com a thread em `wait_event`
        causa fastfail no libmpv 0.41). Idempotente."""
        with self._lock:
            player, self._player = self._player, None
        if player is None:
            return
        try:
            player.command("quit")
        except Exception:
            pass
        waiter = getattr(player, "wait_for_shutdown", None)
        if callable(waiter):
            try:
                waiter(timeout=5.0)
            except Exception:
                pass
        try:
            player.terminate()
        except Exception:
            pass
