"""Source-clock poses and lossless translations of authored spatial curves."""
import copy
import math
from types import SimpleNamespace
from fractions import Fraction
from .common import EditorSuiteError
from .group_composition import sequence_source_clock
from .composition_views import _view_contexts,_video_layout
from .root_clock import program_time
from .render_graph import clip_output_duration,to_output_time,fmt
from .keyframes import normalize_keyframes,value_at,KEYFRAME_RANGES,_control_points,_CURVED_TYPES
from .visual_transform import normalize_transform
from .overlay_graph import OVERLAY_DEFAULTS


class _CfrIndex:
    def __init__(self,fps,duration):
        self.time_base=Fraction(1,1)/fps
        self.count=max(1,math.ceil(Fraction(str(duration))*fps))
    def pts_at(self,ordinal):
        if not 0<=ordinal<self.count:raise ValueError('Quadro fora da composição.')
        return ordinal*self.time_base
    def lower_bound(self,point):return max(0,min(self.count,math.ceil(point/self.time_base)))


def _parent_frame_time(parent,child,owner,local):
    from .frame_sampling import IndexedFrameSampleMap
    fps=Fraction(fmt(float((child.get('settings') or {}).get('fps') or 30)))
    output_fps=Fraction(fmt(float((owner.get('settings') or {}).get('fps') or 30)))
    duration=sequence_source_clock(child).duration
    index=_CfrIndex(fps,duration)
    mapping=IndexedFrameSampleMap.from_clip(parent,index,output_fps=output_fps,source_duration=duration)
    local=max(0,min(math.nextafter(mapping.output_duration,0),local))
    tick=float(local*output_fps)
    if abs(tick-round(tick))<=8*math.ulp(tick):local=Fraction(round(tick),1)/output_fps
    return mapping.source_at(local)


def clip_pose(project,clip,root_time,*,sampled=True):
    point=program_time(float(root_time),sequence_source_clock(project).time_map)
    path=list(reversed(clip.get('compositionGroupIds') or []));context=project
    for owner,child,parent in _view_contexts(project,SimpleNamespace(group_path=path)):
        from .temporal_map import ClipTimeMap
        clock=sequence_source_clock(owner);layout=_video_layout(owner,clock).get(parent['clipId'])
        start=layout[0] if layout else to_output_time(float(parent.get('timelineStart') or 0),clock.time_map)
        local=max(0,min(Fraction(str(clip_output_duration(parent))),Fraction(str(point))-Fraction(str(start))))
        if layout and layout[3]>layout[2] and point>=layout[2]:local=layout[4]
        if sampled and parent.get('timeInterpolation','sampling')=='sampling':
            try:point=_parent_frame_time(parent,child,owner,local)
            except ValueError:point=ClipTimeMap.from_clip(parent).source_at(local)
        else:point=ClipTimeMap.from_clip(parent).source_at(local)
        context=child
    member=next(c for c in context['clips'] if c['clipId']==clip['clipId'])
    clock=sequence_source_clock(context);layout=_video_layout(context,clock).get(member['clipId'])
    start=layout[0] if layout else to_output_time(float(member.get('timelineStart') or 0),clock.time_map)
    local=max(0,min(Fraction(str(clip_output_duration(member))),Fraction(str(point))-Fraction(str(start))))
    if layout and layout[3]>layout[2] and point>=layout[2]:local=layout[4]
    return float(local),context


