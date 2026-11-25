"""Transactional insert, overwrite and extraction in an explicit source clock."""

import copy

import math

import uuid

from .common import EditorSuiteError,_now_iso

from .composition_ripple import Workspace

from .composition_tracks import source_context

from .composition_drop import _destination

from .composition_views import composition_view_model

from .group_composition import sequence_source_clock

from .root_clock import timeline_time

from .source_av import _members,_insert,_overwrite,_cut_interval





def _new_members(suite,project,spec,av,point):

    if av:

        return list(_members(suite,project,spec.model_copy(update={'atSeconds':point})))

    payload=spec.model_dump(exclude_none=True,exclude={'expectedRevision','atSeconds','useSyncLock','compositionPath','entryAtEnd','rootAtSeconds'})

    payload.update(clipId=uuid.uuid4().hex,createdAt=_now_iso(),order=0,timelineStart=max(0,point))

    clip=suite._normalize_clip(project,payload);clip['timelineStart']=point

    return [clip]





def _extract(suite,project,spec):

    from .timeline import TRACKS,MIN_CLIP_SECONDS

    at=float(spec.atSeconds);end=at+float(spec.duration)

    if not math.isfinite(end) or spec.duration<MIN_CLIP_SECONDS:

        raise EditorSuiteError('INVALID_DURATION','Duração inválida.')

    tracks={t['trackId']:t for t in suite._ensure_tracks(project)}

    tids=set(spec.trackIds or [t['trackId'] for t in tracks.values() if t['kind'] in (spec.tracks or TRACKS)])

    if not tids or tids-set(tracks):raise EditorSuiteError('TRACK_NOT_FOUND','A faixa do intervalo não existe.')

    tids|={tid for tid,t in tracks.items() if spec.useSyncLock and t.get('syncLock') and not t.get('locked')}

    _cut_interval(suite,project,at,end,tids)

    moving=suite._ripple_clip_ids(project,tids,end)

    suite._edit_track_ids(project,{str(c.get('trackId') or c['track']) for c in project['clips'] if c['clipId'] in moving},False)

    suite._check_ripple_member_collisions(project,tids,moving,end,-spec.duration)

    suite._shift_track(project,'',end,-spec.duration,track_ids=tids,extra_clip_ids=moving)

    markers=[]

    for marker in project.get('markers') or []:

        moment=float(marker.get('time') or 0)

        if at+1e-6<moment<end-1e-6:continue

        if moment>=end-1e-6:marker['time']=max(0,moment-spec.duration)

        markers.append(marker)

    if 'markers' in project or markers:project['markers']=markers





def _empty_curves(project):
    # Match persisted history normalization without rounding temporal fields.
    for clip in project['clips']:
        for key in ('speedRamp','keyframes'):
            if key in clip and not clip[key]:clip.pop(key)


def edit(suite,root,mode,spec):

    path=list(spec.compositionPath or []);point=float(spec.atSeconds)

    target=getattr(spec,'rootAtSeconds',None)

    for _ in range(16):

        work=Workspace(suite,copy.deepcopy(root),path);before=copy.deepcopy(work.project)

        if mode=='extract':

            _extract(suite,work.project,spec)
            _empty_curves(work.project)

            return (work.merge(metadata=('markers',)),True) if work.project!=before else (root,False)

        members=_new_members(suite,work.project,spec,mode.startswith('av-'),point)

        duration=suite._clip_output_duration(members[0]);start=point-(duration if spec.entryAtEnd else 0)

        if start<-1e-9:raise EditorSuiteError('INVALID_INSERT_POINT','O trecho ultrapassaria o início da fonte. Escolha outra posição ou um recorte menor.')

        for member in members:member['timelineStart']=max(0,start)

        tids=suite._edit_track_ids(work.project,{str(c.get('trackId') or c['track']) for c in members},spec.useSyncLock if mode.endswith('insert') else False)

        (_insert if mode.endswith('insert') else _overwrite)(suite,work.project,members,tids)

        _empty_curves(work.project)
        result=work.merge()

        if not path or target is None:return result,True

        model=composition_view_model(result,path[0]);rows=[v for v in model['views'] if v['clipId']==members[0]['clipId']]

        if rows and abs(min(v['timelineStart'] for v in rows)-target)<=1e-7:return result,True

        value,_reverse,_lift=_destination(result,path,target)

        context=source_context(result,path);raw=timeline_time(value,sequence_source_clock(context).time_map)

        correction=raw-point

        if abs(correction)<1e-10:break

        point+=correction

    raise EditorSuiteError('COMPOSITION_INTERVAL_AMBIGUOUS','Não foi possível conservar a entrada visível. Escolha outro ponto ou ajuste o recorte.')

