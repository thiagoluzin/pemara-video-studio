"""Captured visible ROOT bounds, without trimming the editable source members."""
import copy
import math
import uuid
from .common import EditorSuiteError
from .group_composition import composition_context,composition_member_origin,sequence_source_clock,prepare_flatten_groups
from .composition_views import composition_view_model,parent_program_layout
from .video_sampling import ensure_sampling_window
from .render_graph import clip_output_duration,transition_durations

FIELD='_clipboardWindow'


def capture_window(project,group,selected):
    gid=group['groupId'];ids={c['clipId'] for c in selected}
    rows=[v for v in composition_view_model(project,gid)['views'] if v['clipId'] in ids]
    if not rows:raise EditorSuiteError('COMPOSITION_COPY_HIDDEN','A seleção está fora da janela. Copie o dono para incluir a fonte oculta.')
    full=[c for c in project['clips'] if (c.get('compositionGroupIds') or [None])[-1]==gid]
    child,parent=composition_context(group,full)
    from .composition_support import capture_support
    layout=parent_program_layout(project,parent)
    lane=sorted((c for c in prepare_flatten_groups(project)['clips'] if c.get('track')=='video'
                 and (c.get('trackId') or 'video')==(parent.get('trackId') or 'video')),
                key=lambda c:(float(c.get('timelineStart') or 0),int(c.get('order') or 0),c['clipId']))
    incoming=next((d for c,d in zip(lane,transition_durations(lane),strict=True) if c['clipId']==parent['clipId']),0)
    program_start=min(v['programStart'] for v in rows)
    envelope=None
    if incoming>0 and program_start<layout[0]+incoming-1e-7:
        from .root_transition_copy import capture
        envelope=capture(project,group,full)
    group[FIELD]=dict(version=1,projectId=project.get('projectId'),start=min(v['timelineStart'] for v in rows),
        end=max(v['timelineEnd'] for v in rows),memberOrigin=composition_member_origin(group,full)-float(group.get('sourceOffset') or 0),
        canvas=sequence_source_clock(child).duration,parent=parent,views=copy.deepcopy(rows),support=capture_support(child,ids),
        programStart=program_start,programEnd=max(v['programEnd'] for v in rows),
        parentProgramStart=layout[0],clearRootTransition=True)
    if envelope is not None:group[FIELD]['rootEnvelope']=envelope


def prepare_groups(suite,project,groups,snapshots,at):
    ids={c['compositionGroupIds'][-1] for c in snapshots if c.get('compositionGroupIds')}
    if {g['groupId'] for g in groups}!=ids:
        raise EditorSuiteError('COMPOSITION_COPY_CONTEXT','Falta o contexto capturado da seleção.')
    starts=[float(c['timelineStart']) for c in snapshots if not c.get('compositionGroupIds')]
    for group in groups:
        window=group.get(FIELD)
        if not isinstance(window,dict) or window.get('version')!=1 or window.get('projectId')!=project.get('projectId'):
            raise EditorSuiteError('COMPOSITION_COPY_CONTEXT','Copie novamente a seleção neste projeto.')
        lo,hi=float(window.get('programStart',window['start'])),float(window.get('programEnd',window['end']))
        parent=window['parent'];origin=float(window.get('parentProgramStart',parent.get('timelineStart') or 0))
        if not all(math.isfinite(v) for v in (lo,hi)) or hi<=lo or lo<origin-1e-7 or hi>origin+clip_output_duration(parent)+1e-7:
            raise EditorSuiteError('COMPOSITION_COPY_CONTEXT','A janela capturada da seleção é inválida.')
        starts.append(float(window['start']))
    first=min(starts);clones=[];owners={}
    for group in groups:
        clone=copy.deepcopy(group);window=clone[FIELD];parent=copy.deepcopy(window['parent'])
        if window.get('rootEnvelope'):
            from .root_transition_copy import wrap,finish
            sequence,inner,support=wrap(clone,window)
            from .composition_support import FIELD as SUPPORT
            old=clone['groupId'];clone['groupId']=uuid.uuid4().hex
            clone['sequence']=sequence;clone[SUPPORT]=support
            clone['timelineOrigin']=at+window['start']-first
            members=[c for c in snapshots if (c.get('compositionGroupIds') or [None])[-1]==old]
            finish(clone,inner,members,window)
            owners[old]=[inner['groupId'],clone['groupId']];clones.append(clone)
            continue
        origin=float(window.get('parentProgramStart',parent.get('timelineStart') or 0))
        head=window.get('programStart',window['start'])-origin;tail=window.get('programEnd',window['end'])-origin
        if head>1e-12 or tail<clip_output_duration(parent)-1e-12:
            ensure_sampling_window(parent);suite._trim_source_window(parent,head,tail)
        if window.get('clearRootTransition'):parent['transitionIn']=None;parent.pop('transitionClock',None)
        # Physical members remain untouched. The captured parent's cropped
        # output window is placed at the requested ROOT point.
        clone['memberOrigin']=window['memberOrigin'];clone['sourceOffset']=0
        clone['windowMode']='mapped';clone['sourceCanvasDuration']=window['canvas']
        from .composition_support import FIELD as SUPPORT,clone_support
        clone[SUPPORT]=clone_support(window.get('support',[]))
        clone['timelineOrigin']=at+window['start']-first
        parent['timelineStart']=clone['timelineOrigin'];clone['parent']=parent
        old=clone['groupId'];clone['groupId']=owners[old]=uuid.uuid4().hex;clones.append(clone)
    return clones,owners,first


