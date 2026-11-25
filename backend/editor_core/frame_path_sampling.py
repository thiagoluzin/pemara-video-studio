"""Identidade por fronteira de um caminho conectado de streams amostrados.

Cada indice vem de EOF real. Este caminho de contribuinte unico nao
representa overlays, transicoes ou interpolacao com varios contribuintes.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction


class FilterClockIndex:
    """PTS observados, com time base observado na fronteira do filtergraph.

    O muxer pode mudar o time base sem mudar o instante. Trim no grafo usa
    o relogio do filtro, portanto nao se pode usar o do arquivo intermediario.
    """

    def __init__(self, index, time_base):
        self.index = index
        self.time_base = Fraction(time_base)
        if self.time_base <= 0:
            raise ValueError("Time base do filtro invalido.")
        self.source = index.source
        self.fingerprint = index.fingerprint
        self.count = index.count

    def pts_at(self, ordinal):
        point = self.index.pts_at(ordinal)
        if (point / self.time_base).denominator != 1:
            raise ValueError("PTS nao preservado no relogio observado do filtro.")
        return point

    def lower_bound(self, point):
        lo, hi = 0, self.count
        while lo < hi:
            middle = (lo + hi) // 2
            if self.pts_at(middle) < point:
                lo = middle + 1
            else:
                hi = middle
        return lo


@dataclass(frozen=True)
class SampleBoundary:
    key: str
    sampling: object
    output_index: object


@dataclass(frozen=True)
class FramePathStep:
    boundary: str
    output_ordinal: int
    output_pts: Fraction
    source_ordinal: int
    source_pts: Fraction


class SampledFramePath:
    """Fronteiras externas primeiro; passa ordinais, sem roundtrip float."""

    def __init__(self, boundaries):
        self.boundaries = tuple(boundaries)
        if not self.boundaries or len({b.key for b in self.boundaries}) != len(self.boundaries):
            raise ValueError("Caminho vazio ou fronteiras repetidas.")
        for parent, child in zip(self.boundaries, self.boundaries[1:], strict=False):
            source, output = parent.sampling.index, child.output_index
            if (source.source, source.fingerprint, source.count, source.time_base) != (
                    output.source, output.fingerprint, output.count, output.time_base):
                raise ValueError("Fronteiras nao pertencem ao mesmo stream observado.")

    def resolve(self, output_ordinal):
        steps = []
        for boundary in self.boundaries:
            source_ordinal = boundary.sampling.source_ordinal_for_observed_frame(
                output_ordinal, boundary.output_index)
            steps.append(FramePathStep(boundary.key, output_ordinal,
                                       boundary.output_index.pts_at(output_ordinal),
                                       source_ordinal, boundary.sampling.index.pts_at(source_ordinal)))
            output_ordinal = source_ordinal
        return tuple(steps)
