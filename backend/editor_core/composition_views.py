"""Vistas temporais de membros vivos; IDs/gestos nao viram outros clipes."""
from __future__ import annotations

from dataclasses import dataclass
import copy
import hashlib
import json
import math
import uuid

from .common import EditorSuiteError
from .group_composition import composition_context, sequence_source_clock, prepare_flatten_groups
from .render_graph import to_output_time, clip_output_duration, clip_chain_timing, continuity_runs, gap_before, GAP_TOLERANCE, has_free_overlap, transition_durations
from .temporal_map import ClipTimeMap, TemporalSegment, compose_segments
from .root_clock import timeline_segments,program_time,timeline_time


@dataclass(frozen=True)
class CompositionView:
    view_id: str
    member_id: str
    group_path: tuple[str, ...]
    output_start: float
    output_end: float
    member_output_start: float
    member_output_end: float
    source_start: float
    source_end: float
    frozen_contributor: bool
    held_contributor: bool = False
    sampled_source_verified: bool = False
    program_start: float = 0.0
    program_end: float = 0.0

    def member_time_at(self, output: float) -> float:
        """Borda da vista -> tempo de saida do membro, antes do mapa do pai."""
        if not self.output_start-1e-9 <= output <= self.output_end+1e-9:
            raise EditorSuiteError("COMPOSITION_VIEW_OUT_OF_RANGE", "Instante fora da vista do membro.")
        if self.frozen_contributor or self.held_contributor:
            raise EditorSuiteError("COMPOSITION_FROZEN_VIEW", "Edite os contribuintes do quadro ou a duracao da espera.")
        ratio = (output-self.output_start)/(self.output_end-self.output_start)
        return self.member_output_start+ratio*(self.member_output_end-self.member_output_start)


@dataclass(frozen=True)
class CompositionProjection:
    group_id: str
    output_start: float
    output_end: float
    views: tuple[CompositionView, ...]
    outside_member_ids: tuple[str, ...]
    program_start: float = 0.0
    program_end: float = 0.0


def _shift(segments, offset):
    return tuple(TemporalSegment(s.output_start+offset, s.output_end+offset, s.source_start, s.source_end)
                 for s in segments)


def _video_layout(context, clock):
    """Posicoes/handles das mesmas cadeias e spans usados pelo renderer."""
    prepared = prepare_flatten_groups(context)
    runs = continuity_runs([c for c in prepared.get("clips") or [] if c.get("track") == "video"])
    owners = []
    for run in runs:
        owner = copy.deepcopy(run[0])
        if len(run) > 1:
            owner.update(duration=sum(clip_output_duration(c) for c in run), speed=1, speedRamp=[], freeze=False)
        owners.append((owner, run))
    by_track = {}
    for owner, run in owners:
        by_track.setdefault(str(owner.get("trackId") or "video"), []).append((owner, run))
    layered = len(by_track) > 1
    result = {}
    for lane in by_track.values():
        segments, current = [], []
        gaps = gap_before([owner for owner, _ in lane])
        for i, entry in enumerate(lane):
            if layered and current and gaps[i] > GAP_TOLERANCE:
                segments.append(current)
                current = []
            current.append(entry)
        if current:
            segments.append(current)
        for segment in segments:
            specs = [owner for owner, _ in segment]
            free_overlap=has_free_overlap(specs)
            transitions=transition_durations(specs)
            joins, _ = clip_chain_timing(specs)
            first = float(specs[0].get("timelineStart") or 0)
            base = to_output_time(first, clock.time_map)
            for i, (owner, run) in enumerate(segment):
                start = base+(joins[i][0] if i else 0)
                natural_end = start+clip_output_duration(owner)
                end, hold_end = natural_end, natural_end
                if i+1 < len(segment) and (not free_overlap or transitions[i+1]>0):
                    boundary = base+joins[i+1][1]
                    end = min(end, boundary)
                    if joins[i+1][1] > joins[i+1][0] and boundary > natural_end:
                        hold_end = boundary
                fps = float((context.get("settings") or {}).get("fps") or 30)
                sample = max(0, math.ceil(clip_output_duration(owner)*fps-1e-9)-1)/fps
                owner_start = float(owner.get("timelineStart") or 0)
                for member in run:
                    delta = float(member.get("timelineStart") or 0)-owner_start
                    result[str(member["clipId"])] = (start+delta, end, natural_end, hold_end, sample-delta)
    return result


