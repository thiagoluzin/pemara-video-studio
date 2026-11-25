"""Lazy source-ordinal lookup on the retained render clock (at most three spans)."""
from dataclasses import dataclass
from fractions import Fraction
import math

from .frame_sampling import _fraction, _nearest
from .render_graph import fmt, normalize_speed, normalize_speed_ramp, speed_ramp_segments, clip_output_duration
from .temporal_map import ClipTimeMap
from .video_sampling import sampling_window

MICROSECOND = Fraction(1,1000000)


@dataclass(frozen=True)
class _Span:
    first: int
    stop: int
    anchor: Fraction
    shift: float
    reverse: bool
    explicit_clock: bool = False


class WindowedFrameSampleMap:
    def __init__(self, clip, index, *, output_fps, source_duration):
        if source_duration is None or not math.isfinite(source_duration) or source_duration<=0:
            raise ValueError('A janela amostrada requer duração física da fonte.')
        if str(clip.get('timeInterpolation') or 'sampling')!='sampling':
            raise ValueError('Interpolacao requer um mapa de contribuintes, nao um quadro unico.')
        self.index=index;self.output_fps=_fraction(output_fps)
        if self.output_fps<=0 or index.time_base<=0:raise ValueError('FPS/time base invalidos.')
        self.window=sampling_window(clip);self.output_duration=clip_output_duration(clip)
        self.first_tick=self.window.frame_bounds(float(self.output_fps))[0]
        base=ClipTimeMap.from_clip(self.window.timing);self.freeze=base.freeze
        expanded_reverse=base.reverse and not base.freeze and (self.window.start<0 or self.window.end>self.window.total)
        timing,lower=self.window.render_span()
        self.offset=self.window.offset+lower/self.window.rate
        self.spans=[];self.custom_anchor=False
        if expanded_reverse:
            timing=self.window.timing;self.offset=self.window.offset
            physical=max(0.,min(base.source_end,source_duration)-max(0.,base.source_start))
            first,stop=self._range(max(0.,base.source_start),duration=physical)
            observed=self._us(index.pts_at(first))
            before=max(0.,-base.consumed_at(min(0.,self.window.start)))
            after=max(0.,base.consumed_at(max(base.output_duration,self.window.end))-base.source_duration)
            cutoff=float(observed)+physical
            if before and cutoff<source_duration:
                a,b=self._range(cutoff,end=cutoff+before,allow_empty=True)
                if a<b:self.spans.append(_Span(a,b,self._us(index.pts_at(a)),-before,True,True))
            self.spans.append(_Span(first,stop,observed,max(0.,base.source_end-source_duration),True,True))
            if after and base.source_start>0:
                a,b=self._range(max(0.,base.source_start-after),end=float(observed),allow_empty=True)
                if a<b:self.spans.append(_Span(a,b,self._us(index.pts_at(a)),base.source_duration,True,True))
        else:
            start=float(timing.get('sourceStart') or 0);duration=float(timing['duration'])
            physical=min(start+duration,source_duration)-max(0.,start)
            first,stop=self._range(max(0.,start),duration=1/float(self.output_fps) if self.freeze else physical)
            if self.freeze:stop=first+1
            lead=max(0.,start+duration-source_duration) if base.reverse else max(0.,-start)
            anchor=index.pts_at(first)
            if self.window.start<0 and not base.reverse and not base.freeze:
                original_first,_=self._range(max(0.,base.source_start),duration=1)
                anchor=_fraction(float(self._us(index.pts_at(original_first)))-max(0.,-base.source_start)+base.consumed_at(lower))
                self.custom_anchor=True;lead=0.
            self.spans.append(_Span(first,stop,anchor,lead,base.reverse))
        self.speed=normalize_speed(timing.get('speed'));self.ramp=normalize_speed_ramp(timing.get('speedRamp'),self.speed)
        self.uses_ramp=len(self.ramp)>=2 and not self.freeze
        _,self.segments=speed_ramp_segments(self.ramp,float(timing['duration']))
        self.explicit_clock=expanded_reverse
        self.retimed=self.uses_ramp or abs(self.speed-1)>1e-12 or self.custom_anchor or expanded_reverse or any(s.shift for s in self.spans)

    @staticmethod
    def _us(point):return _nearest(point/MICROSECOND)*MICROSECOND

    def _range(self,start,*,duration=None,end=None,allow_empty=False):
        tb=self.index.time_base
        start=_nearest(_fraction(fmt(start))/tb)*tb
        first=self.index.lower_bound(start)
        if first==self.index.count:
            if allow_empty:return first,first
            raise ValueError('Fonte nao contem quadros depois da borda.')
        boundary=(_nearest(_fraction(fmt(end))/tb)*tb if end is not None else
            self.index.pts_at(first)+_nearest(_fraction(fmt(duration))/tb)*tb)
        stop=self.index.lower_bound(boundary)
        if stop<=first and not allow_empty:raise ValueError('Janela nao contem quadros observados.')
        return first,stop

    def _tick(self,span,ordinal):
        point=self.index.pts_at(ordinal)
        clock=MICROSECOND if self.retimed else self.index.time_base
        point=_nearest(point/clock)*clock
        anchor=(span.anchor if self.custom_anchor else _nearest(span.anchor/clock)*clock)
        consumed=point-anchor+_fraction(span.shift)
        if span.explicit_clock or self.uses_ramp:
            consumed=int(float(consumed/clock))*clock
        output=consumed
        if self.retimed:
            if self.uses_ramp:
                row=next((s for s in self.segments if consumed<_fraction(s[1])),self.segments[-1])
                a,_,offset,rate=row
                output=_fraction(offset)+(consumed-_fraction(a))/_fraction(rate)
            else:output=consumed/_fraction(self.speed)
            output=int(float(output/clock))*clock
        if abs(self.window.rate-1)>1e-12 or abs(self.offset)>1e-12:
            output=self._us(output)
            output=int(float((output/_fraction(self.window.rate)+_fraction(self.offset))/MICROSECOND))*MICROSECOND
        return _nearest(output*self.output_fps)

    def _at_tick(self,local_tick):
        if self.freeze:return self.spans[0].first
        target=self.first_tick+local_tick;best=None
        for priority,span in enumerate(self.spans):
            lo,hi=span.first,span.stop
            while lo<hi:
                middle=(lo+hi)//2
                if self._tick(span,middle)<=target:lo=middle+1
                else:hi=middle
            if lo>span.first:
                stamp=lo-1;content=span.stop-1-(stamp-span.first) if span.reverse else stamp
                candidate=(self._tick(span,stamp),priority,content)
                if best is None or candidate[:2]>=best[:2]:best=candidate
        if best is not None:return best[2]
        span=self.spans[0]
        return span.stop-1 if span.reverse else span.first

    def source_ordinal_at(self,output):
        if not math.isfinite(output) or not 0<=output<self.output_duration:raise ValueError('Amostra fora da saida.')
        return self._at_tick(math.floor(_fraction(output)*self.output_fps))

    def source_ordinal_for_observed_frame(self,ordinal,output_index):
        tick=output_index.pts_at(ordinal)*self.output_fps
        if tick.denominator!=1 or tick<0:raise ValueError('Quadro observado fora do relogio CFR da saida.')
        return self._at_tick(int(tick))

    def source_pts_at(self,output):return self.index.pts_at(self.source_ordinal_at(output))

    def source_at(self,output):return float(self.source_pts_at(output))
