"""Indice de PTS em disco: EOF real e ordinais, sem lista global em RAM.

Construir no worker. A leitura integral pode ser demorada, sobretudo em 4K;
cancelamento/progresso sao explicitos. Nunca publicar um indice parcial.
"""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time

from .frame_index import BoundedFrameProbe, FrameProbeError, _fingerprint


class FrameOrdinalIndex:
    VERSION = 1
    PAGE_SIZE = 128
    CACHE_PAGES = 8
    BATCH_SIZE = 256

    def __init__(self, path, source, fingerprint, time_base, origin, count):
        self.path = Path(path)
        self.source = Path(source)
        self.fingerprint = tuple(fingerprint)
        self.time_base = Fraction(time_base)
        self.origin = Fraction(origin)
        self.count = int(count)
        self._connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                          check_same_thread=False)
        self._connection.execute("PRAGMA cache_size=-2048")
        self._pages = OrderedDict()
        self._lock = threading.RLock()
        self._closed = False

    @classmethod
    def build(cls, ffprobe, source, directory, *, cancelled=None,
              timeout_seconds=3600, progress=None):
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Tempo de indexacao deve ser positivo e finito.")
        source = Path(source).resolve(strict=True)
        fingerprint = _fingerprint(source)
        cls._check_cancelled(cancelled)
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        identity = json.dumps([cls.VERSION, fingerprint], ensure_ascii=False)
        target = directory / (hashlib.sha256(identity.encode()).hexdigest() + ".sqlite")
        if target.exists():
            try:
                with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as db:
                    meta = json.loads(db.execute("SELECT value FROM metadata WHERE key='complete'").fetchone()[0])
                    last = db.execute("SELECT max(ordinal) FROM frames").fetchone()[0]
                if (meta["version"] == cls.VERSION and tuple(meta["fingerprint"]) == fingerprint
                        and meta["count"] > 0 and last == meta["count"] - 1):
                    cls._check_cancelled(cancelled)
                    if _fingerprint(source) != fingerprint:
                        raise FrameProbeError("A fonte mudou durante a consulta do indice.")
                    return cls(target, source, fingerprint, meta["time_base"], meta["origin"], meta["count"])
            except (sqlite3.Error, ValueError, KeyError, TypeError):
                pass  # Um cache incompleto/corrompido exige nova leitura real.
        fd, temporary_name = tempfile.mkstemp(prefix=target.stem + "-", suffix=".partial", dir=directory)
        os.close(fd)
        temporary = Path(temporary_name)
        reader = BoundedFrameProbe(ffprobe)
        budget = {"bytes": 0, "deadline": time.monotonic() + timeout_seconds}
        base = [str(ffprobe), "-v", "error", "-threads", "1", "-select_streams", "v:0"]
        try:
            tb, origin = None, None
            metadata_args = [*base, "-show_streams", "-show_format", "-show_entries",
                             "stream=time_base:format=start_time", "-of", "compact", str(source)]
            with closing(reader._lines(metadata_args, cancelled, budget)) as lines:
                for raw in lines:
                    section, values = reader._fields(raw)
                    if section == "stream":
                        tb = Fraction(values["time_base"])
                    elif section == "format":
                        origin = Fraction(values["start_time"])
            if tb is None or tb <= 0 or origin is None:
                raise FrameProbeError("Fonte sem relogio observado para indexacao.")
            args = [*base, "-show_frames", "-show_entries", "frame=pts,best_effort_timestamp",
                    "-of", "compact", str(source)]
            count, previous, batch = 0, None, []
            text_bytes = budget["bytes"]
            budget["bytes"] = 0
            with closing(sqlite3.connect(temporary)) as db:
                db.execute("PRAGMA cache_size=-2048")
                db.execute("PRAGMA temp_store=FILE")
                db.execute("CREATE TABLE frames (ordinal INTEGER PRIMARY KEY, pts INTEGER UNIQUE NOT NULL)")
                db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                with closing(reader._lines(args, cancelled, budget)) as lines:
                    for raw in lines:
                        # _lines limita linha/fila/deadline; o total vai para o
                        # disco. Reiniciar so o contador textual, nunca o prazo.
                        text_bytes += budget["bytes"]
                        budget["bytes"] = 0
                        section, values = reader._fields(raw)
                        if section != "frame":
                            raise FrameProbeError("Linha inesperada no indice de quadros.")
                        value = values.get("pts")
                        if value in (None, "N/A"):
                            value = values.get("best_effort_timestamp")
                        if value in (None, "N/A"):
                            raise FrameProbeError("Quadro sem PTS observado.")
                        tick = int(value)
                        if previous is not None and tick <= previous:
                            raise FrameProbeError("PTS ambiguos no indice de quadros.")
                        previous = tick
                        batch.append((count, tick))
                        count += 1
                        if len(batch) == cls.BATCH_SIZE:
                            db.executemany("INSERT INTO frames VALUES (?, ?)", batch)
                            db.commit()
                            batch.clear()
                            if progress is not None:
                                progress(count)
                # _lines terminou com status zero: EOF real, sem cap/seek.
                if count == 0:
                    raise FrameProbeError("Fonte sem quadros observados.")
                cls._check_cancelled(cancelled)
                if _fingerprint(source) != fingerprint:
                    raise FrameProbeError("A fonte mudou durante a indexacao.")
                db.executemany("INSERT INTO frames VALUES (?, ?)", batch)
                meta = {"version": cls.VERSION, "fingerprint": fingerprint,
                        "time_base": str(tb), "origin": str(origin), "count": count,
                        "probe_output_bytes": text_bytes}
                db.execute("INSERT INTO metadata VALUES ('complete', ?)", (json.dumps(meta),))
                db.commit()
            cls._check_cancelled(cancelled)
            if _fingerprint(source) != fingerprint:
                raise FrameProbeError("A fonte mudou antes da publicacao do indice.")
            temporary.replace(target)
            return cls(target, source, fingerprint, tb, origin, count)
        except (ValueError, KeyError, sqlite3.Error) as exc:
            raise FrameProbeError("Indexacao de quadros invalida ou incompleta.") from exc
        finally:
            # Remover somente o temporario criado por esta chamada.
            temporary.unlink(missing_ok=True)
            Path(str(temporary) + "-journal").unlink(missing_ok=True)

    @staticmethod
    def _check_cancelled(cancelled):
        if cancelled is not None and cancelled.is_set():
            raise FrameProbeError("Indexacao cancelada.")

    def _check_source(self):
        if self._closed:
            raise FrameProbeError("Indice fechado.")
        if _fingerprint(self.source) != self.fingerprint:
            raise FrameProbeError("Indice nao corresponde mais a fonte.")

    def pts_at(self, ordinal):
        if not isinstance(ordinal, int) or isinstance(ordinal, bool) or not 0 <= ordinal < self.count:
            raise ValueError("Ordinal fora da fonte.")
        with self._lock:
            self._check_source()
            page = ordinal // self.PAGE_SIZE
            if page in self._pages:
                rows = self._pages.pop(page)
            else:
                start = page * self.PAGE_SIZE
                rows = tuple(r[0] for r in self._connection.execute(
                    "SELECT pts FROM frames WHERE ordinal>=? AND ordinal<? ORDER BY ordinal",
                    (start, min(start + self.PAGE_SIZE, self.count))))
                if len(rows) != min(self.PAGE_SIZE, self.count - start):
                    raise FrameProbeError("Pagina de quadros incompleta.")
            self._pages[page] = rows
            while len(self._pages) > self.CACHE_PAGES:
                self._pages.popitem(last=False)
            return rows[ordinal % self.PAGE_SIZE] * self.time_base - self.origin

    def lower_bound(self, normalized_pts):
        threshold = (Fraction(normalized_pts) + self.origin) / self.time_base
        tick = -((-threshold.numerator) // threshold.denominator)
        with self._lock:
            self._check_source()
            row = self._connection.execute("SELECT ordinal FROM frames WHERE pts>=? ORDER BY pts LIMIT 1", (tick,)).fetchone()
            return self.count if row is None else row[0]

    def close(self):
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._pages.clear()
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