def _visible_segments(timing, position, layout, samples=None):
    """Recorta apenas a vista; o conteudo completo continua na composicao."""
    if layout is None:
        return timing.segments
    _, end, natural_end, hold_end, sample = layout
    result = []
    for segment in timing.segments:
        tail = min(segment.output_end, end-position)
        if tail > segment.output_start+1e-9:
            scale = (segment.source_end-segment.source_start)/(segment.output_end-segment.output_start)
            result.append(TemporalSegment(segment.output_start, tail, segment.source_start,
                segment.source_start+(tail-segment.output_start)*scale))
    if hold_end > natural_end and 0 <= sample < timing.output_duration:
        source = samples.source_at(sample) if samples is not None else timing.source_at(sample)
        result.append(TemporalSegment(natural_end-position, hold_end-position, source, source))
    return tuple(result)


def parent_program_layout(context,parent):
    clock=sequence_source_clock(context)
    layout=_video_layout(context,clock).get(str(parent['clipId']))
    if layout is not None:return layout
    start=to_output_time(float(parent.get('timelineStart') or 0),clock.time_map)
    end=start+clip_output_duration(parent)
    return start,end,end,end,0.0


def project_composition_members(project: dict, group_id: str, *, frame_samples=None) -> CompositionProjection:
    """Calcula apenas vistas/IDs; membros fora da janela continuam no projeto.

    Vistas de rampa podem compartilhar o mesmo membro. O mapa do gesto
    chega ao relogio desse membro, incluindo reverse e filhos congelados.
    """
    group = next((g for g in project.get("compositionGroups") or [] if g["groupId"] == group_id), None)
    if group is None:
        raise EditorSuiteError("COMPOSITION_NOT_FOUND", "Composicao herdada nao encontrada.")
    members = [c for c in project.get("clips") or [] if (c.get("compositionGroupIds") or [None])[-1] == group_id]
    child, parent = composition_context(group, members)
    timing = ClipTimeMap.from_clip(parent)
    root_clock=sequence_source_clock(project);layout=parent_program_layout(project,parent)
    base=layout[0]
    program_segments=_shift(_visible_segments(timing,base,layout),base)
    clock_segments=timeline_segments(root_clock.time_map,layout[3],begin=float(parent.get('timelineStart') or 0))
    root_segments=compose_segments(clock_segments,program_segments)
    views = []

    def visit(context, mapping, path):
        if len(set(path)) != len(path):
            raise EditorSuiteError("SEQUENCE_CYCLE", "Ciclo na composicao herdada.")
        definitions = {g["groupId"]: g for g in context.get("compositionGroups") or []}
        grouped = {}
        ordinary = []
        for clip in context.get("clips") or []:
            membership = clip.get("compositionGroupIds") or []
            if membership:
                gid = membership[-1]
                if gid not in definitions:
                    raise EditorSuiteError("COMPOSITION_NOT_FOUND", "Composicao herdada nao encontrada.")
                grouped.setdefault(gid, []).append(clip)
            else:
                ordinary.append(clip)
        clock = sequence_source_clock(context)
        layout = _video_layout(context, clock)
        for gid, clips in grouped.items():
            if all(c.get('_compositionSupport') for c in clips):continue
            inner_child, inner_parent = composition_context(definitions[gid], clips)
            video = layout.get(str(inner_parent["clipId"]))
            position = video[0] if video else to_output_time(float(inner_parent.get("timelineStart") or 0), clock.time_map)
            inner_map = ClipTimeMap.from_clip(inner_parent)
            visit(inner_child, compose_segments(mapping, _visible_segments(inner_map, position, video), member_start=position), (*path, gid))
        for clip in ordinary:
            if clip.get('_compositionSupport'):continue
            video = layout.get(str(clip["clipId"]))
            position = video[0] if video else to_output_time(float(clip.get("timelineStart") or 0), clock.time_map)
            member_map = ClipTimeMap.from_clip(clip)
            samples = (frame_samples or {}).get(str(clip["clipId"]))
            source_segments = compose_segments(mapping, _visible_segments(member_map, position, video, samples), member_start=position)
            for index, segment in enumerate(source_segments):
                # Localizar o segmento do pai que criou esta vista: a inversa
                # de fonte do filho nao serve quando o proprio filho e freeze.
                outer = next(s for s in mapping if s.output_start-1e-9 <= segment.output_start
                             and segment.output_end <= s.output_end+1e-9)
                scale = (outer.source_end-outer.source_start)/(outer.output_end-outer.output_start)
                a = outer.source_start+(segment.output_start-outer.output_start)*scale-position
                b = outer.source_start+(segment.output_end-outer.output_start)*scale-position
                cid = str(clip["clipId"])
                midpoint=(segment.output_start+segment.output_end)/2
                offset=to_output_time(midpoint,root_clock.time_map)-midpoint
                view_id = uuid.uuid5(uuid.NAMESPACE_URL, f"pvs-view:{'/'.join(path)}:{cid}:{index}").hex
                views.append(CompositionView(view_id, cid, path, segment.output_start, segment.output_end,
                    a, b, segment.source_start, segment.source_end, abs(b-a) < 1e-9,
                    bool(video and min(a, b) >= video[2]-position-1e-9 and video[3] > video[2]),
                    bool(samples is not None and video and min(a, b) >= video[2]-position-1e-9 and video[3] > video[2]),
                    segment.output_start+offset,segment.output_end+offset))

    visit(child, root_segments, (group_id,))
    visible = {v.member_id for v in views}
    outside = tuple(sorted(str(c["clipId"]) for c in members if str(c["clipId"]) not in visible))
    begin=min((s.output_start for s in root_segments),default=float(parent.get('timelineStart') or 0))
    end=max((s.output_end for s in root_segments),default=begin)
    return CompositionProjection(group_id,begin,end,
                                 tuple(sorted(views, key=lambda v: (v.output_start, v.member_id))),outside,
                                 base,layout[3])


