"""One source-domain ripple transaction; owners are whole effective clips."""
import copy
import uuid
from .common import EditorSuiteError,_safe_id
from .composition_owner_scope import OwnerScope,owner_ref,owner_path
from .group_composition import prepare_flatten_groups,composition_context,composition_member_origin,set_composition_placement,sequence_source_clock
from .composition_support import FIELD,support_records
from .av_links import expand_ids,tail_relation


class Workspace:
    def __init__(self,suite,root,path):
        self.suite=suite;self.path=path
        self.scope=OwnerScope(root,owner_ref([*path,'__ripple_source__']),check_parents=True)
        self.original=copy.deepcopy(self.scope.project)
        self.project=copy.deepcopy(prepare_flatten_groups(self.original))
        self.parents={c['clipId']:copy.deepcopy(c) for c in self.project['clips'] if c['clipId'].startswith('flatten_')}

    def merge(self,*,metadata=()):
        from .timeline import _recusa_travado,MAX_CLIPS
        original=self.original;groups=[];clips=[c for c in self.project['clips'] if c.get('sequenceId') not in self.parents]
        for old in original.get('compositionGroups') or []:
            gid=old['groupId'];sid='flatten_'+gid
            members=[c for c in original['clips'] if (c.get('compositionGroupIds') or [None])[-1]==gid]
            fragments=[c for c in self.project['clips'] if c.get('sequenceId')==sid]
            if len(fragments)==1 and fragments[0]==self.parents.get(sid):
                groups.append(copy.deepcopy(old));clips.extend(copy.deepcopy(members));continue
            _recusa_travado(old.get('parent') or {})
            self.suite._edit_member_tracks(original,members)
            for member in members:_recusa_travado(member)
            child,_=composition_context(old,members)
            for c in fragments:
                g=copy.deepcopy(old);live=copy.deepcopy(members)
                timing_keys=('sourceStart','sourceEnd','duration','speed','speedRamp','reverse','freeze','keyframes','frameSamplingWindow','retimeAudioMuted')
                timing_changed=c['clipId']!=sid or any(c.get(k)!=self.parents[sid].get(k) for k in timing_keys)
                if timing_changed:
                    # Only an explicit crop/fragment freezes a legacy window;
                    # translating the owner must retain its dynamic duration.
                    g['memberOrigin']=composition_member_origin(old,members)-float(old.get('sourceOffset') or 0)
                    g['sourceOffset']=0;g['windowMode']='mapped';g['sourceCanvasDuration']=sequence_source_clock(child).duration
                if c['clipId']!=sid:
                    new_gid=uuid.uuid4().hex;links={};plain_groups={}
                    for member in live:
                        before=copy.deepcopy(member);member['clipId']=uuid.uuid4().hex
                        member['compositionGroupIds'][-1]=new_gid;tail_relation(member,before,links)
                        if member.get('groupId'):member['groupId']=plain_groups.setdefault(member['groupId'],uuid.uuid4().hex)
                    g['groupId']=new_gid
                set_composition_placement(g,live,float(c.get('timelineStart') or 0))
                g['parent'].update({k:copy.deepcopy(v) for k,v in c.items() if k not in ('clipId','sequenceId','assetId','sequenceSourceClock')})
                groups.append(g);clips.extend(live)
        local=self.scope.project
        local['clips']=clips
        if 'compositionGroups' in original or groups:local['compositionGroups']=groups
        # Captured render dependencies stay in their metadata namespace.
        support=[{k:copy.deepcopy(v) for k,v in c.items() if k!='_compositionSupport'} for c in clips if c.get('_compositionSupport')]
        if self.path:
            from .composition_tracks import owner_descriptor
            descriptor=owner_descriptor(self.scope.root,self.path)
            if FIELD in descriptor or support:descriptor[FIELD]=support
            for key in metadata:
                if key in original or self.project.get(key):descriptor['sequence'][key]=copy.deepcopy(self.project.get(key))
        else:
            for key in metadata:local[key]=copy.deepcopy(self.project.get(key))
        result=self.scope.commit()
        if len(result['clips'])+sum(1 for _ in support_records(result))>MAX_CLIPS:
            raise EditorSuiteError('TOO_MANY_CLIPS','Limite de clipes e contexto atingido.')
        return result


def run_operation(suite,root,mode,clip_id,spec):
    changed=False
    if mode=='gap':parts=[(tuple(spec.compositionPath or []),None)]
    elif mode in ('owner','owner-trim'):
        path=owner_path(clip_id);parts=[(tuple(path[:-1]),['flatten_'+path[-1]])]
    else:
        ids=expand_ids(root,[_safe_id(cid,'Clipe') for cid in ((spec.clipIds or [clip_id]) if mode=='delete' else [clip_id])]);partition={}
        for cid in ids:
            c=suite._require_clip(root,cid)[1];path=tuple(reversed(c.get('compositionGroupIds') or []))
            partition.setdefault(path,[]).append(cid)
        parts=sorted(partition.items(),key=lambda item:(-len(item[0]),item[0]))
    for path,ids in parts:
        workspace=Workspace(suite,root,list(path));project=workspace.project;before=copy.deepcopy(project)
        if mode in ('delete','owner'):
            local_spec=spec.model_copy(update={'clipIds':ids})
            suite._ripple_delete_in_project(project,ids[0],local_spec)
        elif mode in ('trim','owner-trim'):
            local_spec=spec.model_copy(update={'atSeconds':float(spec.atSeconds)-(workspace.scope.lift if mode=='trim' else 0)})
            if local_spec.atSeconds<0:raise EditorSuiteError('INVALID_TRIM','A borda está fora da fonte.')
            suite._ripple_trim_in_project(project,ids[0] if mode=='owner-trim' else clip_id,local_spec)
        else:suite._ripple_delete_gap_in_project(project,spec)
        if project!=before:
            root=workspace.merge();changed=True
    return root,changed