def _program_views(rows):
    """Merge ruler aliases only when they describe the same source function."""
    fields=('memberOutputStart','memberOutputEnd','sourceStart','sourceEnd')
    result=[]
    for row in sorted(rows,key=lambda r:(r['clipId'],r.get('programStart',r['timelineStart']))):
        r={k:row[k] for k in ('clipId','frozenContributor','heldContributor',*fields)}
        r.update(programStart=row.get('programStart',row['timelineStart']),programEnd=row.get('programEnd',row['timelineEnd']))
        if result:
            a=result[-1];da=a['programEnd']-a['programStart'];db=r['programEnd']-r['programStart']
            same=a['clipId']==r['clipId'] and all(a[k]==r[k] for k in ('frozenContributor','heldContributor'))
            if same and da>0 and db>0 and r['programStart']<=a['programEnd']+1e-7:
                for start,end in (('memberOutputStart','memberOutputEnd'),('sourceStart','sourceEnd')):
                    sa=(a[end]-a[start])/da;sb=(r[end]-r[start])/db
                    same=bool(same and abs(sa-sb)<1e-7 and abs(a[start]+sa*(r['programStart']-a['programStart'])-r[start])<1e-7)
                if same:
                    if r['programEnd']>a['programEnd']:
                        for k in ('programEnd','memberOutputEnd','sourceEnd'):a[k]=r[k]
                    continue
        result.append(r)
    return result


def validate_copies(project,groups,copies,old_ids,shift):
    """Reject lost clock/transition contributors before writing any bytes."""
    context={**project,'clips':[*project['clips'],*copies],
             'compositionGroups':[*project.get('compositionGroups',[]),*groups]}
    for group in groups:
        window=group[FIELD];model=composition_view_model(context,group['groupId'])
        expected=_program_views(window['views']);actual=_program_views(model['views'])
        fields=('programStart','programEnd','memberOutputStart','memberOutputEnd','sourceStart','sourceEnd')
        program_shift=model['programStart']-window.get('programStart',window['start'])
        def order(row):return (row['clipId'],row['programStart'],row['programEnd'])
        normalized=[]
        for row in actual:
            r=copy.deepcopy(row);r['clipId']=old_ids[r['clipId']]
            for key in ('programStart','programEnd'):r[key]-=program_shift
            normalized.append(r)
        if len(expected)!=len(normalized):
            raise EditorSuiteError('COMPOSITION_COPY_DEPENDENCY','A cópia depende de trechos fora da seleção. Inclua os vizinhos ou copie o dono.')
        for a,b in zip(sorted(expected,key=order),sorted(normalized,key=order),strict=True):
            if (a['clipId']!=b['clipId'] or any(abs(a[k]-b[k])>1e-7 for k in fields)
                    or any(a[k]!=b[k] for k in ('frozenContributor','heldContributor'))):
                raise EditorSuiteError('COMPOSITION_COPY_DEPENDENCY','A cópia mudaria o relógio da seleção. Inclua os vizinhos ou copie o dono.')
        group.pop(FIELD)