def composition_view_model(project: dict, group_id: str) -> dict:
    """Leitura QML: identidade de edicao separada da identidade de cada vista.

    Nenhum recorte ou fragmento substitui o membro persistido. O token e uma
    guarda de contexto, nao um comando nem uma autorizacao de edicao.
    """
    projection = project_composition_members(project, group_id)
    members = {str(c['clipId']): c for c in project.get('clips') or []}
    assets = {str(a['assetId']): a for a in project.get('assets') or []}

    def identity(cid):
        member = members[cid]
        asset = assets.get(str(member.get('assetId') or ''), {})
        return dict(clipId=cid, track=str(member.get('track') or ''),
                    trackId=str(member.get('trackId') or member.get('track') or ''),
                    label=str(member.get('label') or member.get('text') or asset.get('name') or cid[:6]))

    views = [dict(**identity(v.member_id), viewId=v.view_id, groupPath=list(v.group_path),
                  timelineStart=v.output_start, timelineEnd=v.output_end,
                  programStart=v.program_start,programEnd=v.program_end,
                  memberOutputStart=v.member_output_start, memberOutputEnd=v.member_output_end,
                  sourceStart=v.source_start, sourceEnd=v.source_end,
                  frozenContributor=v.frozen_contributor, heldContributor=v.held_contributor,
                  sampledSourceVerified=v.sampled_source_verified,
                  temporalInverseAvailable=not (v.frozen_contributor or v.held_contributor))
             for v in projection.views]
    outside = [identity(cid) for cid in projection.outside_member_ids]
    group = next(g for g in project.get('compositionGroups') or [] if g['groupId'] == group_id)
    model = dict(ok=True, projectId=str(project.get('projectId') or ''),
                 sequenceId=str(project.get('activeSequenceId') or ''),
                 revision=int(project.get('revision') or 0), groupId=group_id,
                 timelineStart=projection.output_start, timelineEnd=projection.output_end,
                 programStart=projection.program_start,
                 programEnd=projection.program_end,
                 views=views, outsideMembers=outside)
    context = dict(model=model, group=group, members=[members[cid] for cid in sorted(members)],
                   tracks=project.get('tracks') or [])
    model['contextToken'] = hashlib.sha256(json.dumps(context, sort_keys=True, separators=(',', ':'),
        ensure_ascii=True, allow_nan=False).encode('utf-8')).hexdigest()
    return model


