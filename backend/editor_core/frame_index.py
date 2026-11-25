"""PTS observados por janela, com limites e cache local independente do tamanho do arquivo."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import math
import queue
import subprocess
import threading
import time


class FrameProbeError(RuntimeError):
    pass


@dataclass(frozen=True)
class FrameProbeLimits:
    window_seconds: float = 2
    frames: int = 2048
    bytes: int = 1048576
    line_bytes: int = 4096
    timeout_seconds: float = 15
    cache_entries: int = 8
    packets: int = 4096

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (self.window_seconds, self.timeout_seconds)):
            raise ValueError("Limites temporais devem ser finitos.")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in
                   (self.frames, self.bytes, self.line_bytes, self.cache_entries, self.packets)):
            raise ValueError("Limites de contagem devem ser inteiros.")
        if min(self.window_seconds, self.frames, self.bytes, self.line_bytes,
               self.timeout_seconds, self.cache_entries, self.packets) <= 0:
            raise ValueError("Limites de consulta devem ser positivos.")


@dataclass(frozen=True)
class FramePtsWindow:
    source_path: str
    start: Fraction
    end: Fraction
    time_base: Fraction
    pts: tuple[Fraction, ...]
    scanned_frames: int
    probe_output_bytes: int
    source_fingerprint: tuple
    preroll_pts: tuple[Fraction, ...] = ()
    source_origin: Fraction = Fraction(0)
    next_pts: Fraction | None = None
    reached_eof: bool = False

    @property
    def decoder_pts(self):
        """Inclui o ultimo PTS antes da borda, necessario para trim arredondado."""
        return self.preroll_pts+self.pts+(() if self.next_pts is None else (self.next_pts,))


def _fingerprint(path):
    stat = path.stat()
    return (str(path), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)


class BoundedFrameProbe:
    """Executar no worker; nenhum indice global ou memoria proporcional a 60 GB.

    read_intervals pode buscar um keyframe anterior. Todas as linhas lidas,
    inclusive pre-roll, contam contra os limites. Excesso/cancelamento/falha
    nao devolvem nem armazenam uma janela parcial como se fosse completa.
    """

    def __init__(self, ffprobe, limits=None):
        self.ffprobe = str(ffprobe)
        self.limits = limits or FrameProbeLimits()
        self._cache = OrderedDict()
        self._lock = threading.RLock()

    def read(self, path, start, end, *, cancelled=None, source_origin=None):
        path = Path(path).resolve(strict=True)
        start, end = Fraction(str(start)), Fraction(str(end))
        origin = None if source_origin is None else Fraction(str(source_origin))
        if start < 0 or end <= start or end-start > Fraction(str(self.limits.window_seconds)):
            raise ValueError("Janela temporal excede o limite da consulta.")
        if cancelled is not None and cancelled.is_set():
            raise FrameProbeError("Consulta cancelada.")
        with self._lock:
            if cancelled is not None and cancelled.is_set():
                raise FrameProbeError("Consulta cancelada.")
            fingerprint = _fingerprint(path)
            key = (fingerprint, start, end, origin)
            if key in self._cache:
                result = self._cache.pop(key)
                self._cache[key] = result
                return result
            result = self._read(path, start, end, fingerprint, cancelled, origin)
            if cancelled is not None and cancelled.is_set():
                raise FrameProbeError("Consulta cancelada.")
            if _fingerprint(path) != fingerprint:
                raise FrameProbeError("A fonte mudou durante a consulta.")
            self._cache[key] = result
            while len(self._cache) > self.limits.cache_entries:
                self._cache.popitem(last=False)
            return result

    def _read(self, path, start, end, fingerprint, cancelled, origin):
        budget = {"bytes": 0, "deadline": time.monotonic()+self.limits.timeout_seconds}
        base = [self.ffprobe, "-v", "error", "-threads", "1", "-select_streams", "v:0"]
        metadata = [*base, "-show_streams", "-show_format", "-show_entries",
                    "stream=time_base:format=start_time", "-of", "compact", str(path)]
        tb, file_origin = None, None
        try:
            with closing(self._lines(metadata, cancelled, budget)) as lines:
                for raw in lines:
                    section, values = self._fields(raw)
                    if section == "stream":
                        tb = Fraction(values["time_base"])
                    elif section == "format":
                        file_origin = Fraction(values["start_time"])
            if tb is None or tb <= 0:
                raise FrameProbeError("FFprobe nao encontrou relogio de video.")
            if origin is None:
                origin = file_origin
            if file_origin != origin:
                raise FrameProbeError("Origem do arquivo nao corresponde ao relogio solicitado.")
            # Cortar por PTS de PACOTE perde B frames. Ler ate observar a
            # primeira imagem em ordem de apresentacao depois da janela;
            # entao encerrar esse processo local explicitamente.
            # Fim explicito por pacotes evita o comportamento inconsistente
            # observado em FFprobe 8.1 com START% sem fim. Se a guarda for
            # atingida, falhar; nunca tratar o limite como EOF da fonte.
            args = [*base, "-read_intervals", f"{float(start+origin):.9f}%+#{self.limits.packets+1}",
                    "-show_frames", "-show_packets", "-show_entries",
                    "frame=pts,best_effort_timestamp:packet=pts", "-of", "compact", str(path)]
            pts, lead, following, previous, count = [], (), None, None, 0
            packets = 0
            with closing(self._lines(args, cancelled, budget)) as lines:
                for raw in lines:
                    section, values = self._fields(raw)
                    if section == "packet":
                        packets += 1
                        if packets > self.limits.packets:
                            raise FrameProbeError("Consulta excedeu o limite de pacotes.")
                    if section != "frame":
                        continue
                    count += 1
                    if count > self.limits.frames:
                        raise FrameProbeError("Consulta excedeu o limite de quadros.")
                    value = values.get("pts")
                    if value in (None, "N/A"):
                        value = values.get("best_effort_timestamp")
                    if value in (None, "N/A"):
                        raise FrameProbeError("Quadro sem timestamp observado.")
                    point = int(value)*tb-origin
                    if previous is not None and point <= previous:
                        raise FrameProbeError("PTS ambiguos na janela observada.")
                    previous = point
                    if point < start:
                        lead = (point,)
                    elif point < end:
                        pts.append(point)
                    else:
                        following = point
                        break
            return FramePtsWindow(str(path), start, end, tb, tuple(pts), count,
                budget["bytes"], fingerprint, lead, origin, following, following is None)
        except (ValueError, KeyError) as exc:
            raise FrameProbeError("Consulta de timestamps invalida ou incompleta.") from exc

    @staticmethod
    def _fields(raw):
        fields = raw.decode("utf-8", errors="replace").strip().split("|")
        return fields[0], dict(f.split("=", 1) for f in fields[1:] if "=" in f)

    def _lines(self, args, cancelled, budget):
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        incoming = queue.Queue(maxsize=16)
        stopped = threading.Event()

        def deliver(item):
            while not stopped.is_set():
                try:
                    incoming.put(item, timeout=.05)
                    return
                except queue.Full:
                    pass

        def consume():
            try:
                while not stopped.is_set():
                    line = proc.stdout.readline(self.limits.line_bytes+1)
                    if not line:
                        break
                    deliver(line)
                    if len(line) > self.limits.line_bytes:
                        break
            except OSError as exc:
                deliver(exc)
            finally:
                deliver(None)

        thread = threading.Thread(target=consume, daemon=True)
        thread.start()
        deadline = budget["deadline"]
        try:
            while True:
                if cancelled is not None and cancelled.is_set():
                    raise FrameProbeError("Consulta cancelada.")
                if time.monotonic() >= deadline:
                    raise FrameProbeError("Consulta excedeu o tempo limite.")
                try:
                    raw = incoming.get(timeout=.05)
                except queue.Empty:
                    continue
                if raw is None:
                    break
                if isinstance(raw, OSError):
                    raise FrameProbeError("Falha na leitura do FFprobe.") from raw
                budget["bytes"] += len(raw)
                if len(raw) > self.limits.line_bytes or budget["bytes"] > self.limits.bytes:
                    raise FrameProbeError("Consulta excedeu o limite de bytes.")
                if raw.strip() and not raw.startswith((b"frame|", b"packet|", b"stream|", b"format|")):
                    raise FrameProbeError("FFprobe informou erro durante a leitura.")
                yield raw
            status = proc.wait(timeout=max(.01, deadline-time.monotonic()))
            if status:
                raise FrameProbeError("FFprobe nao concluiu a janela de video.")
        except subprocess.TimeoutExpired as exc:
            raise FrameProbeError("Consulta de timestamps invalida ou incompleta.") from exc
        finally:
            stopped.set()
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            thread.join(timeout=1)
            proc.stdout.close()
