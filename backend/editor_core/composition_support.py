"""Captured transition dependencies are local render nodes, never edit targets."""
import copy
import math
import uuid
from .common import EditorSuiteError
from .render_graph import transition_durations,clip_output_duration

FIELD='renderSupportClips'


def dependency_ids(context,selected):
    from .group_composition import prepare_flatten_groups,composition_context
    clips=context.get('clips') or [];by_group={}
    for c in clips:
        if c.get('compositionGroupIds'):by_group.setdefault(c['compositionGroupIds'][-1],[]).append(c)
    needed=set();targets=set(selected)
    for g in context.get('compositionGroups') or []:
        members=by_group.get(g['groupId'],[])
        if any(c['clipId'] in selected for c in members):
            targets.add('flatten_'+g['groupId'])
            child,_=composition_context(g,members);needed.update(dependency_ids(child,selected))
    prepared=prepare_flatten_groups(context);lanes={}
    for c in prepared['clips']:
        if c['track']=='video':lanes.setdefault(c.get('trackId') or 'video',[]).append(c)
    for lane in lanes.values():
        lane.sort(key=lambda c:(float(c.get('timelineStart') or 0),int(c.get('order') or 0),c['clipId']))
        selected_indices=[i for i,c in enumerate(lane) if c['clipId'] in targets]
        if not selected_indices:continue
        transitions=transition_durations(lane);end=max(selected_indices)+1
        def span(c):
            start=float(c.get('timelineStart') or 0)
            return start,start+clip_output_duration(c)
        selected_spans=[span(lane[i]) for i in selected_indices]
        def overlaps(c,selected_spans=selected_spans):
            start,stop=span(c)
            return any(start<b-1e-9 and stop>a+1e-9 for a,b in selected_spans)
        while end<len(lane) and (transitions[end]>0 or overlaps(lane[end])):end+=1
        if not any(transitions[:end]) and not any(c['clipId'] not in targets and overlaps(c) for c in lane[:end]):continue
        # Preserve prefix ordering even when the selected fade is inactive:
        # removing its short predecessor could activate a different fade.
        # Free overlaps also contribute audio without any active dissolve.
        for c in lane[:end]:
            if c['clipId'].startswith('flatten_'):
                gid=c['clipId'][len('flatten_'):]
                if c['clipId'] not in targets:needed.update(x['clipId'] for x in by_group.get(gid,[]))
            elif c['clipId'] not in selected:needed.add(c['clipId'])
    links={c.get('avLinkId') for c in clips if c['clipId'] in needed and c.get('avLinkId')}
    needed.update(c['clipId'] for c in clips if c.get('avLinkId') in links)
    return needed-set(selected)


def capture_support(context,selected):
    ids=dependency_ids(context,selected)
    return [copy.deepcopy(c) for c in context['clips'] if c['clipId'] in ids]


def clone_support(clips):
    from .av_links import tail_relation
    links,groups={},{};result=[]
    for original in clips:
        c=copy.deepcopy(original);c['clipId']=uuid.uuid4().hex
        c.pop('_compositionSupport',None);tail_relation(c,original,links)
        if c.get('groupId'):c['groupId']=groups.setdefault(c['groupId'],uuid.uuid4().hex)
        result.append(c)
    return result


def local_support(group,members):
    raw=group.get(FIELD,[])
    if not isinstance(raw,list) or len(raw)>2000:
        raise EditorSuiteError('COMPOSITION_SUPPORT_INVALID','O contexto da transição é inválido.')
    result=copy.deepcopy(raw);ids={c['clipId'] for c in members}
    for c in result:
        if (not isinstance(c,dict) or not isinstance(c.get('clipId'),str) or c['clipId'] in ids
                or type(c.get('timelineStart')) not in (int,float) or not math.isfinite(c['timelineStart'])):
            raise EditorSuiteError('COMPOSITION_SUPPORT_INVALID','O contexto da transição é inválido.')
        ids.add(c['clipId']);c['_compositionSupport']=True
    return result if members else []


def support_records(context):
    for group in context.get('compositionGroups') or []:
        for clip in group.get(FIELD) or []:yield group['groupId'],clip
        yield from support_records(group.get('sequence') or {})
