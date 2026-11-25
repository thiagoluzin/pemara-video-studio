"""Mapa entre a fonte composta e a saida; freeze tem inversa ambigua.

Os segmentos usam os mesmos degraus de velocidade do grafo FFmpeg.
Nao projetam nem recortam os membros antes da mistura da composicao.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from .render_graph import normalize_speed, normalize_speed_ramp, speed_ramp_segments


@dataclass(frozen=True)
class TemporalSegment:
    output_start: float
    output_end: float
    source_start: float
    source_end: float

    @property
    def frozen(self) -> bool:
        return self.source_start == self.source_end


@dataclass(frozen=True)
class ClipTimeMap:
    source_start: float
    source_end: float
    source_duration: float
    rates: tuple[tuple[float, float], ...]
    reverse: bool = False
    freeze: bool = False

    @classmethod
    def from_clip(cls, clip: dict) -> ClipTimeMap:
        start = float(clip.get("sourceStart") or 0)
        duration = float(clip.get("duration") or 0)
        end = float(clip.get("sourceEnd", start + duration))
        if not all(math.isfinite(v) for v in (start, duration, end)) or duration < 0:
            raise ValueError("Janela temporal invalida.")
        if not clip.get("freeze") and abs(end-start-duration) > 1e-5:
            raise ValueError("Duracao e janela de fonte divergentes.")
        ramp = normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
        rates = (tuple((p["t"], p["speed"]) for p in ramp) if len(ramp) >= 2
                 else ((0.0, normalize_speed(clip.get("speed"))),))
        return cls(start, end, duration, rates, bool(clip.get("reverse")), bool(clip.get("freeze")))

    def consumed_at(self, output: float) -> float:
        """Integracao da rampa, inclusive handles antes/depois da janela."""
        if not math.isfinite(output):
            raise ValueError("Instante temporal invalido.")
        if output <= 0:
            return output*self.rates[0][1]
        value = 0.0
        for i, (start, rate) in enumerate(self.rates):
            end = self.rates[i+1][0] if i+1 < len(self.rates) else output
            value += max(0.0, min(output, end)-start)*rate
        return value

    @property
    def output_duration(self) -> float:
        if self.freeze:
            return self.source_duration
        if len(self.rates) == 1:
            return self.source_duration/self.rates[0][1]
        ramp = [{"t": t, "speed": rate} for t, rate in self.rates]
        return speed_ramp_segments(ramp, self.source_duration)[0]

    @property
    def segments(self) -> tuple[TemporalSegment, ...]:
        if self.source_duration <= 0:
            return ()
        if self.freeze:
            return (TemporalSegment(0, self.source_duration, self.source_start, self.source_start),)
        ramp = [{"t": t, "speed": rate} for t, rate in self.rates]
        _, rows = speed_ramp_segments(ramp, self.source_duration)
        if not rows:
            rows = [(0, self.source_duration, 0, self.rates[0][1])]
        anchor, sign = (self.source_end, -1) if self.reverse else (self.source_start, 1)
        return tuple(TemporalSegment(t, t+(b-a)/rate, anchor+sign*a, anchor+sign*b)
                     for a, b, t, rate in rows if b > a)

    def source_at(self, output: float, *, handles: bool = False) -> float:
        """Mapeia bordas de edicao; nao arredonda para outro quadro."""
        if not math.isfinite(output):
            raise ValueError("Instante temporal invalido.")
        if not handles and not -1e-9 <= output <= self.output_duration+1e-9:
            raise ValueError("Instante fora da saida.")
        if self.freeze:
            return self.source_start
        consumed = self.consumed_at(output)
        return self.source_end-consumed if self.reverse else self.source_start+consumed

    def output_at(self, source: float, *, handles: bool = False) -> float:
        """Inversa unica de uma borda; uma amostra congelada nao tem uma."""
        if self.freeze:
            raise ValueError("A amostra congelada corresponde a um intervalo de saida.")
        if not math.isfinite(source):
            raise ValueError("Instante temporal invalido.")
        if handles:
            remaining=self.source_end-source if self.reverse else source-self.source_start
            if remaining<0:return remaining/self.rates[0][1]
            for i,(start,rate) in enumerate(self.rates):
                end=self.rates[i+1][0] if i+1<len(self.rates) else math.inf
                consumed=(end-start)*rate
                if remaining<=consumed+1e-9:return start+remaining/rate
                remaining-=consumed
        for segment in self.segments:
            lo, hi = sorted((segment.source_start, segment.source_end))
            if lo-1e-9 <= source <= hi+1e-9:
                ratio = (source-segment.source_start)/(segment.source_end-segment.source_start)
                return segment.output_start+ratio*(segment.output_end-segment.output_start)
        raise ValueError("Instante fora da fonte.")

    def source_intervals(self, start: float, end: float) -> tuple[TemporalSegment, ...]:
        """Vistas da intersecao [start,end), com identidade mantida pelo chamador.

        Freeze devolve o intervalo inteiro se a amostra pertence a fonte.
        Assim o chamador pode distinguir contribuintes de gestos na espera.
        """
        if not all(math.isfinite(v) for v in (start, end)) or end < start:
            raise ValueError("Intervalo temporal invalido.")
        result = []
        for segment in self.segments:
            if segment.frozen:
                if start <= segment.source_start < end:
                    result.append(segment)
                continue
            lo, hi = sorted((segment.source_start, segment.source_end))
            lo, hi = max(lo, start), min(hi, end)
            if hi <= lo:
                continue
            a, b = (hi, lo) if self.reverse else (lo, hi)
            rate = (segment.output_end-segment.output_start)/(segment.source_end-segment.source_start)
            result.append(TemporalSegment(segment.output_start+(a-segment.source_start)*rate,
                segment.output_start+(b-segment.source_start)*rate, a, b))
        return tuple(result)


def compose_segments(parent: tuple[TemporalSegment, ...], member: tuple[TemporalSegment, ...],
                     *, member_start: float = 0) -> tuple[TemporalSegment, ...]:
    """Pai -> tempo da filha -> fonte original, sem perder handles/identidade.

    O resultado e uma vista; o chamador conserva o ID do membro autoritativo.
    Lacunas da filha permanecem lacunas. Freeze identifica a amostra que
    contribui para toda a espera, sem fingir que existe uma inversa unica.
    """
    if not math.isfinite(member_start):
        raise ValueError("Origem temporal invalida.")
    result = []
    for outer in parent:
        for inner in member:
            if outer.frozen:
                sample = outer.source_start-member_start
                if inner.output_start <= sample < inner.output_end:
                    ratio = (sample-inner.output_start)/(inner.output_end-inner.output_start)
                    source = inner.source_start+ratio*(inner.source_end-inner.source_start)
                    result.append(TemporalSegment(outer.output_start, outer.output_end, source, source))
                continue
            lo, hi = sorted((outer.source_start, outer.source_end))
            lo, hi = max(lo, inner.output_start+member_start), min(hi, inner.output_end+member_start)
            if hi <= lo:
                continue
            a, b = (hi, lo) if outer.source_end < outer.source_start else (lo, hi)
            parent_scale = (outer.output_end-outer.output_start)/(outer.source_end-outer.source_start)
            child_scale = (inner.source_end-inner.source_start)/(inner.output_end-inner.output_start)
            result.append(TemporalSegment(
                outer.output_start+(a-outer.source_start)*parent_scale,
                outer.output_start+(b-outer.source_start)*parent_scale,
                inner.source_start+(a-member_start-inner.output_start)*child_scale,
                inner.source_start+(b-member_start-inner.output_start)*child_scale))
    return tuple(sorted(result, key=lambda s: s.output_start))
