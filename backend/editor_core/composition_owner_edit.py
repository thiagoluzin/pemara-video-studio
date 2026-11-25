"""Atomic whole-owner edits; descriptors and all hidden members travel together."""
import copy
import math
import uuid

from .common import EditorSuiteError, _now_iso
from .av_links import relation, validate_project, tail_relation
from .group_composition import composition_context, set_composition_placement, prepare_flatten_groups
from .timeline import MAX_CLIPS, _recusa_travado


def _members(project,group_id):
    group=next((g for g in project.get('compositionGroups') or [] if g['groupId']==group_id),None)
    if group is None:raise EditorSuiteError('COMPOSITION_NOT_FOUND','Composição não encontrada.',404)
    members=[c for c in project['clips'] if (c.get('compositionGroupIds') or [None])[-1]==group_id]
    if members and all(c.get('_compositionSupport') for c in members):
        raise EditorSuiteError('COMPOSITION_SUPPORT_READONLY','O contexto capturado não é um alvo editável.')
    ids={c['clipId'] for c in members}
    if any(any(c['clipId'] not in ids for c in relation(project,m['clipId'])) for m in members):
        raise EditorSuiteError('COMPOSITION_AV_CROSSING','Desvincule o par A/V que cruza o limite da composição.')
    composition_context(group,members)
    return group,members


def capture_owner(project,group_id):
    from .composition_owner_scope import OwnerScope
    scope=OwnerScope(project,group_id)
    group,members=_members(scope.project,scope.group_id)
    return copy.deepcopy(dict(version=1,projectId=project['projectId'],owner=group,members=members,sourcePath=scope.path))


def _parent_track(suite,project,group,members):
    prepared=prepare_flatten_groups({**project,'clips':members,'compositionGroups':[group]})
    parent=next(c for c in prepared['clips'] if c['clipId']=='flatten_'+group['groupId'])
    normalized=suite._normalize_clip(prepared,{},existing=parent)
    return str(normalized.get('trackId') or normalized['track'])


def delete_owner(suite,project_id,group_id,revision):
    with suite.lock:
        project=suite._load_project(project_id);suite._check_revision(project,revision)
        from .composition_owner_scope import OwnerScope
        scope=OwnerScope(project,group_id,check_parents=True);project=scope.project;group_id=scope.group_id
        group,members=_members(project,group_id)
        _recusa_travado(group['parent'])
        def descendants(owner):
            for child in (owner.get('sequence') or {}).get('compositionGroups') or []:
                _recusa_travado(child.get('parent') or {})
                tracks={t['trackId']:t for t in (owner.get('sequence') or {}).get('tracks') or []}
                if tracks.get((child.get('parent') or {}).get('trackId'),{}).get('locked'):
                    raise EditorSuiteError('TRACK_LOCKED','A faixa interna da composição está travada.')
                descendants(child)
        descendants(group)
        for member in members:_recusa_travado(member)
        suite._edit_track_ids(project,{_parent_track(suite,project,group,members)},False)
        suite._edit_member_tracks(project,members)
        ids={c['clipId'] for c in members}
        project['clips']=[c for c in project['clips'] if c['clipId'] not in ids]
        project['compositionGroups']=[g for g in project['compositionGroups'] if g['groupId']!=group_id]
        return suite._decorate_project(suite._save_project(scope.commit()))


