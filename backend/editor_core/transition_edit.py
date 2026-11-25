"""Inspect new transition edits without changing tolerant legacy project reads."""
import copy
from .common import EditorSuiteError
from .render_graph import (GAP_TOLERANCE, MIN_TRANSITION_SECONDS, clip_output_duration,
                           gap_before, normalize_transition, transition_durations)


def transition_status(project,clip_id,requested=None):
    clip=next((c for c in project.get('clips',[]) if c.get('clipId')==clip_id),None)
    if clip is None:raise EditorSuiteError('CLIP_NOT_FOUND','Clipe não encontrado.',404)
    result=dict(available=False,maximumDuration=0.0,effectiveDuration=0.0,reason='')
    # Resolve a concrete member in its own source, and treat other owners as
    # whole effective clips rather than leaking their physical children.
    from .composition_tracks import source_context
    from .group_composition import prepare_flatten_groups
    path=list(reversed(clip.get('compositionGroupIds') or []))
    try:context=source_context(project,path,check_parents=True)
    except EditorSuiteError as exc:result['reason']=str(exc);return result
    project=prepare_flatten_groups(context)
    clip=next((c for c in project['clips'] if c.get('clipId')==clip_id),None)
    if clip is None:raise EditorSuiteError('CLIP_NOT_FOUND','Clipe não encontrado.',404)
    tid=clip.get('trackId') or clip.get('track')
    lane=next((t for t in context.get('tracks') or [] if t['trackId']==tid),{})
    if clip.get('locked') or lane.get('locked'):
        result['reason']='O clipe ou sua faixa está travado.';return result
    result.update(compositionPath=path,sourceTrackId=tid)
    if clip.get('track')!='video':
        result['reason']='A transição entre clipes exige uma faixa de vídeo; a sobreposição é composta como camada.'
        return result
    tid=clip.get('trackId') or 'video'
    clips=sorted((copy.deepcopy(c) for c in project.get('clips',[]) if c.get('track')=='video' and (c.get('trackId') or 'video')==tid),key=lambda c:(c.get('timelineStart',0),c.get('order',0),c.get('clipId','')))
    i=next(i for i,c in enumerate(clips) if c['clipId']==clip_id)
    transition=normalize_transition(requested if requested is not None else clip.get('transitionIn'))
    result['requestedDuration']=transition['duration'] if transition else 0.0
    if i==0:result['reason']='Este é o primeiro clipe da faixa: não há clipe anterior para misturar.';return result
    if gap_before(clips)[i]>GAP_TOLERANCE:
        result['reason']='Há um espaço vazio antes deste clipe. Encoste os clipes para aplicar a transição.';return result
    maximum=round(max(0,min(clip_output_duration(clips[i-1]),clip_output_duration(clips[i]))-MIN_TRANSITION_SECONDS),6)
    result['maximumDuration']=maximum
    if maximum<=0:result['reason']='Os clipes são curtos demais para reservar a sobreposição da transição.';return result
    result['available']=True
    if transition:
        clips[i]['transitionIn']=transition
        result['effectiveDuration']=transition_durations(clips)[i]
        if transition['duration']>maximum+1e-6:
            result['reason']=f'A duração máxima neste corte é {maximum:.3f} s; a transição salva será limitada no render.'
    return result


def validate_transition_edit(project,clip_id,requested):
    from .transitions_registry import LEGADOS,get_transition
    kind=str(requested.get('type') or '').strip().lower()
    if kind not in LEGADOS and get_transition(kind) is None:
        raise EditorSuiteError('INVALID_TRANSITION','Transição desconhecida.',422)
    info=transition_status(project,clip_id,requested)
    if not info['available'] or info['requestedDuration']>info['maximumDuration']+1e-6:
        raise EditorSuiteError('TRANSITION_UNAVAILABLE',info['reason'],422)
    return info
