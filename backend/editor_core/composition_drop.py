"""Place a library asset by its visible entry in an owner-local source track."""
import copy
import math
from dataclasses import dataclass
from .common import ClipCreate,EditorSuiteError
from .timeline import MAX_CLIPS
from .composition_tracks import source_context,track_view_id
from .composition_views import (
    _view_contexts,parent_program_layout,composition_view_model,
    composition_member_clock_point,composition_member_root_time,
)
from .group_composition import composition_member_origin,ensure_member_storage,sequence_source_clock,prepare_flatten_groups
from .temporal_map import ClipTimeMap
from .render_graph import clip_output_duration


@dataclass(frozen=True)
class _Reference:
    member_id: str
    group_path: tuple
    held_contributor: bool = False


def _destination(project,path,root_time):
    if not path or not math.isfinite(root_time) or not 0<=root_time<=86400:
        raise EditorSuiteError('INVALID_TIME','Escolha um ponto válido na composição.')
    from .root_clock import program_time
    point=program_time(root_time,sequence_source_clock(project).time_map);reverse=False;origin=0.0
    for depth,(owner,_child,parent) in enumerate(_view_contexts(project,_Reference('',tuple(path)))):
        group=next(g for g in owner['compositionGroups'] if g['groupId']==path[depth])
        members=[c for c in owner['clips'] if (c.get('compositionGroupIds') or [None])[-1]==path[depth]]
        origin+=composition_member_origin(group,members)-float(group.get('sourceOffset') or 0)
        mapping=ClipTimeMap.from_clip(parent)
        if mapping.freeze:raise EditorSuiteError('COMPOSITION_FROZEN_VIEW','Abra a fonte para inserir em uma composição congelada.')
        position=parent_program_layout(owner,parent)[0]
        local=point-position
        if not -1e-9<=local<=mapping.output_duration+1e-9:
            raise EditorSuiteError('COMPOSITION_VIEW_OUT_OF_RANGE','Escolha um ponto dentro da janela desta composição.')
        point=mapping.source_at(max(0,min(mapping.output_duration,local)))
        reverse=reverse!=mapping.reverse
    return point,reverse,origin


def _check_transition_neighbors(context,clip):
    lane=lambda c:str(c.get('trackId') or c['track'])
    ordered=sorted((c for c in prepare_flatten_groups(context)['clips'] if c['track']=='video' and lane(c)==lane(clip)),
        key=lambda c:(float(c['timelineStart']),int(c.get('order') or 0),c['clipId']))
    expanded=sorted([*ordered,clip],key=lambda c:(float(c['timelineStart']),int(c.get('order') or 0),c['clipId']))
    previous={c['clipId']:ordered[i-1]['clipId'] if i else None for i,c in enumerate(ordered)}
    for i,c in enumerate(expanded):
        if c is clip or not c.get('transitionIn'):continue
        current=expanded[i-1]['clipId'] if i else None
        if current!=previous[c['clipId']]:
            raise EditorSuiteError('COMPOSITION_TRANSITION_PLACEMENT','Use uma faixa interna livre para preservar a transição existente.')


def prepare_source_drop(suite,project,path,track_id,asset_id,root_time,token):
    if len(project['clips'])>=MAX_CLIPS:raise EditorSuiteError('TOO_MANY_CLIPS','Limite de clipes atingido.')
    if not path or composition_view_model(project,path[0])['contextToken']!=token:
        raise EditorSuiteError('COMPOSITION_VIEW_STALE','A composição mudou. Arraste novamente.')
    context=source_context(project,path,check_parents=True)
    lane=next((t for t in context['tracks'] if t['trackId']==track_id),None)
    if lane is None:raise EditorSuiteError('TRACK_NOT_FOUND','A faixa interna não existe.')
    suite._edit_track_ids(context,{track_id},False)
    point,reverse,origin=_destination(project,path,root_time)
    working={**project,**context, 'projectId':project['projectId'],'revision':project['revision']}
    clip=suite._prepare_added_clip(working,ClipCreate(expectedRevision=project['revision'],track=lane['kind'],
        trackId=track_id,assetId=asset_id,timelineStart=0))
    duration=clip_output_duration(clip);anchor=duration if reverse else 0
    clip['timelineStart']=point-anchor
    clip['order']=max((int(c.get('order') or 0) for c in context['clips']),default=-1)+1
    result=copy.deepcopy(project);clip['timelineStart']+=origin;clip['compositionGroupIds']=list(reversed(path))
    result['clips'].append(clip);reference=_Reference(clip['clipId'],tuple(path))
    ensure_member_storage(result)
    for _ in range(16):
        suite._reflow_video(result)
        current=composition_member_root_time(result,reference,anchor,timeline_hint=root_time)
        if abs(current-root_time)<=1e-7:break
        correction=composition_member_clock_point(result,reference,root_time)['memberOutputTime']-anchor
        clip['timelineStart']+=correction
        ensure_member_storage(result)
    else:raise EditorSuiteError('COMPOSITION_MOVE_AMBIGUOUS','Não foi possível conservar o ponto de entrada deste trecho.')
    # Existing transitions keep their contributors; no silent reassignment of a fade.
    local=copy.deepcopy(clip);local['timelineStart']-=_destination(result,path,root_time)[2]
    _check_transition_neighbors(context,local)
    model=composition_view_model(result,path[0]);views=[v for v in model['views'] if v['clipId']==clip['clipId']]
    if not views:raise EditorSuiteError('COMPOSITION_VIEW_OUT_OF_RANGE','O trecho não aparece na janela escolhida.')
    entries=[v for v in views if abs(v['timelineStart']-root_time)<=1e-6]
    if not entries:raise EditorSuiteError('COMPOSITION_MOVE_AMBIGUOUS','A entrada visível não coincide com o destino escolhido.')
    start=root_time;end=max(v['timelineEnd'] for v in views)
    plan=dict(valid=True,placementScope='composition',projectId=project['projectId'],sequenceId=project.get('activeSequenceId'),
        revision=project['revision'],compositionPath=list(path),sourceTrackId=track_id,contextToken=token,
        trackId=track_view_id(path,track_id),assetId=asset_id,requestedStart=root_time,kind=lane['kind'],
        timelineStart=start,duration=end-start,audioLinked=bool(clip.get('audioLinked') and next((a.get('hasAudio') for a in project['assets'] if a['assetId']==asset_id),False)))
    return result,plan
