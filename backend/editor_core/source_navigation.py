"""Bounded observed-PTS navigation, independent of a file's byte size."""
from bisect import bisect_right
from fractions import Fraction
import math
import time

from .frame_index import FrameProbeError


def observed_step(probe,path,position,count,duration,fps,*,cancelled):
    point=Fraction(str(position));remaining=int(count)
    deadline=time.monotonic()+20
    hint=float(fps)
    if not math.isfinite(hint) or hint<=0:hint=30
    margin=min(4,max(.5,(abs(remaining)+3)/hint*1.5))
    for _ in range(abs(remaining)+6):
        if cancelled.is_set() or time.monotonic()>deadline:
            raise FrameProbeError('Consulta de quadros cancelada ou expirada.')
        start=max(Fraction(0),point-Fraction(str(margin)))
        end=min(Fraction(str(duration)),point+Fraction(str(margin)))
        if end<=start:raise FrameProbeError('Fonte sem intervalo de vídeo.')
        window=probe.read(path,start,end,cancelled=cancelled)
        points=tuple(p for p in window.decoder_pts if p>=0)
        if not points:raise FrameProbeError('Nenhum quadro observado nesta janela.')
        index=max(0,bisect_right(points,point+Fraction(1,1000000))-1)
        desired=index+remaining
        if desired<0:
            if start==0:desired=0
            else:
                remaining+=index
                point=points[0]
                continue
        if desired>=len(points):
            if window.reached_eof:desired=len(points)-1
            else:
                remaining-=len(points)-1-index
                point=points[-1]
                continue
        target=points[desired]
        following=points[desired+1] if desired+1<len(points) else None
        if following is None and not window.reached_eof:
            point=target;remaining=0
            continue
        return {'window':window,'point':target,'next':following}
    raise FrameProbeError('Não foi possível resolver os quadros dentro da janela limitada.')
