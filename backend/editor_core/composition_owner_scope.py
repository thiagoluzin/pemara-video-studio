"""Owner paths address one source namespace without persisting detached projects."""
import copy
from .common import EditorSuiteError
from .composition_tracks import source_context,owner_descriptor
from .group_composition import composition_context,composition_member_origin


def owner_ref(path):
    return path[0] if len(path)==1 else '@owner:'+'/'.join(path)


def owner_path(ref):
    path=ref[len('@owner:'):].split('/') if ref.startswith('@owner:') else [ref]
    if not path or any(not x or '/' in x for x in path):
        raise EditorSuiteError('COMPOSITION_NOT_FOUND','O caminho da composição é inválido.')
    return path


class OwnerScope:
    def __init__(self,root,ref,*,check_parents=False):
        self.root=root;self.path=owner_path(ref);self.group_id=self.path[-1];self.lift=0.0
        self.project=root
        if len(self.path)==1:return
        context=root
        for gid in self.path[:-1]:
            group=next((g for g in context.get('compositionGroups') or [] if g['groupId']==gid),None)
            if group is None:raise EditorSuiteError('COMPOSITION_NOT_FOUND','O contexto da composição mudou.')
            members=[c for c in context['clips'] if (c.get('compositionGroupIds') or [None])[-1]==gid]
            if members and all(c.get('_compositionSupport') for c in members):
                raise EditorSuiteError('COMPOSITION_SUPPORT_READONLY','O contexto capturado não é um alvo editável.')
            self.lift+=composition_member_origin(group,members)-float(group.get('sourceOffset') or 0)
            context=composition_context(group,members)[0]
        self.project=source_context(root,self.path[:-1],check_parents=check_parents)
        target_members=[c for c in self.project['clips'] if (c.get('compositionGroupIds') or [None])[-1]==self.group_id]
        if target_members and all(c.get('_compositionSupport') for c in target_members):
            raise EditorSuiteError('COMPOSITION_SUPPORT_READONLY','O contexto capturado não é um alvo editável.')
        for key in ('projectId','revision','activeSequenceId','assets','retiredAssets'):
            self.project[key]=copy.deepcopy(root.get(key))
        self.project.setdefault('sequences',copy.deepcopy(root.get('sequences') or []))
        self.project.setdefault('settings',copy.deepcopy(root.get('settings') or {}))
        self.before_clips={c['clipId']:copy.deepcopy(c) for c in self.project['clips'] if not c.get('_compositionSupport')}

    def commit(self):
        if len(self.path)==1:return self.root
        # Only definitions and live clips in this ancestor namespace change.
        ancestor=owner_descriptor(self.root,self.path[:-1])
        if 'compositionGroups' in ancestor['sequence'] or self.project.get('compositionGroups'):
            ancestor['sequence']['compositionGroups']=copy.deepcopy(self.project.get('compositionGroups') or [])
        suffix=list(reversed(self.path[:-1]));n=len(suffix)
        owned={c['clipId'] for c in self.root['clips'] if (c.get('compositionGroupIds') or [])[-n:]==suffix}
        converted={}
        originals={c['clipId']:c for c in self.root['clips'] if c['clipId'] in owned}
        for value in self.project['clips']:
            if value.get('_compositionSupport'):continue
            prior=self.before_clips.get(value['clipId']);original=originals.get(value['clipId'])
            if prior==value and original is not None:
                converted[value['clipId']]=original;continue
            c=copy.deepcopy(value)
            if prior is not None and original is not None:
                delta=float(c.get('timelineStart') or 0)-float(prior.get('timelineStart') or 0)
                c['timelineStart']=original['timelineStart'] if delta==0 else float(original['timelineStart'])+delta
            else:c['timelineStart']=float(c.get('timelineStart') or 0)+self.lift
            c['compositionGroupIds']=[*(c.get('compositionGroupIds') or []),*suffix]
            converted[c['clipId']]=c
        result=[]
        for c in self.root['clips']:
            if c['clipId'] not in owned:result.append(c)
            elif c['clipId'] in converted:result.append(converted.pop(c['clipId']))
        result.extend(converted.values());self.root['clips']=result
        return self.root


def scoped_views(project,ref):
    from .composition_views import composition_view_model
    path=owner_path(ref);model=composition_view_model(project,path[0])
    if len(path)==1:return model
    scope=OwnerScope(project,ref);group=next(g for g in scope.project['compositionGroups'] if g['groupId']==path[-1])
    model['views']=[v for v in model['views'] if v['groupPath'][:len(path)]==path]
    ids={c['clipId'] for c in scope.project['clips'] if (c.get('compositionGroupIds') or [None])[-1]==group['groupId']}
    model['outsideMembers']=[v for v in model['outsideMembers'] if v['clipId'] in ids]
    return model