def resolve_composition_view(project: dict, group_id: str, view_id: str, context_token: str):
    """Resolve novamente contra o projeto atual, sem confiar em payload QML."""
    model = composition_view_model(project, group_id)
    if not context_token or context_token != model['contextToken']:
        raise EditorSuiteError('COMPOSITION_VIEW_STALE', 'A composicao mudou. Atualize o trecho antes de continuar.')
    projection = project_composition_members(project, group_id)
    view = next((v for v in projection.views if v.view_id == view_id), None)
    if view is None:
        raise EditorSuiteError('COMPOSITION_VIEW_NOT_FOUND', 'Trecho da composicao nao encontrado.')
    return view


def composition_view_point(project: dict, group_id: str, view_id: str,
                           timeline_time: float, context_token: str) -> dict:
    """Instante visivel -> relogio do membro para futuros comandos temporais.

    Freeze/hold nao tem inversa temporal unica; nunca inventar um deslocamento.
    Esta funcao nao salva, recorta ou executa nenhum comando.
    """
    view = resolve_composition_view(project, group_id, view_id, context_token)
    view.member_time_at(timeline_time)  # Validate the chosen view and inverse.
    point=composition_member_clock_point(project,view,timeline_time)
    member_time=point['memberOutputTime']
    member = next(c for c in project.get('clips') or [] if str(c['clipId']) == view.member_id)
    if not -1e-9<=member_time<=clip_output_duration(member)+1e-9:
        raise EditorSuiteError('COMPOSITION_VIEW_OUT_OF_RANGE','O instante pertence a outro trecho da composição.')
    return dict(ok=True, clipId=view.member_id, viewId=view.view_id, groupPath=list(view.group_path),
                timelineTime=timeline_time, memberOutputTime=member_time,
                memberTimelineTime=float(member.get('timelineStart') or 0)+member_time,
                sourceTime=ClipTimeMap.from_clip(member).source_at(member_time))


def editable_composition_view(suite, project, group_id, view_id, context_token):
    """Resolve current identity and all inherited locks before an edit."""
    from .av_links import relation, _editable
    view = resolve_composition_view(project,group_id,view_id,context_token)
    for context,_child,parent in _view_contexts(project,view):
        tracks={t['trackId']:t for t in context.get('tracks') or []}
        if parent.get('locked') or tracks.get(parent.get('trackId'),{}).get('locked'):
            raise EditorSuiteError('COMPOSITION_LOCKED','A composição ou sua faixa está travada.')
    _editable(suite,project,relation(project,view.member_id))
    return view


def _view_contexts(project,view):
    """Descend through each owner's definitions, not a flat root-ID lookup."""
    context=project
    for gid in view.group_path:
        group=next((g for g in context.get('compositionGroups') or [] if g['groupId']==gid),None)
        if group is None:
            raise EditorSuiteError('COMPOSITION_NOT_FOUND','Composição herdada não encontrada.')
        members=[c for c in context.get('clips') or [] if (c.get('compositionGroupIds') or [None])[-1]==gid]
        child,parent=composition_context(group,members)
        yield context,child,parent
        context=child


