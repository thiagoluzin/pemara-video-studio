"""Relatório de revisão CSV; não modifica o projeto nem o histórico.

Inspirado no comando markers.exportCsv do FilmCraft (ver THIRD-PARTY.md).
Tempos/quadros usam o time_model do Pemara, sem alterar o relógio da timeline.
"""

from __future__ import annotations

import csv
import io
import math
import os
from pathlib import Path
import tempfile
from typing import Any

from .common import EditorSuiteError
from .time_model import normalize_fps, time_to_frame

MAX_REPORT_BYTES = 16 * 1024 * 1024
MAX_REPORT_MARKERS = 500
HEADERS = (
    "Projeto", "ID", "Nome", "Descrição", "Tipo", "Cor", "Estado", "Clipe", "URL",
    "Início (s)", "Fim (s)", "Duração (s)", "Quadro inicial", "Quadro final", "FPS",
)


def _text(value: Any) -> str:
    text = str(value or "")
    # Aspas CSV não impedem fórmulas no Excel/LibreOffice.
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def _seconds(value: Any) -> float:
    try:
        result = float(value or 0)
    except (ValueError, TypeError, OverflowError) as exc:
        raise EditorSuiteError("INVALID_MARKER_TIME", "Marcador com tempo inválido.") from exc
    if not math.isfinite(result) or not 0 <= result <= 86400:
        raise EditorSuiteError("INVALID_MARKER_TIME", "Marcador com tempo inválido.")
    return result


def marker_csv(project: dict) -> bytes:
    markers = project.get("markers") or []
    if not isinstance(markers, list) or len(markers) > MAX_REPORT_MARKERS:
        raise EditorSuiteError("TOO_MANY_MARKERS", "Limite de marcadores do relatório excedido.")
    fps = normalize_fps((project.get("settings") or {}).get("fps"))
    rows = []
    estimated_bytes = 512
    for marker in markers:
        if not isinstance(marker, dict):
            raise EditorSuiteError("INVALID_MARKER", "Marcador inválido no projeto.")
        start = _seconds(marker.get("time"))
        duration = _seconds(marker.get("duration"))
        end = start + duration
        text = [project.get("name"), marker.get("markerId"), marker.get("label"),
                marker.get("description"), marker.get("kind"), marker.get("color"),
                marker.get("status"), marker.get("clipId"), marker.get("url")]
        estimated_bytes += 1024 + 2 * sum(len(str(value or "").encode("utf-8")) for value in text)
        if estimated_bytes > MAX_REPORT_BYTES:
            raise EditorSuiteError("REPORT_TOO_LARGE", "Relatório de marcadores muito grande.")
        rows.append((start, str(marker.get("markerId") or ""), text, duration, end))
    output = io.StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(HEADERS)
    for start, _, text, duration, end in sorted(rows, key=lambda row: (row[0], row[1])):
        writer.writerow([*map(_text, text), f"{start:.6f}", f"{end:.6f}", f"{duration:.6f}",
                         time_to_frame(start, fps), time_to_frame(end, fps), f"{fps:g}"])
        if output.tell() > MAX_REPORT_BYTES:
            raise EditorSuiteError("REPORT_TOO_LARGE", "Relatório de marcadores muito grande.")
    result = output.getvalue().encode("utf-8-sig")
    if len(result) > MAX_REPORT_BYTES:
        raise EditorSuiteError("REPORT_TOO_LARGE", "Relatório de marcadores muito grande.")
    return result


def export_marker_csv(project: dict, output_path: str, *, protected_root: Path,
                      overwrite: bool = False) -> dict:
    raw = str(output_path or "").strip()
    if not raw or "\0" in raw or "://" in raw:
        raise EditorSuiteError("INVALID_OUTPUT_PATH", "Escolha um arquivo CSV local.")
    destination = Path(raw).expanduser().resolve()
    if destination.suffix.lower() != ".csv":
        raise EditorSuiteError("INVALID_OUTPUT_PATH", "O relatório deve usar a extensão .csv.")
    if destination.is_relative_to(protected_root.resolve()):
        raise EditorSuiteError("PROTECTED_OUTPUT_PATH", "Salve o CSV fora da pasta interna de projetos.")
    if not destination.parent.is_dir():
        raise EditorSuiteError("OUTPUT_FOLDER_MISSING", "A pasta de destino não existe.")
    content = marker_csv(project)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".pvs-markers-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
        return {"path": str(destination), "markers": len(project.get("markers") or []),
                "bytes": len(content), "revision": project.get("revision")}
    except FileExistsError as exc:
        raise EditorSuiteError("OUTPUT_EXISTS", "O arquivo já existe. Confirme a substituição.") from exc
    except OSError as exc:
        raise EditorSuiteError("OUTPUT_WRITE_FAILED", "Não foi possível salvar o CSV.") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
