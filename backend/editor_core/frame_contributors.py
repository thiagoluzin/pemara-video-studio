"""Contribuintes de streams observados; amostragem antes de cada mistura.

Pesos uniformes descrevem a mistura antes da quantizacao inteira de pixels.
Operadores espaciais/nao lineares precisam de sua propria representacao;
nao recebem um peso temporal arbitrario como se fossem dissolves.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
import struct

from .frame_sampling import _nearest
from .transitions_registry import normalize_transition_v2, resolve_transition, xfade_filter


@dataclass(frozen=True)
class FrameContributor:
    leaf_id: str
    source_path: str
    source_fingerprint: tuple
    ordinal: int
    pts: Fraction
    weight: float
    path: tuple[str, ...]


def _same_stream(a, b):
    return (a.source, a.fingerprint, a.count, a.time_base) == (
        b.source, b.fingerprint, b.count, b.time_base)


def _dense_point(index, ordinal):
    point = index.pts_at(ordinal)
    if point != ordinal * index.time_base:
        raise ValueError("Fronteira requer PTS CFR observados desde zero.")
    return point


def _float32(value):
    return struct.unpack("f", struct.pack("f", value))[0]


def _curve(progress, easing):
    if easing == "ease_in":
        return progress * progress
    if easing == "ease_out":
        return 1 - (1 - progress) * (1 - progress)
    if easing == "ease_in_out":
        return 2 * progress * progress if progress < .5 else 1 - 2 * (1 - progress) ** 2
    if easing == "ease_out_in":
        return (.5 * (1 - (1 - 2 * progress) ** 2) if progress < .5
                else .5 + .5 * (2 * progress - 1) ** 2)
    if easing == "hold":
        return float(progress >= 1)
    return progress


class FrameStream:
    def __init__(self, key, output_index):
        if not str(key):
            raise ValueError("Identidade de stream vazia.")
        self.key = str(key)
        self.output_index = output_index

    def contributors_at(self, ordinal):
        return self._visit(ordinal, ())

    def _visit(self, ordinal, ancestors):
        if id(self) in ancestors:
            raise ValueError("Ciclo no caminho de contribuintes.")
        self.output_index.pts_at(ordinal)  # Valida ordinal e fonte atual.
        result = self._resolve(ordinal, (*ancestors, id(self)))
        return tuple(replace(c, path=(self.key, *c.path)) for c in result)


class SourceFrameStream(FrameStream):
    def _resolve(self, ordinal, ancestors):
        return (FrameContributor(self.key, str(self.output_index.source), self.output_index.fingerprint,
                                 ordinal, self.output_index.pts_at(ordinal), 1.0, ()),)


class SampledFrameStream(FrameStream):
    def __init__(self, key, output_index, sampling, source):
        super().__init__(key, output_index)
        if not _same_stream(sampling.index, source.output_index):
            raise ValueError("Amostragem e fonte pertencem a streams diferentes.")
        self.sampling, self.source = sampling, source

    def _resolve(self, ordinal, ancestors):
        selected = self.sampling.source_ordinal_for_observed_frame(ordinal, self.output_index)
        return self.source._visit(selected, ancestors)


class HeldTailFrameStream(FrameStream):
    """tpad clone: contagem vem da saida real; nunca estimar quadros extras."""

    def __init__(self, key, output_index, source):
        super().__init__(key, output_index)
        if output_index.time_base != source.output_index.time_base:
            raise ValueError("Clone requer o mesmo relogio observado.")
        if output_index.count < source.output_index.count:
            raise ValueError("Clone nao pode eliminar quadros da fonte.")
        self.source = source

    def _resolve(self, ordinal, ancestors):
        _dense_point(self.output_index, ordinal)
        selected = min(ordinal, self.source.output_index.count - 1)
        _dense_point(self.source.output_index, selected)
        return self.source._visit(selected, ancestors)


class DissolveFrameStream(FrameStream):
    """Join CFR do xfade: conserva os dois ordinais e a curva aplicada."""

    def __init__(self, key, output_index, left, right, transition, *, duration, offset, fps):
        super().__init__(key, output_index)
        normalized = normalize_transition_v2(transition)
        implementation = resolve_transition(transition)
        if not normalized or normalized["type"] != "cross_dissolve":
            raise ValueError("Este operador requer dissolve; outros precisam de contribuintes espaciais/nao lineares.")
        clock = left.output_index.time_base
        if clock != right.output_index.time_base or clock != output_index.time_base:
            raise ValueError("Dissolve requer o mesmo relogio CFR observado.")
        for index in (left.output_index, right.output_index, output_index):
            _dense_point(index, 0)
        # Reutiliza a serializacao do renderer, inclusive offset arredondado.
        graph = xfade_filter(transition, duration=duration, offset=offset, fps=fps)
        options = dict(part.split("=", 1) for part in graph.split(":") if "=" in part)
        self.offset_tick = _nearest(Fraction(options["offset"]) / clock)
        self.duration_tick = _nearest(Fraction(options["duration"]) / clock)
        if self.duration_tick <= 0:
            raise ValueError("Transicao sem duracao no relogio observado.")
        self.left, self.right = left, right
        self.easing = normalized["easing"] if implementation["easing_aplicado"] else "linear"

    def _resolve(self, ordinal, ancestors):
        _dense_point(self.output_index, ordinal)
        if ordinal < self.offset_tick:
            _dense_point(self.left.output_index, ordinal)
            return self.left._visit(ordinal, ancestors)
        right_ordinal = ordinal - self.offset_tick
        _dense_point(self.right.output_index, right_ordinal)
        if ordinal >= self.left.output_index.count or right_ordinal > self.duration_tick:
            return self.right._visit(right_ordinal, ancestors)
        _dense_point(self.left.output_index, ordinal)
        # xfade calcula P em float32 decrescente; custom recebe esse P
        # convertido para double. A curva do registro usa (1-P).
        native_p = max(0.0, min(1.0, _float32(1 - _float32(
            _float32(right_ordinal) / _float32(self.duration_tick)))))
        right_weight = _curve(1 - native_p, self.easing)
        result = []
        if right_weight < 1:
            result.extend(replace(c, weight=c.weight * (1 - right_weight))
                          for c in self.left._visit(ordinal, ancestors))
        if right_weight > 0:
            result.extend(replace(c, weight=c.weight * right_weight)
                          for c in self.right._visit(right_ordinal, ancestors))
        return tuple(result)
