"""Chronological ruler <-> Program, including the aliases of legacy fades."""
import math
from .render_graph import to_output_time
from .temporal_map import TemporalSegment


def timeline_segments(points,program_end,*,begin=0.0):
    end=max([program_end,begin+1]+[program_end+raw-output for raw,output in points])+1
    edges=sorted({begin,end,*[float(raw) for raw,_out in points if begin<raw<end]})
    result=[]
    for a,b in zip(edges[:-1],edges[1:],strict=True):
        middle=(a+b)/2;delta=to_output_time(middle,points)-middle
        if result and abs(result[-1].source_start-result[-1].output_start-delta)<1e-12:
            previous=result.pop();result.append(TemporalSegment(previous.output_start,b,previous.source_start,b+delta))
        else:result.append(TemporalSegment(a,b,a+delta,b+delta))
    return tuple(result)


def program_time(seconds,points,view=None):
    # Exact ruler breakpoints use the same right-hand branch as Program.
    # Segment end values remain left limits for geometry, not frame queries.
    return to_output_time(seconds,points)


def alias_boundary(seconds,points):
    return abs(to_output_time(seconds,points)-to_output_time(math.nextafter(seconds,-math.inf),points))>1e-10


def timeline_time(seconds,points,*,hint=None):
    value=seconds
    for raw,output in points:
        if output<=seconds:value=seconds+raw-output
    if hint is None:return value
    candidates=[]
    for segment in timeline_segments(points,max(seconds,value,hint)):
        raw=seconds+segment.output_start-segment.source_start
        if (segment.output_start-1e-9<=raw<=segment.output_end+1e-9
                and abs(to_output_time(raw,points)-seconds)<1e-9):candidates.append(raw)
    return min(candidates,key=lambda x:(abs(x-hint),-x)) if candidates else value