def geometry(project,clip,root_time):
    t,context=clip_pose(project,clip,root_time);curves=normalize_keyframes(clip.get('keyframes'))
    video=clip['track']=='video'
    if video:cfg=normalize_transform(clip.get('visualTransform'))
    else:cfg={key:float(clip.get('overlay'+key.title(),OVERLAY_DEFAULTS['overlay'+key.title()])) for key in KEYFRAME_RANGES}
    values=dict(cfg)
    for prop,points in curves.items():
        if prop in KEYFRAME_RANGES:
            lo,hi=KEYFRAME_RANGES[prop];values[prop]=max(lo,min(hi,value_at(points,t)))
    settings=context.get('settings') or project['settings'];w=float(settings.get('width') or 1920);h=float(settings.get('height') or 1080)
    angle=values['rotation']*math.pi/180;cs,sn=math.cos(angle),math.sin(angle);scale=values['scale']
    if video:
        width=(1-cfg['left']-cfg['right'])*w*scale;height=(1-cfg['top']-cfg['bottom'])*h*scale
        dx=(cfg['left']-cfg['right'])*w*scale/2;dy=(cfg['top']-cfg['bottom'])*h*scale/2
        shift=((dx*cs-dy*sn)/w,(dx*sn+dy*cs)/h)
    else:
        asset=next((a for a in project.get('assets') or [] if a.get('assetId')==clip.get('assetId')), {})
        sw=float(asset.get('width') or w);sh=float(asset.get('height') or h)
        width=w*scale;height=w*sh/sw*scale;shift=(0.,0.)
    box=((abs(cs)*width+abs(sn)*height)/w,(abs(sn)*width+abs(cs)*height)/h)
    center=tuple(.5+values[prop]+shift[i] if video else box[i]/2+(1-box[i])*values[prop] for i,prop in enumerate(('x','y')))
    return dict(time=t,curves=curves,cfg=cfg,values=values,video=video,box=box,shift=shift,center=center)


def _extrema(points):
    values=[p['v'] for p in points]
    for i,(a,b) in enumerate(zip(points,points[1:],strict=False)):
        kind=a.get('type','linear')
        if kind not in _CURVED_TYPES:continue
        p1,p2=_control_points(points,i,a,b,kind)
        c1=3*(p1-a['v']);c2=3*(a['v']-2*p1+p2);c3=-a['v']+3*p1-3*p2+b['v']
        roots=[]
        if abs(c3)<1e-14:
            if abs(c2)>1e-14:roots=[-c1/(2*c2)]
        else:
            disc=4*c2*c2-12*c3*c1
            if disc>=0:roots=[(-2*c2+s*math.sqrt(disc))/(6*c3) for s in (-1,1)]
        values.extend(a['v']+u*(c1+u*(c2+u*c3)) for u in roots if 0<u<1)
    return min(values),max(values)


def alignment_patch(clip,pose,axis,center):
    i=0 if axis=='horizontal' else 1;prop=('x','y')[i];field=('overlayX','overlayY')[i]
    if pose['video']:target=center-.5-pose['shift'][i]
    else:
        free=1-pose['box'][i]
        if abs(free)<1e-10:
            if abs(center-.5)>1e-8:raise EditorSuiteError('ALIGNMENT_GEOMETRY_LIMIT','Esta camada ocupa todo o eixo e não pode ser distribuída nesse ponto.')
            target=.5
        else:target=(center-pose['box'][i]/2)/free
    low,high=KEYFRAME_RANGES[prop]
    if not low-1e-10<=target<=high+1e-10:raise EditorSuiteError('ALIGNMENT_GEOMETRY_LIMIT','A posição excede o limite desta transformação.')
    target=max(low,min(high,target));curves=copy.deepcopy(pose['curves']);points=curves.get(prop)
    if points:
        delta=target-pose['values'][prop];a,b=_extrema(points)
        if abs(delta)>1e-12 and (a<low-1e-10 or b>high+1e-10 or a+delta<low-1e-10 or b+delta>high+1e-10):
            raise EditorSuiteError('ALIGNMENT_CURVE_LIMIT','A animação não cabe no limite de posição sem distorção. Reduza seu deslocamento antes de alinhar.')
        for point in points:point['v']+=delta
    patch={}
    if pose['video']:
        cfg=copy.deepcopy(pose['cfg']);cfg['enabled']=True;cfg[prop]=max(-1.,min(1.,target));patch['visualTransform']=cfg
        if not points and not -1<=target<=1:curves[prop]=[dict(t=0.,v=target,type='linear')]
    else:patch[field]=target
    if curves and (points or curves!=pose['curves']):patch['keyframes']=curves
    return patch