def composition_display_tracks(project,tracks):
    """Root rows and owner-local rows have distinct identities and controls."""
    from .composition_tracks import iter_source_contexts,track_view_id,source_context
    result=copy.deepcopy(tracks);by_id={c['clipId']:c for t in tracks for c in t['clips']}
    effective=prepare_flatten_groups(project)['clips']
    roots=sorted(effective,key=lambda c:(float(c.get('timelineStart') or 0),int(c.get('order') or 0),c['clipId']))
    root_rank={c['clipId']:i for i,c in enumerate(roots)};stride=len(project['clips'])+1
    member_rank={c['clipId']:i for i,c in enumerate(sorted(project['clips'],key=lambda c:(float(c.get('timelineStart') or 0),int(c.get('order') or 0),c['clipId'])))}
    models={g['groupId']:composition_view_model(project,g['groupId']) for g in project.get('compositionGroups') or []}
    for lane in result:
        lane['clips']=[c for c in lane['clips'] if not c.get('compositionGroupIds')]
        for c in lane['clips']:c['displayZ']=root_rank.get(c['clipId'],0)*stride
    lanes={};source_tracks={}
    for path,names,context in iter_source_contexts(project):
        source_tracks.update({(path,c['clipId']):c.get('trackId') or c['track'] for c in context['clips']})
        try:source_context(project,path,check_parents=True);inherited_locked=False
        except EditorSuiteError:inherited_locked=True
        for track in context.get('tracks') or []:
            tid=track['trackId'];lane=copy.deepcopy(track)
            lane.update(trackId=track_view_id(path,tid),sourceTrackId=tid,compositionPath=list(path),
                compositionContextToken=models[path[0]]['contextToken'],
                name=' / '.join([*names,track.get('name') or tid]),depth=len(path),
                inheritedLocked=inherited_locked,clips=[])
            lanes[(path,tid)]=lane;result.append(lane)
    for gid,model in models.items():
        for row in model['views']:
            source=by_id.get(row['clipId']);path=tuple(row['groupPath'])
            if source is None:continue
            lane=lanes.get((path,source_tracks.get((path,source['clipId']),source['trackId'])))
            if lane is None:raise EditorSuiteError('TRACK_NOT_FOUND','A faixa interna do membro não existe.')
            clip=copy.deepcopy(source)
            clip.update(timelineStart=row['timelineStart'],timelineEnd=row['timelineEnd'],
                outputDuration=row['timelineEnd']-row['timelineStart'],
                compositionViewId=row['viewId'],compositionViewToken=model['contextToken'],compositionOwnerId=gid,
                compositionName=lane['name'],compositionPath=list(path),sourceTrackId=lane['sourceTrackId'],
                compositionInverse=row['temporalInverseAvailable'],
                locked=bool(source.get('locked') or lane.get('locked') or lane['inheritedLocked']),
                displayZ=root_rank.get('flatten_'+gid,0)*stride+member_rank[source['clipId']],trackId=lane['trackId'])
            lane['clips'].append(clip)
    for lane in result:lane['clips'].sort(key=lambda c:(c['timelineStart'],c['order'],c.get('compositionViewId','')))
    return result


def composition_member_root_time(project,view,member_output,*,timeline_hint=None):
    contexts=list(_view_contexts(project,view));child=contexts[-1][1]
    member=next(c for c in child['clips'] if c['clipId']==view.member_id)
    clock=sequence_source_clock(child);video=_video_layout(child,clock).get(view.member_id)
    position=video[0] if video else to_output_time(float(member.get('timelineStart') or 0),clock.time_map)
    point=position+member_output
    for depth in reversed(range(len(contexts))):
        owner,_child,parent=contexts[depth];mapping=ClipTimeMap.from_clip(parent)
        if mapping.freeze:raise EditorSuiteError('COMPOSITION_FROZEN_VIEW','O pai congelado não tem uma inversa temporal única.')
        position=parent_program_layout(owner,parent)[0]
        point=position+mapping.output_at(point,handles=True)
    hint=(view.output_start+view.output_end)/2 if timeline_hint is None else timeline_hint
    return timeline_time(point,sequence_source_clock(project).time_map,hint=hint)


