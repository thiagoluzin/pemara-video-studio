"""Map asset words through the same piecewise clocks as composed Program media."""
import copy
import math

from .common import EditorSuiteError
from .group_composition import prepare_flatten_groups,sequence_source_clock
from .composition_views import _video_layout,_visible_segments
from .render_graph import to_output_time
from .temporal_map import ClipTimeMap,TemporalSegment,compose_segments
from .sequence_transcript import ruler_time


def source_segments(project,asset_id):
    """Return Program -> original-file spans, keeping every occurrence."""
    root=copy.deepcopy(project);duration=sequence_source_clock(root).duration;result=[]
    def visit(context,mapping,known,path):
        if len(path)>10:raise EditorSuiteError('SEQUENCE_CYCLE','Limite de composição excedido.',409)
        prepared=prepare_flatten_groups(context)
        sequences={**known,**{str(s['sequenceId']):s for s in prepared.get('sequences') or []}}
        clock=sequence_source_clock(prepared);layout=_video_layout(prepared,clock)
        for clip in prepared.get('clips') or []:
            if clip.get('_compositionSupport'):continue
            cid=str(clip['clipId']);video=layout.get(cid)
            position=video[0] if video else to_output_time(float(clip.get('timelineStart') or 0),clock.time_map)
            timing=ClipTimeMap.from_clip(clip)
            spans=compose_segments(mapping,_visible_segments(timing,position,video),member_start=position)
            sid=str(clip.get('sequenceId') or '')
            if sid:
                if sid in path:raise EditorSuiteError('SEQUENCE_CYCLE','Ciclo de composição.',409)
                if sid not in sequences:raise EditorSuiteError('SEQUENCE_NOT_FOUND','Sequência da transcrição indisponível.',409)
                child=sequences[sid]
                visit({**child,'settings':child.get('settings') or context.get('settings') or {}},spans,sequences,(*path,sid))
            elif str(clip.get('assetId') or '')==asset_id:
                result.extend(spans)
    if duration>0:visit(root,(TemporalSegment(0,duration,0,duration),),{},())
    return tuple(sorted(result,key=lambda s:s.output_start))


def intervals(project,asset_id,start,end):
    start=float(start);end=float(end)
    if not all(math.isfinite(x) for x in (start,end)) or start<0 or end-start<.01-1e-12:
        raise EditorSuiteError('TRANSCRIPT_TIME_INVALID','Informe um trecho válido de pelo menos 10ms.',422)
    ranges=[]
    for segment in source_segments(project,str(asset_id)):
        lo,hi=sorted((segment.source_start,segment.source_end))
        if segment.frozen:
            if start<=lo<end:raise EditorSuiteError('TRANSCRIPT_FROZEN_RANGE','O trecho contribui para uma espera sem inversa temporal única.',409)
            continue
        lo=max(lo,start);hi=min(hi,end)
        if hi<=lo:continue
        factor=(segment.output_end-segment.output_start)/(segment.source_end-segment.source_start)
        a=segment.output_start+(lo-segment.source_start)*factor;b=segment.output_start+(hi-segment.source_start)*factor
        ranges.append(tuple(sorted((a,b))))
    merged=[]
    for a,b in sorted(ranges):
        if merged and a<=merged[-1][1]+1e-10:merged[-1]=(merged[-1][0],max(merged[-1][1],b))
        else:merged.append((a,b))
    return merged


def point(project,asset_id,seconds):
    value=float(seconds);candidates=[]
    if not math.isfinite(value) or value<0:raise EditorSuiteError('TRANSCRIPT_TIME_INVALID','Instante inválido.',422)
    for segment in source_segments(project,str(asset_id)):
        lo,hi=sorted((segment.source_start,segment.source_end))
        if not segment.frozen and lo-1e-10<=value<=hi+1e-10:
            candidates.append(segment.output_start+(value-segment.source_start)*(segment.output_end-segment.output_start)/(segment.source_end-segment.source_start))
    if not candidates:raise EditorSuiteError('TRANSCRIPT_NOT_VISIBLE','Esta palavra não possui ocorrência temporal visível na sequência.',409)
    return ruler_time(project,min(candidates),sequence_source_clock(project).duration)


def extract(suite,project_id,revision,asset_id,start,end):
    from .program_splice import extract as extract_program
    with suite.lock:
        root=suite._load_project(project_id);suite._check_revision(root,revision);suite._asset(root,asset_id)
        ranges=intervals(root,asset_id,start,end)
        if not ranges:raise EditorSuiteError('TRANSCRIPT_NOT_VISIBLE','Este trecho não está na sequência.',409)
        # Resolve every original occurrence, then mutate a private clone right to left.
        result=copy.deepcopy(root)
        for a,b in reversed(ranges):
            result=extract_program(suite,result,a,b)
        return suite._decorate_project(suite._save_project(result))
