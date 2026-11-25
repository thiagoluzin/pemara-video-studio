"""Identidade amostrada por FPS; nao altera as bordas de ClipTimeMap.

PTS devem vir da fonte decodificada, nao de FPS medio do asset. O reverse
inverte conteudo, mas conserva a ordem dos timestamps, como o filtro FFmpeg.
Este mapa cobre timeInterpolation=sampling; quadros interpolados exigem
contribuintes/ponderacoes, nao uma identidade de fonte inventada.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction
import math

from .render_graph import fmt, normalize_speed_ramp, normalize_speed, speed_ramp_segments, clip_output_duration


def _fraction(value):
    return value if isinstance(value, Fraction) else Fraction(str(value))


def _nearest(value: Fraction) -> int:
    # AV_ROUND_NEAR_INF: empates sao afastados de zero.
    if value < 0:
        return -_nearest(-value)
    return (2*value.numerator+value.denominator)//(2*value.denominator)


def _sample_tick(point, first, tb, fps, ramp, speed, segments, retimed):
    clock = Fraction(1, 1000000) if retimed else tb
    elapsed = (_nearest(point / clock) - _nearest(first / clock)) * clock
    if retimed:
        if len(ramp) >= 2:
            row = next((s for s in segments if elapsed < _fraction(s[1])), segments[-1])
            consumed, _, offset, rate = row
            output = _fraction(offset) + (elapsed - _fraction(consumed)) / _fraction(rate)
        else:
            output = elapsed / _fraction(speed)
        elapsed = int(float(output / clock)) * clock
    return _nearest(elapsed * fps)


@dataclass(frozen=True)
class FrameSampleMap:
    output_fps: Fraction
    frame_ticks: tuple[int, ...]
    source_pts: tuple[Fraction, ...]
    output_duration: float
    freeze: bool = False
    pad_start: bool = False

    @classmethod
    def from_clip(cls, clip, source_pts, *, source_time_base, output_fps, source_duration=None):
        """Espelha trim/reverse/settb/setpts/fps sobre PTS observados.

        Nao infere VFR a partir de avg_frame_rate. Source PTS e time_base
        sao relativos ao mesmo relogio entregue ao grafo de render.
        """
        fps, tb = _fraction(output_fps), _fraction(source_time_base)
        if fps <= 0 or tb <= 0:
            raise ValueError("FPS/time base invalidos.")
        pts = tuple(_fraction(p) for p in source_pts)
        if any(b <= a for a, b in zip(pts, pts[1:], strict=False)):
            raise ValueError("PTS devem estar em ordem de apresentacao estritamente crescente.")
        if clip.get('frameSamplingWindow') is not None:
            from .window_sampling import WindowedFrameSampleMap
            class DenseIndex:
                time_base=tb
                count=len(pts)
                def lower_bound(self,point):return bisect_left(pts,point)
                def pts_at(self,ordinal):
                    if not 0<=ordinal<len(pts):raise ValueError('Ordinal fora da fonte.')
                    return pts[ordinal]
            mapping=WindowedFrameSampleMap(clip,DenseIndex(),output_fps=fps,source_duration=source_duration)
            if mapping.freeze:
                return cls(fps,(0,),(pts[mapping.spans[0].first],),mapping.output_duration,True,True)
            rows=[]
            for span in mapping.spans:
                for ordinal in range(span.first,span.stop):
                    content=span.stop-1-(ordinal-span.first) if span.reverse else ordinal
                    rows.append((mapping._tick(span,ordinal)-mapping.first_tick,pts[content]))
            rows.sort(key=lambda row:row[0])
            return cls(fps,tuple(row[0] for row in rows),tuple(row[1] for row in rows),mapping.output_duration,False,True)
        start = _fraction(fmt(max(0, float(clip.get("sourceStart") or 0))))
        duration = float(clip.get("duration") or 0)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Duracao invalida.")
        freeze = bool(clip.get("freeze"))
        start = _nearest(start/tb)*tb
        candidates = tuple(p for p in pts if start <= p)
        if not candidates:
            raise ValueError("Janela nao contem quadros observados.")
        # trim=duration conta a partir do primeiro PTS que passou start,
        # nao a partir da borda numerica solicitada (trim.c first_pts).
        span = _fraction(fmt(float(1/fps))) if freeze else _fraction(fmt(duration))
        end = candidates[0]+_nearest(span/tb)*tb
        selected = tuple(p for p in candidates if p < end)
        if freeze:
            selected = selected[:1]  # trim=end_frame=1, pad antes de fps
        if not selected:
            raise ValueError("Janela nao contem quadros observados.")
        if str(clip.get("timeInterpolation") or "sampling") != "sampling":
            raise ValueError("Interpolacao requer um mapa de contribuintes, nao um quadro unico.")
        sources = selected[::-1] if clip.get("reverse") and not freeze else selected
        ramp = normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
        speed = normalize_speed(clip.get("speed"))
        retimed = not freeze and (len(ramp) >= 2 or abs(speed-1) > 1e-12)
        _, segments = speed_ramp_segments(ramp, duration)
        ticks = [_sample_tick(p, selected[0], tb, fps, ramp, speed, segments, retimed) for p in selected]
        return cls(fps, tuple(ticks), sources, clip_output_duration(clip), freeze)

    def source_at(self, output: float) -> float:
        """Quadro que ocupa o instante; nao e a inversa de uma borda."""
        return float(self.source_pts_at(output))

    def source_pts_at(self, output):
        """PTS exato; evita perder a identidade ao converter para float."""
        if not math.isfinite(output) or not 0 <= output < self.output_duration:
            raise ValueError("Amostra fora da saida.")
        tick = math.floor(_fraction(output)*self.output_fps)
        if self.freeze:
            tick = 0
        index = bisect_right(self.frame_ticks, tick)-1
        if index < 0:
            if self.pad_start:return self.source_pts[0]
            raise ValueError("Amostra anterior ao primeiro quadro.")
        return self.source_pts[index]


@dataclass(frozen=True)
class IndexedFrameSampleMap:
    """Mesma regra de amostragem, com busca binaria em PTS paginados.

    Reverse troca a identidade pelo ordinal oposto, nao espelha segundos
    (isso seria incorreto para VFR). Nenhuma lista proporcional ao clipe.
    """
    index: object
    output_fps: Fraction
    first_ordinal: int
    stop_ordinal: int
    first_pts: Fraction
    output_duration: float
    freeze: bool
    reverse: bool
    ramp: tuple
    speed: float
    segments: tuple
    retimed: bool

    @classmethod
    def from_clip(cls, clip, index, *, output_fps, source_duration=None):
        if clip.get('frameSamplingWindow') is not None:
            from .window_sampling import WindowedFrameSampleMap
            return WindowedFrameSampleMap(clip,index,output_fps=output_fps,source_duration=source_duration)
        fps, tb = _fraction(output_fps), index.time_base
        if fps <= 0 or tb <= 0:
            raise ValueError("FPS/time base invalidos.")
        duration = float(clip.get("duration") or 0)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Duracao invalida.")
        if str(clip.get("timeInterpolation") or "sampling") != "sampling":
            raise ValueError("Interpolacao requer um mapa de contribuintes, nao um quadro unico.")
        start = _fraction(fmt(max(0, float(clip.get("sourceStart") or 0))))
        start = _nearest(start / tb) * tb
        first = index.lower_bound(start)
        if first == index.count:
            raise ValueError("Fonte nao contem quadros depois da borda.")
        first_pts = index.pts_at(first)
        freeze = bool(clip.get("freeze"))
        span = _fraction(fmt(float(1 / fps))) if freeze else _fraction(fmt(duration))
        stop = first + 1 if freeze else index.lower_bound(first_pts + _nearest(span / tb) * tb)
        if stop <= first:
            raise ValueError("Janela nao contem quadros observados.")
        ramp = normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
        speed = normalize_speed(clip.get("speed"))
        _, segments = speed_ramp_segments(ramp, duration)
        retimed = not freeze and (len(ramp) >= 2 or abs(speed - 1) > 1e-12)
        return cls(index, fps, first, stop, first_pts, clip_output_duration(clip),
                   freeze, bool(clip.get("reverse")) and not freeze,
                   tuple(ramp), speed, tuple(segments), retimed)

    def source_ordinal_at(self, output):
        """Identidade observada sem ida e volta por segundos em float."""
        if not math.isfinite(output) or not 0 <= output < self.output_duration:
            raise ValueError("Amostra fora da saida.")
        return self._source_ordinal_at_tick(math.floor(_fraction(output) * self.output_fps))

    def source_ordinal_for_observed_frame(self, ordinal, output_index):
        """Consulta um quadro existente, inclusive a cauda arredondada por fps.

        A duracao continua delimita gestos de edicao; a contagem observada
        delimita o stream entregue ao pai. Nao estende a saida por estimativa.
        """
        point = output_index.pts_at(ordinal)  # Valida ordinal e identidade.
        tick = point * self.output_fps
        if tick.denominator != 1 or tick < 0:
            raise ValueError("Quadro observado fora do relogio CFR da saida.")
        return self._source_ordinal_at_tick(int(tick))

    def _source_ordinal_at_tick(self, tick):
        if self.freeze:
            self.index.pts_at(self.first_ordinal)  # Verificar identidade da fonte.
            return self.first_ordinal
        lo, hi = self.first_ordinal, self.stop_ordinal
        while lo < hi:
            middle = (lo + hi) // 2
            sample = _sample_tick(self.index.pts_at(middle), self.first_pts,
                                  self.index.time_base, self.output_fps,
                                  self.ramp, self.speed, self.segments, self.retimed)
            if sample <= tick:
                lo = middle + 1
            else:
                hi = middle
        ordinal = lo - 1
        if ordinal < self.first_ordinal:
            raise ValueError("Amostra anterior ao primeiro quadro.")
        if self.reverse:
            ordinal = self.stop_ordinal - 1 - (ordinal - self.first_ordinal)
        return ordinal

    def source_pts_at(self, output):
        return self.index.pts_at(self.source_ordinal_at(output))

    def source_at(self, output):
        return float(self.source_pts_at(output))
