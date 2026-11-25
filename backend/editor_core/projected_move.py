"""One root-clock translation for selected members in independent source clocks."""
from __future__ import annotations
import copy
import math
from .common import EditorSuiteError
from .av_links import relation,_editable
from .selection_edit import expand_selection
from .group_composition import ensure_member_storage
from .composition_views import (
    composition_view_model,editable_composition_view,
    composition_member_clock_point,composition_member_root_time,
)


def prepare_projected_move(suite,project,ids,anchor_id,*,context=None,anchor=None):
    ids=expand_selection(project,ids)
    if anchor_id not in ids:raise EditorSuiteError('INVALID_SELECTION','O alvo não está na seleção.')
    models={};entries=[]
    for cid in suite._logical_edit_targets(project,ids):
        members=relation(project,cid);_editable(suite,project,members)
        path=members[0].get('compositionGroupIds') or []
        if any((m.get('compositionGroupIds') or [])!=path for m in members):
            raise EditorSuiteError('COMPOSITION_AV_CROSSING','O par A/V cruza a fonte da composição.')
        entry=dict(ids=[m['clipId'] for m in members],before=copy.deepcopy(members))
        if path:
            gid=path[-1]
            if gid not in models:models[gid]=composition_view_model(project,gid)
            model=models[gid];clicked=anchor_id in entry['ids'] and context is not None
            rows=[r for r in model['views'] if r['clipId']==(anchor_id if clicked else cid)]
            if not rows:raise EditorSuiteError('COMPOSITION_MOVE_HIDDEN','Um membro da seleção está fora da janela; selecione o dono para mover a composição inteira.')
            row=(next((r for r in rows if r['viewId']==context['view_id']),None) if clicked else
                 max(rows,key=lambda r:r['timelineEnd']-r['timelineStart']))
            if row is None:raise EditorSuiteError('COMPOSITION_VIEW_STALE','O trecho mudou. Atualize a seleção.')
            token=context['context_token'] if clicked else model['contextToken']
            view=editable_composition_view(suite,project,gid,row['viewId'],token)
            point=float(anchor) if clicked else (view.output_start+view.output_end)/2
            if not math.isfinite(point) or not view.output_start-1e-9<=point<=view.output_end+1e-9:
                raise EditorSuiteError('COMPOSITION_VIEW_OUT_OF_RANGE','Posicione o gesto dentro do trecho.')
            local=composition_member_clock_point(project,view,point)['memberOutputTime']
            entry.update(view=view,group_id=gid,token=token,root=point,local=local)
        entries.append(entry)
    return dict(entries=entries,revision=project['revision'],sequence=project.get('activeSequenceId'))


def apply_projected_move(suite,project,plan,delta):
    if not math.isfinite(delta) or abs(delta)>86400:
        raise EditorSuiteError('INVALID_TIME','Informe um deslocamento válido.')
    if project['revision']!=plan['revision'] or project.get('activeSequenceId')!=plan['sequence']:
        raise EditorSuiteError('COMPOSITION_VIEW_STALE','A timeline mudou. Atualize antes de mover.')
    result=copy.deepcopy(project);by_id={c['clipId']:c for c in result['clips']}
    for entry in plan['entries']:
        current=relation(project,entry['ids'][0]);_editable(suite,project,current)
        if current!=entry['before']:
            raise EditorSuiteError('COMPOSITION_VIEW_STALE','Um membro mudou durante o gesto.')
        if 'view' in entry:
            editable_composition_view(suite,project,entry['group_id'],entry['view'].view_id,entry['token'])
        else:
            for old in entry['before']:
                start=float(old['timelineStart'])+delta
                if start<-1e-9:raise EditorSuiteError('INVALID_TIME','A seleção cruzaria o início da timeline.')
                by_id[old['clipId']]['timelineStart']=max(0,start)
    # Simultaneous corrections avoid depending on selection order when members
    # share a composition layout. No intermediate model is persisted.
    for _ in range(16):
        updates={};error=0.0
        for entry in plan['entries']:
            if 'view' not in entry:continue
            target=entry['root']+delta
            if not 0<=target<=86400:raise EditorSuiteError('INVALID_TIME','A seleção cruzaria os limites da sequência.')
            current=composition_member_root_time(result,entry['view'],entry['local'],timeline_hint=target)
            error=max(error,abs(current-target))
            correction=composition_member_clock_point(result,entry['view'],target)['memberOutputTime']-entry['local']
            for cid in entry['ids']:
                start=float(by_id[cid]['timelineStart'])+correction
                updates[cid]=start
        if error<=1e-7:return result
        for cid,start in updates.items():by_id[cid]['timelineStart']=start
        ensure_member_storage(result)
    raise EditorSuiteError('COMPOSITION_MOVE_AMBIGUOUS','Não foi possível conservar as posições relativas desta seleção.')
