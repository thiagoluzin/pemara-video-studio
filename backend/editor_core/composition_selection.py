"""Resolve a root-clock cut on the untouched model before splitting any target."""
from .common import EditorSuiteError
from .composition_views import composition_view_model,composition_view_point,editable_composition_view
from .render_graph import clip_output_duration


def projected_split_plan(suite,project,clip_ids,at):
    by_id={c['clipId']:c for c in project['clips']};models={};plan=[]
    for cid in suite._logical_edit_targets(project,clip_ids):
        clip=by_id[cid];path=clip.get('compositionGroupIds') or []
        if not path:
            if float(clip['timelineStart'])+1e-6<at<float(clip['timelineStart'])+clip_output_duration(clip)-1e-6:
                plan.append((cid,at,False))
            continue
        gid=path[-1]
        if gid not in models:models[gid]=composition_view_model(project,gid)
        model=models[gid]
        rows=[v for v in model['views'] if v['clipId']==cid and v['timelineStart']-1e-6<=at<=v['timelineEnd']+1e-6]
        points=[]
        for row in rows:
            point=composition_view_point(project,gid,row['viewId'],at,model['contextToken'])
            if 1e-6<point['memberOutputTime']<clip_output_duration(clip)-1e-6:
                points.append((row,point['memberTimelineTime']))
        if not points:continue
        if max(p[1] for p in points)-min(p[1] for p in points)>1e-6:
            raise EditorSuiteError('COMPOSITION_SPLIT_AMBIGUOUS','Este instante corresponde a mais de um ponto da fonte.')
        editable_composition_view(suite,project,gid,points[0][0]['viewId'],model['contextToken'])
        plan.append((cid,points[0][1],True))
    return plan
