"""Ponte mpv out-of-process via JSON IPC (FASE 5).

DECISAO (provada em crash): o par python-mpv 1.0.8 x libmpv 0.41 da
fastfail na thread de eventos dentro do processo (decodificacao ctypes
de `observe_property`/`as_dict`, depois ate `wait_event` puro). Como o
transporte em si funciona, a resposta correta e ISOLAR o motor: mpv roda
em processo proprio (`mpv.exe --input-ipc-server=\\.\\pipe\\...`) e este
modulo fala JSON (uabi estavel). Crash no decoder nunca derruba o editor
— e e exatamente o isolamento que o plano pede para engines.

Mesma API do `MpvBridge` (play/pause/seek/frame/loop/volume/snapshot):
o consumidor troca sem mudar logica.
"""

from __future__ import annotations

import itertools
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path


def find_mpv_binary() -> str:
    """Localiza o `mpv.exe` (PATH, WinGet links, install padrao)."""
    found = shutil.which("mpv") or shutil.which("mpv.exe")
    if found:
        return found
    candidates = [
        Path("C:/Program Files/MPV Player/mpv.exe"),
        Path.home() / "AppData/Local/Microsoft/WinGet/Links/mpv.exe",
        Path.home() / "AppData/Local/Programs/mpv/mpv.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return ""


class MpvIpcError(RuntimeError):
    """mpv respondeu erro ou o IPC caiu."""


class MpvIpcBridge:
    """Transporte mpv via subprocesso + named pipe (JSON IPC).

    No build Windows usado aqui o servidor TCP anuncia mas nao binda;
    named pipe funciona (provado em teste). Pipe unico por instancia.
    """

    def __init__(self, mpv_binary: str = "") -> None:
        binary = mpv_binary or find_mpv_binary()
        if not binary:
            raise MpvIpcError("mpv nao encontrado (winget install shinchiro.mpv ou bin/).")
        self._binary = binary
        self._lock = threading.RLock()
        self._next_id = itertools.count(1)
        name = f"pvs-{os.getpid()}-{next(self._next_id)}"
        self._pipe_path = "\\\\.\\pipe\\" + name
        try:
            self._process = subprocess.Popen(
                [
                    binary,
                    "--vo=null",
                    "--ao=null",
                    "--no-terminal",
                    "--idle=yes",
                    f"--input-ipc-server={self._pipe_path}",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise MpvIpcError(f"nao executou {binary}: {exc}") from exc
        # O mpv leva ms para criar o pipe: retry em vez de assumir pronto.
        # UMA conexao: resposta volta onde foi escrita (pareamento mpv).
        self._pipe = self._open_pipe(deadline_seconds=10.0)
        self._alive = True
        self._had_media = False  # vira True no play_file; stop() limpa

    # -- protocolo ---------------------------------------------------------
    # Uma UNICA conexao, leitura e escrita SEMPRE na mesma thread,
    # serializadas pelo lock: um read bloqueado pendente no handle faz o
    # write travar para sempre no Windows (provado em teste). Sem thread
    # leitora. Eventos assincronos (sem request_id) sao pulados na leitura.
    def _send(self, command: list, timeout: float = 15.0) -> dict:
        with self._lock:
            if not self._alive or self._pipe is None:
                raise MpvIpcError("IPC com o mpv caiu.")
            if self._process.poll() is not None:
                self._alive = False
                raise MpvIpcError("mpv saiu sozinho.")
            request_id = next(self._next_id)
            payload = json.dumps({"command": command, "request_id": request_id}) + "\n"
            try:
                self._pipe.write(payload.encode("utf-8"))
            except (OSError, ValueError) as exc:
                raise MpvIpcError(f"Falha ao falar com o mpv: {exc}") from exc
            buffer = b""
            deadline = time.time() + timeout
            while True:
                if time.time() > deadline:
                    raise MpvIpcError(f"mpv nao respondeu: {command[0]}")
                try:
                    chunk = self._pipe.read(65536)
                except (OSError, ValueError) as exc:
                    raise MpvIpcError(f"IPC quebrou lendo: {exc}") from exc
                if not chunk:
                    raise MpvIpcError("mpv fechou o IPC.")
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    try:
                        message = json.loads(line.decode("utf-8"))
                    except ValueError:
                        continue
                    if int(message.get("request_id") or -1) == request_id:
                        return message

    def _open_pipe(self, deadline_seconds: float):
        deadline = time.time() + deadline_seconds
        last_error: OSError | None = None
        while time.time() < deadline:
            if self._process.poll() is not None:
                raise MpvIpcError(f"mpv saiu sozinho (rc={self._process.returncode}).")
            try:
                handle = open(self._pipe_path, "r+b", buffering=0)  # noqa: PTH123
                return handle
            except OSError as exc:
                last_error = exc
                time.sleep(0.1)
        try:
            self._process.kill()
        except Exception:
            pass
        raise MpvIpcError(f"mpv nao abriu o IPC: {last_error}")

    def _command_ok(self, *args: object) -> None:
        response = self._send(list(args))
        if response.get("error") != "success":
            raise MpvIpcError(f"mpv recusou {args[0]}: {response.get('error')}")

    def _get(self, name: str) -> object:
        response = self._send(["get_property", name])
        if response.get("error") != "success":
            return None
        return response.get("data")

    # -- transporte (mesma API do MpvBridge) ---------------------------------
    def play_file(self, path: str) -> None:
        origin = Path(str(path)).expanduser()
        if not origin.is_file():
            raise FileNotFoundError(f"Midia nao encontrada: {path}")
        self._command_ok("loadfile", str(origin), "replace")
        self._command_ok("set_property", "pause", False)
        self._had_media = True

    def play(self) -> None:
        self._command_ok("set_property", "pause", False)

    def pause(self) -> None:
        self._command_ok("set_property", "pause", True)

    def stop(self) -> None:
        self._had_media = False
        try:
            self._command_ok("stop")
        except MpvIpcError:
            pass

    def seek(self, seconds: float) -> None:
        self._command_ok("seek", float(seconds), "absolute")

    def frame_step(self, backward: bool = False) -> None:
        self._command_ok("set_property", "pause", True)
        self._command_ok("frame-back-step" if backward else "frame-step")

    def set_loop(self, enabled: bool) -> None:
        self._command_ok("set_property", "loop-file", "inf" if enabled else "no")

    def set_volume(self, level: float) -> None:
        self._command_ok("set_property", "volume", max(0.0, min(100.0, float(level) * 100.0)))

    def snapshot(self) -> dict:
        def number(value: object) -> float:
            return float(value) if isinstance(value, (int, float)) else 0.0

        try:
            paused = self._get("pause")
            playing_pos = self._get("playlist-playing-pos")
            # Fim natural: idle descarrega e `eof-reached` some; o observavel
            # estavel e playlist sem posicao apos ter tido midia (stop limpa).
            eof = bool(self._had_media and playing_pos == -1)
            return {
                "position": number(self._get("time-pos")),
                "duration": number(self._get("duration")),
                "paused": bool(paused) if paused is not None else True,
                "eof": eof,
            }
        except MpvIpcError:
            return {"position": 0.0, "duration": 0.0, "paused": True, "eof": False}

    def wait_position(self, minimum: float, timeout: float = 15.0) -> float:
        """Bloqueia ate a posicao (testes; nunca na UI thread)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            pos = self.snapshot()["position"]
            if pos >= minimum:
                return pos
            time.sleep(0.1)
        raise TimeoutError(f"posicao {minimum}s nao alcancada em {timeout}s")

    def terminate(self) -> None:
        with self._lock:
            alive, self._alive = self._alive, False
        if alive:
            try:
                self._send(["quit"], timeout=5.0)
            except MpvIpcError:
                pass
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                self._process.kill()
            except Exception:
                pass
        pipe, self._pipe = self._pipe, None
        if pipe is not None:
            try:
                pipe.close()
            except OSError:
                pass