def temporal_owner(suite,project_id,group_id,mode,value,edge,revision,*,ripple=False):
    from .common import ClipEdgeTrim
    from .render_graph import clip_output_duration, MIN_CLIP_SECONDS
    from .video_sampling import ensure_sampling_window
    if mode not in ('extend','rate_stretch','hold_duration') or not math.isfinite(value) or abs(value)>86400:
        raise EditorSuiteError('INVALID_TIME','Informe uma operação e um tempo válido.')
    if ripple and mode=='extend':
        from .common import ClipRippleTrim
        from .composition_ripple import run_operation
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            result,changed=run_operation(suite,project,'owner-trim',group_id,
                ClipRippleTrim(expectedRevision=revision,edge=edge,atSeconds=value,useSyncLock=True))
            return suite._decorate_project(suite._save_project(result) if changed else project)
    with suite.lock:
        project=suite._load_project(project_id);suite._check_revision(project,revision)
        from .composition_owner_scope import OwnerScope
        scope=OwnerScope(project,group_id,check_parents=True);project=scope.project;group_id=scope.group_id
        group,members=_members(project,group_id)
        _recusa_travado(group['parent'])
        for member in members:_recusa_travado(member)
        suite._edit_track_ids(project,{_parent_track(suite,project,group,members)},False)
        suite._edit_member_tracks(project,members)
        prepared=prepare_flatten_groups(project);pid='flatten_'+group_id
        parent=next(c for c in prepared['clips'] if c['clipId']==pid)
        old_start=float(parent.get('timelineStart') or 0);duration=clip_output_duration(parent)
        if mode in ('rate_stretch','hold_duration'):
            if value<=0:raise EditorSuiteError('INVALID_DURATION','Informe uma duração positiva.')
            if abs(value-duration)<=1e-12:return suite._decorate_project(scope.root)
        if mode=='hold_duration' and not parent.get('freeze'):
            raise EditorSuiteError('INVALID_HOLD','Esta composição não está congelada.')
        if mode=='hold_duration' and value<MIN_CLIP_SECONDS:
            raise EditorSuiteError('INVALID_DURATION','A espera ficaria curta demais.')
        ensure_sampling_window(parent)
        if mode=='rate_stretch':suite._rate_stretch_in_project(prepared,pid,value)
        else:
            if mode=='hold_duration':edge='end';value=old_start+value
            if edge not in ('start','end') or value<0:raise EditorSuiteError('INVALID_TRIM','Informe uma borda e um destino válido.')
            if not suite._trim_clip_edge_in_project(prepared,pid,ClipEdgeTrim(expectedRevision=revision,edge=edge,atSeconds=value)):
                return suite._decorate_project(scope.root)
        parent=next(c for c in prepared['clips'] if c['clipId']==pid)
        start=float(parent.get('timelineStart') or 0)
        set_composition_placement(group,members,start)
        for key in ('sourceStart','sourceEnd','duration','speed','speedRamp','keyframes','frameSamplingWindow','retimeAudioMuted'):
            if key in parent:group['parent'][key]=copy.deepcopy(parent[key])
            else:group['parent'].pop(key,None)
        group['parent']['timelineStart']=start
        return suite._decorate_project(suite._save_project(scope.commit()))


def paste_owner(suite,project_id,snapshot,at,revision):
    with suite.lock:
        project=suite._load_project(project_id);suite._check_revision(project,revision)
        from .composition_owner_scope import OwnerScope,owner_ref
        destination=snapshot.get('destinationPath') or []
        scope=OwnerScope(project,owner_ref([*destination,snapshot['owner']['groupId']]),check_parents=True)
        project=scope.project
        if snapshot.get('version')!=1 or snapshot.get('projectId')!=project_id:
            raise EditorSuiteError('COMPOSITION_COPY_CONTEXT','A composição copiada pertence a outro projeto.')
        if not math.isfinite(at) or not 0<=at<=86400:
            raise EditorSuiteError('INVALID_TIME','Escolha um destino válido na sequência.')
        snapshot=copy.deepcopy(snapshot);group=snapshot['owner'];members=snapshot['members']
        if any((c.get('compositionGroupIds') or [None])[-1]!=group['groupId'] for c in members):
            raise EditorSuiteError('INVALID_CLIP_COPY','A cópia contém membros de outra composição.')
        _members({**project,'compositionGroups':[group],'clips':members},group['groupId'])
        if len(scope.root['clips'])+len(members)>MAX_CLIPS:
            raise EditorSuiteError('TOO_MANY_CLIPS','Limite de clipes atingido.')
        target=_parent_track(suite,project,group,members)
        suite._edit_track_ids(project,{target},False);group['parent']['trackId']=target
        set_composition_placement(group,members,at);gid=uuid.uuid4().hex
        links,groups,copies={},{},[]
        for original in members:
            clip=copy.deepcopy(original)
            clip.update(clipId=uuid.uuid4().hex,createdAt=_now_iso())
            tail_relation(clip,original,links)
            if clip.get('groupId'):clip['groupId']=groups.setdefault(clip['groupId'],uuid.uuid4().hex)
            clip['compositionGroupIds'][-1]=gid
            copies.append(suite._normalize_clip(project,clip))
        group.update(groupId=gid,timelineOrigin=at);group['parent']['timelineStart']=at
        orders=[int(c.get('order') or 0) for c in project['clips'] if not c.get('compositionGroupIds')]
        orders.extend(int(g.get('parent',{}).get('order') or 0) for g in project.get('compositionGroups') or [])
        group['parent']['order']=max(orders,default=-1)+1
        project.setdefault('compositionGroups',[]).append(group);project['clips'].extend(copies)
        validate_project(project)
        return dict(project=suite._decorate_project(suite._save_project(scope.commit())),groupId=owner_ref([*destination,gid]))
