"""Medicao pura de sobreposicao de falantes e silencio na diarizacao (P113).

Trabalha sobre os trechos ja diarizados do indice de conteudo e,
opcionalmente, sobre uma referencia rotulada. Nao usa microfone, modelo,
arquivo de audio nem audicao: as metricas sao integrais de intervalos no
tempo. E o que permite avaliar a qualidade da diarizacao de forma repetivel
sem depender de uma escuta humana.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
import math
from typing import Any, Iterable

EPS = 1e-9


def _finite(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed if math.isfinite(parsed) else default


def _round(value: float) -> float:
    return round(max(0.0, float(value)), 6)


def _speaker_label(row: dict, label_key: str | None) -> str:
    candidates = ([row.get(label_key)] if label_key else []) + [row.get('speakerId'), row.get('text')]
    for candidate in candidates:
        if candidate is None:
            continue
        text = str(candidate).strip()
        if text:
            return text
    return '?'


def _intervals(rows: Iterable[dict] | None, start: float, end: float,
               label_key: str | None = None) -> list[tuple[float, float, str]]:
    """Normaliza trechos: recorta na janela, descarta invalidos e rotula."""
    result: list[tuple[float, float, str]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        a_raw = _finite(row.get('start'), math.nan)
        b_raw = _finite(row.get('end'), math.nan)
        if not math.isfinite(a_raw) or not math.isfinite(b_raw):
            continue
        a = max(start, a_raw)
        b = min(end, b_raw)
        if b - a <= EPS:
            continue
        result.append((a, b, _speaker_label(row, label_key)))
    return sorted(result)


def _segments(intervals: list[tuple[float, float, str]]):
    """Sweep line: cada trecho elementar traz os falantes simultaneos."""
    events: dict[float, list[tuple[int, str]]] = defaultdict(list)
    for a, b, speaker in intervals:
        events[a].append((1, speaker))
        events[b].append((-1, speaker))
    times = sorted(events)
    active: dict[str, int] = defaultdict(int)
    result = []
    for index, moment in enumerate(times):
        for delta, speaker in events[moment]:
            active[speaker] += delta
        if index + 1 == len(times):
            break
        following = times[index + 1]
        if following - moment <= EPS:
            continue
        speakers = tuple(sorted(s for s, count in active.items() if count > 0))
        if speakers:
            result.append((moment, following, speakers))
    return result


def _merge(intervals: list[tuple[float, float, str]]) -> list[tuple[float, float]]:
    """Uniao de intervalos, ignorando o falante (tempo de fala)."""
    merged: list[tuple[float, float]] = []
    for a, b in sorted((a, b) for a, b, _ in intervals):
        if merged and a <= merged[-1][1] + EPS:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _gaps(merged: list[tuple[float, float]], start: float,
          end: float) -> list[tuple[float, float]]:
    """Complemento da fala dentro da janela = silencio."""
    if end <= start:
        return []
    if not merged:
        return [(start, end)]
    gaps = []
    cursor = start
    for a, b in merged:
        if a - cursor > EPS:
            gaps.append((cursor, a))
        cursor = max(cursor, b)
    if end - cursor > EPS:
        gaps.append((cursor, end))
    return gaps


def _length(spans: list[tuple[float, float]]) -> float:
    return sum(b - a for a, b in spans if b - a > EPS)


def _intersection(first: list[tuple[float, float]],
                  second: list[tuple[float, float]]) -> float:
    total = 0.0
    i = j = 0
    while i < len(first) and j < len(second):
        a = max(first[i][0], second[j][0])
        b = min(first[i][1], second[j][1])
        if b - a > EPS:
            total += b - a
        if first[i][1] < second[j][1]:
            i += 1
        else:
            j += 1
    return total


def _prf(detected: list[tuple[float, float]],
         reference: list[tuple[float, float]]) -> dict[str, float]:
    d = _length(detected)
    r = _length(reference)
    if d <= EPS and r <= EPS:
        return {'precision': 1.0, 'recall': 1.0, 'f1': 1.0}
    if d <= EPS or r <= EPS:
        return {'precision': 0.0, 'recall': 0.0, 'f1': 0.0}
    intersection = _intersection(detected, reference)
    precision = intersection / d
    recall = intersection / r
    f1 = 2 * precision * recall / (precision + recall) if precision + recall > EPS else 0.0
    return {'precision': round(precision, 6), 'recall': round(recall, 6),
            'f1': round(f1, 6)}


def _medicoes(intervals, start, end):
    segments = _segments(intervals)
    merged = _merge(intervals)
    speech = _length(merged)
    silence = max(0.0, end - start - speech)
    overlap_spans = [(a, b) for a, b, speakers in segments if len(speakers) >= 2]
    overlap = _length(overlap_spans)
    by_speaker: dict[str, float] = defaultdict(float)
    by_pair: dict[str, float] = defaultdict(float)
    for a, b, speakers in segments:
        for speaker in speakers:
            by_speaker[speaker] += b - a
        for pair in combinations(speakers, 2):
            by_pair[f'{pair[0]}|{pair[1]}'] += b - a
    return {
        'speech': merged,
        'silence': _gaps(merged, start, end),
        'overlap': overlap_spans,
        'speechSeconds': _round(speech),
        'silenceSeconds': _round(silence),
        'overlapSeconds': _round(overlap),
        'bySpeaker': {key: _round(value) for key, value in sorted(by_speaker.items())},
        'byPair': {key: _round(value) for key, value in sorted(by_pair.items())},
        'segments': [{'start': _round(a), 'end': _round(b), 'speakers': list(speakers),
                      'overlap': len(speakers) >= 2} for a, b, speakers in segments],
    }


def diarization_metrics(rows: Iterable[dict] | None, *, start: float = 0.0,
                        end: float | None = None,
                        reference: Iterable[dict] | None = None,
                        label_key: str | None = None) -> dict[str, Any]:
    """Mede fala, silencio e sobreposicao; compara com uma referencia opcional.

    `overlapRatio` usa a janela inteira; `overlapSpeechRatio` usa o tempo de
    fala. A referencia nao precisa usar os mesmos identificadores de falante:
    a comparacao e por intervalos de fala/sobreposicao/silencio, nao por
    correspondencia de nomes (rotulos podem ser corrigidos manualmente).
    """
    inicio = max(0.0, _finite(start, 0.0))
    candidatos = [row for row in (rows or []) if isinstance(row, dict)]
    referencia = [row for row in (reference or []) if isinstance(row, dict)]
    if end is None:
        fim = max([inicio] + [_finite(row.get('end'), inicio) for row in candidatos + referencia])
    else:
        fim = max(inicio, _finite(end, inicio))
    window = max(0.0, fim - inicio)
    detected = _intervals(candidatos, inicio, fim, label_key)
    medido = _medicoes(detected, inicio, fim)
    report: dict[str, Any] = {
        'window': [_round(inicio), _round(fim)],
        'windowSeconds': _round(window),
        'rowCount': len(detected),
        'speakerCount': len(medido['bySpeaker']),
        'speechSeconds': medido['speechSeconds'],
        'silenceSeconds': medido['silenceSeconds'],
        'overlapSeconds': medido['overlapSeconds'],
        'speechRatio': _round(medido['speechSeconds'] / window) if window > EPS else 0.0,
        'silenceRatio': _round(medido['silenceSeconds'] / window) if window > EPS else 0.0,
        'overlapRatio': _round(medido['overlapSeconds'] / window) if window > EPS else 0.0,
        'overlapSpeechRatio': (_round(medido['overlapSeconds'] / medido['speechSeconds'])
                               if medido['speechSeconds'] > EPS else 0.0),
        'speakerSeconds': medido['bySpeaker'],
        'overlapByPair': medido['byPair'],
        'speechIntervals': [[_round(a), _round(b)] for a, b in medido['speech']],
        'silenceIntervals': [[_round(a), _round(b)] for a, b in medido['silence']],
        'overlapIntervals': [[_round(a), _round(b)] for a, b in medido['overlap']],
        'segments': medido['segments'],
    }
    if reference is not None:
        ref_intervals = _intervals(referencia, inicio, fim, label_key)
        esperado = _medicoes(ref_intervals, inicio, fim)
        report['reference'] = {
            'rowCount': len(ref_intervals),
            'speakerCount': len(esperado['bySpeaker']),
            'speechSeconds': esperado['speechSeconds'],
            'silenceSeconds': esperado['silenceSeconds'],
            'overlapSeconds': esperado['overlapSeconds'],
            'speech': _prf(medido['speech'], esperado['speech']),
            'silence': _prf(medido['silence'], esperado['silence']),
            'overlap': _prf(medido['overlap'], esperado['overlap']),
        }
    return report
