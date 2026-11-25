"""Observed-clock live takes and non-destructive replacement of queued cuts."""
from copy import deepcopy
import math
from editor_core.common import MulticamAngleCut
from editor_core.multicam_edit import _range


def validate_cuts(angles,cuts):
    if len(cuts)>500:raise ValueError('A fila aceita no máximo 500 cortes.')
    lookup={a['angleId']:a for a in angles}
    result=sorted((MulticamAngleCut(**c).model_dump(exclude_none=True) for c in cuts),key=lambda c:c['start'])
    for i,cut in enumerate(result):
        if cut['angleId'] not in lookup:raise ValueError('Uma câmera da fila não existe mais.')
        _range(lookup[cut['angleId']],cut['start'],cut['duration'])
        if i and result[i-1]['start']+result[i-1]['duration']>cut['start']+1e-6:
            raise ValueError('Os trechos da fila não podem se sobrepor.')
    return result


def overlay(original,take):
    if not take:return deepcopy(original)
    first=take[0]['start'];last=take[-1]['start']+take[-1]['duration'];kept=[]
    for old in original:
        start=old['start'];end=start+old['duration']
        if end<=first+1e-6 or start>=last-1e-6:kept.append(deepcopy(old));continue
        if start<first-1e-6:kept.append(dict(old,duration=round(first-start,6)))
        if end>last+1e-6:kept.append(dict(old,start=round(last,6),duration=round(end-last,6)))
    return sorted(kept+deepcopy(take),key=lambda c:c['start'])


class LiveTake:
    def __init__(self,angles,original,point,angle,stream):
        self.angles={a['angleId']:deepcopy(a) for a in angles}
        self.original=deepcopy(original);self.segments=[]
        self.current={'angleId':angle,'start':round(float(point),6),'audioStream':int(stream)}
        self._point(point)

    def _point(self,point):
        if not math.isfinite(point) or point<0:raise ValueError('O quadro da tomada precisa ter tempo válido.')
        angle=self.angles[self.current['angleId']]
        if point<angle['offset']-1e-6 or point>angle['offset']+angle['outPoint']-angle['inPoint']+1e-6:
            raise ValueError('A câmera não tem imagem nesse instante.')

    def _segment(self,end):
        self._point(end)
        duration=round(end-self.current['start'],6)
        if duration<=.04:return None
        _range(self.angles[self.current['angleId']],self.current['start'],duration)
        return dict(self.current,duration=duration)

    def change(self,point,angle,stream):
        if angle==self.current['angleId'] and int(stream)==self.current['audioStream']:return
        # Decoder-confirmed boundaries can land within the same source frame.
        # Coalesce that transient instead of inventing a zero-duration clip.
        boundary=max(self.current['start'],round(float(point),6))
        old=self._segment(boundary)
        previous=self.current
        try:
            self.current={'angleId':angle,'start':boundary if old else previous['start'],'audioStream':int(stream)}
            self._point(self.current['start'])
        except Exception:
            self.current=previous;raise
        if old:self.segments.append(old)

    def preview(self,end):
        last=self._segment(max(self.current['start'],float(end)))
        return overlay(self.original,self.segments+([last] if last else []))
