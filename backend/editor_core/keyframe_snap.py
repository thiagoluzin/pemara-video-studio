"""Bridge ruler targets and a member's local output-time graph."""
from dataclasses import dataclass
from typing import Callable
from .alignment_pose import clip_pose
from .composition_views import project_composition_members,_video_layout
from .group_composition import sequence_source_clock
from .render_graph import clip_output_duration,to_output_time
from .root_clock import timeline_time
from .snap_engine import SnapTarget


@dataclass
class VolumeSnapSpace:
    duration: float
    fps: float
    targets: list
    root_at: Callable[[float],float|None]


def volume_snap_space(project,clip,playhead,root_targets):
    _,context=clip_pose(project,clip,playhead,sampled=False)
    member=next(c for c in context['clips'] if c['clipId']==clip['clipId'])
    duration=clip_output_duration(member)
    fps=float((context.get('settings') or {}).get('fps') or 30)
    path=clip.get('compositionGroupIds') or []
    if path:
        views=[v for v in project_composition_members(project,path[-1]).views if v.member_id==clip['clipId']]
        def root_at(local):
            candidates=[]
            for view in views:
                a,b=view.member_output_start,view.member_output_end
                if not min(a,b)-1e-12<=local<=max(a,b)+1e-12:continue
                if abs(b-a)<1e-12:
                    if abs(local-a)>1e-12:continue
                    point=min(view.output_end,max(view.output_start,playhead))
                else:point=view.output_start+(local-a)/(b-a)*(view.output_end-view.output_start)
                candidates.append(point)
            return min(candidates,key=lambda point:abs(point-playhead)) if candidates else None
    else:
        clock=sequence_source_clock(context)
        layout=_video_layout(context,clock).get(clip['clipId'])
        start=layout[0] if layout else to_output_time(float(member.get('timelineStart') or 0),clock.time_map)
        def root_at(local):return timeline_time(start+local,clock.time_map,hint=playhead)
    targets=[]
    for target in root_targets:
        local,_=clip_pose(project,clip,target.time,sampled=False)
        # clip_pose clamps outside contributors. Such a target is not a
        # visible occurrence of this local point and must not attract it.
        inverse=root_at(local)
        if inverse is not None and abs(inverse-target.time)<1e-9:
            targets.append(SnapTarget(local,target.kind,target.ref))
    return VolumeSnapSpace(duration,fps,targets,root_at)