def composition_slide_point(project,view,delta):
    """Translate the real entry boundary through all ancestor clocks."""
    if not math.isfinite(delta) or abs(delta)>86400:
        raise EditorSuiteError('INVALID_SLIDE','Informe um deslocamento válido.')
    member=next(c for c in project['clips'] if c['clipId']==view.member_id)
    point=composition_member_clock_point(project,view,view.output_start)
    expected=clip_output_duration(member) if point['reverseEdge'] else 0
    if abs(point['memberOutputTime']-expected)>1e-6:
        raise EditorSuiteError('SLIDE_NOT_VISIBLE_EDGE','Esta entrada é um recorte do pai ou fragmento de velocidade; escolha a entrada real do membro.')
    destination=composition_member_clock_point(project,view,view.output_start+delta)
    ids={c['clipId'] for c in project['clips'] if c.get('compositionGroupIds')==member.get('compositionGroupIds')}
    return dict(clip_id=view.member_id,delta=destination['memberTimelineTime']-point['memberTimelineTime'],neighbor_ids=ids)


def composition_roll_point(project,view,delta):
    """Move a visible joint on the root clock; reverse ancestors pick the previous member."""
    if not math.isfinite(delta) or abs(delta)>86400:
        raise EditorSuiteError('INVALID_ROLL','Informe um deslocamento válido.')
    member=next(c for c in project['clips'] if c['clipId']==view.member_id)
    point=composition_member_clock_point(project,view,view.output_end)
    expected=0 if point['reverseEdge'] else clip_output_duration(member)
    if abs(point['memberOutputTime']-expected)>1e-6:
        raise EditorSuiteError('ROLL_NOT_VISIBLE_JOINT','Esta borda é um recorte do pai ou uma mudança de velocidade, não o corte entre membros.')
    destination=composition_member_clock_point(project,view,view.output_end+delta)
    ids={c['clipId'] for c in project['clips'] if c.get('compositionGroupIds')==member.get('compositionGroupIds')}
    lane=lambda c:str(c.get('trackId') or c.get('track'))
    if point['reverseEdge']:
        previous=[c for c in project['clips'] if c['clipId'] in ids and c is not member and lane(c)==lane(member)
                  and abs(float(c.get('timelineStart') or 0)+clip_output_duration(c)-float(member.get('timelineStart') or 0))<.03]
        if len(previous)!=1:
            raise EditorSuiteError('ROLL_NO_NEIGHBOR','Não há um vizinho único para este corte reverso.')
        left=previous[0]['clipId']
    else:left=view.member_id
    return dict(clip_id=left,delta=destination['memberTimelineTime']-point['memberTimelineTime'],neighbor_ids=ids)


def composition_member_clock_point(project,view,timeline_time):
    """Root edge -> canonical member output, including other ramp fragments.

    Every ancestor contributes its own continuous source clock. Extrapolated
    handles use its end rates; a held parent cannot invent a unique inverse.
    """
    if not math.isfinite(timeline_time) or timeline_time<0:
        raise EditorSuiteError('COMPOSITION_VIEW_OUT_OF_RANGE','Informe um destino válido na sequência.')
    if view.held_contributor or (hasattr(view,'member_output_start') and abs(view.member_output_end-view.member_output_start)<1e-12):
        raise EditorSuiteError('COMPOSITION_FROZEN_VIEW','Ajuste o contribuinte da espera pela sua janela de fonte.')
    point=program_time(timeline_time,sequence_source_clock(project).time_map,view);reverse=False;context=None
    for owner,child,parent in _view_contexts(project,view):
        mapping=ClipTimeMap.from_clip(parent)
        if mapping.freeze:
            raise EditorSuiteError('COMPOSITION_FROZEN_VIEW','O pai congelado não tem uma inversa temporal única.')
        position=parent_program_layout(owner,parent)[0]
        point=mapping.source_at(point-position,handles=True)
        reverse=reverse != mapping.reverse
        context=child
    member=next(c for c in context.get('clips') or [] if str(c['clipId'])==view.member_id)
    clock=sequence_source_clock(context);video=_video_layout(context,clock).get(view.member_id)
    position=video[0] if video else to_output_time(float(member.get('timelineStart') or 0),clock.time_map)
    canonical=next(c for c in project['clips'] if str(c['clipId'])==view.member_id)
    local=point-position
    return dict(memberOutputTime=local,memberTimelineTime=float(canonical.get('timelineStart') or 0)+local,
                reverseEdge=reverse)
