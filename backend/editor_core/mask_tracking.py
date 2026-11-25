"""Source-clock mask geometry driven by measured similarity poses.

The mask is rendered independently of RGB effects, then intersects clip alpha.
It follows the same geometric/time pipeline as its image, without re-decoding.
"""
from __future__ import annotations
import copy
import math
import re
from .motion_analysis import normalize as normalize_motion
from .audio_automation import _expression


def normalize(raw):
    if not raw:return {}
    if not isinstance(raw,dict):raise ValueError('Máscara rastreada inválida.')
    data=copy.deepcopy(raw);motion=normalize_motion(data.get('trajectory'))
    if not motion:raise ValueError('Analise o movimento antes de aplicar a máscara.')
    from .motion_analysis import require_source_clock
    require_source_clock(motion)
    points=motion['points']
    # Linear pose interpolation must never pass through a singular map.
    for left,right in zip(points,points[1:],strict=False):
        a,b=float(left['a']),float(left['b']);da=float(right['a'])-a;db=float(right['b'])-b
        u=max(0.,min(1.,-(a*da+b*db)/max(1e-30,da*da+db*db)))
        if math.hypot(a+u*da,b+u*db)<.001:raise ValueError('Trajetória singular entre quadros.')
    cfg=data.get('mask')
    if not isinstance(cfg,dict):raise ValueError('Defina a geometria da máscara.')
    cfg=dict(cfg);shape=cfg.get('shape','rectangle')
    if shape not in ('rectangle','ellipse','pen','freehand'):raise ValueError('Forma rastreada inválida.')
    limits=dict(x=(-1,2),y=(-1,2),w=(.001,2),h=(.001,2),opacity=(0,1),roundness=(0,1),feather=(0,.25),expansion=(-.25,.25))
    for key,(low,high) in limits.items():
        value=float(cfg.get(key,dict(x=.1,y=.1,w=.3,h=.3,opacity=1).get(key,0)))
        if not math.isfinite(value) or not low<=value<=high:raise ValueError('Geometria da máscara fora da faixa.')
        cfg[key]=value
    cfg.update(shape=shape,invert=bool(cfg.get('invert',False)))
    if shape in ('pen','freehand'):
        pairs=cfg.get('points')
        if not isinstance(pairs,list) or not 3<=len(pairs)<=16:raise ValueError('Use de3a16 vértices para a máscara.')
        cfg['points']=[[float(v) for v in p] for p in pairs]
        if any(len(p)!=2 or not all(math.isfinite(v) and -1<=v<=2 for v in p) for p in cfg['points']):raise ValueError('Vértice de máscara inválido.')
    else:cfg['points']=[]
    fixes=data.get('corrections') or []
    if not isinstance(fixes,list) or len(fixes)>18002:raise ValueError('Correções de máscara inválidas.')
    previous=-1.;clean=[]
    for fix in fixes:
        t,dx,dy=(float(fix[k]) for k in ('t','dx','dy'))
        if not all(math.isfinite(v) for v in (t,dx,dy)) or not points[0]['t']<=t<=points[-1]['t'] or t<=previous or max(abs(dx),abs(dy))>2:
            raise ValueError('Tempo/deslocamento de correção inválido.')
        previous=t;clean.append(dict(t=t,dx=dx,dy=dy))
    return dict(enabled=bool(data.get('enabled',True)),trajectory=motion,mask=cfg,corrections=clean)


def create(trajectory):
    motion=normalize_motion(trajectory);x,y,w,h=motion['roi']
    return normalize(dict(trajectory=motion,mask=dict(x=x,y=y,w=w,h=h,shape='rectangle'),corrections=[dict(t=motion['points'][0]['t'],dx=0,dy=0),dict(t=motion['points'][-1]['t'],dx=0,dy=0)]))


def active(raw):return bool(raw and raw.get('enabled',True))


def playhead_source_time(clip,playhead):
    """Use the editing time map; backend admission picks its 30Hz sample."""
    from .temporal_map import ClipTimeMap
    mapping=ClipTimeMap.from_clip(clip);local=float(playhead)-float(clip.get('timelineStart') or 0)
    if not math.isfinite(local) or not 0<=local<mapping.output_duration:
        raise ValueError('Posicione o playhead dentro do clipe selecionado.')
    return mapping.source_at(local)


def expression(points,key):
    return re.sub(r'\bt\b','T',_expression([dict(t=p['t'],v=p[key]) for p in points])) if points else '0'


def alpha_filter(raw,*,preserve_rgb=False):
    """Analytic alpha at source PTS, optionally retaining RGB for interpolation.

    Feather is a linear signed-distance band in the analysis reference grid;
    unlike the static-mask Gaussian it follows target rotation/scale as well.
    """
    data=normalize(raw);motion=data['trajectory'];cfg=data['mask'];w,h=motion['geometry']
    a,b,x,y=(expression(motion['points'],key) for key in ('a','b','x','y'))
    dx,dy=(expression(data['corrections'],key) for key in ('dx','dy'))
    setup=f'st(2,{a});st(3,{b});st(4,X*{w}/W-({x})-({dx})*{w});st(5,Y*{h}/H-({y})-({dy})*{h});'
    setup+='st(0,(ld(2)*ld(4)+ld(3)*ld(5))/(ld(2)*ld(2)+ld(3)*ld(3)));st(1,(-ld(3)*ld(4)+ld(2)*ld(5))/(ld(2)*ld(2)+ld(3)*ld(3)));'
    xx,yy,ww,hh=cfg['x']*w,cfg['y']*h,cfg['w']*w,cfg['h']*h
    number=lambda v:format(v,'.17g')
    if cfg['shape']=='ellipse':
        # Radial signed distance is exact on ellipse axes; the soft band is
        # defined by this normalized ellipse metric, not a Gaussian blur.
        dist=f'(sqrt(pow((ld(0)-{number(xx+ww/2)})/{number(ww/2)},2)+pow((ld(1)-{number(yy+hh/2)})/{number(hh/2)},2))-1)*{number(min(ww,hh)/2)}'
    elif cfg['shape']=='rectangle':
        radius=cfg['roundness']*min(ww,hh)/2
        ax=f'(abs(ld(0)-{number(xx+ww/2)})-{number(ww/2-radius)})';ay=f'(abs(ld(1)-{number(yy+hh/2)})-{number(hh/2-radius)})'
        dist=f'sqrt(pow(max({ax},0),2)+pow(max({ay},0),2))+min(max({ax},{ay}),0)-{number(radius)}'
    else:
        from .mask_graph import _poligono_expr
        polygon=[(p[0]*w,p[1]*h) for p in cfg['points']]
        inside=_poligono_expr(polygon);inside=re.sub(r'\bX\b','ld(0)',re.sub(r'\bY\b','ld(1)',inside));terms=[]
        for start,end in zip(polygon,polygon[1:]+polygon[:1],strict=True):
            vx,vy=end[0]-start[0],end[1]-start[1];length=vx*vx+vy*vy
            u=f'clip(((ld(0)-{number(start[0])})*{number(vx)}+(ld(1)-{number(start[1])})*{number(vy)})/{number(max(length,1e-12))},0,1)'
            terms.append(f'sqrt(pow(ld(0)-({number(start[0])}+{u}*{number(vx)}),2)+pow(ld(1)-({number(start[1])}+{u}*{number(vy)}),2))')
        def minimum(values):
            if len(values)==1:return values[0]
            mid=len(values)//2;return f'min({minimum(values[:mid])},{minimum(values[mid:])})'
        dist=f'({minimum(terms)})*(1-2*({inside}))'
    dist=f'({dist})-{number(cfg["expansion"]*min(w,h))}'
    feather=cfg['feather']*min(w,h)
    coverage=f'clip(.5-({dist})/{number(2*feather)},0,1)' if feather>0 else f'lte({dist},0)'
    if cfg['invert']:coverage=f'1-({coverage})'
    rgb=":".join(f"{c}='{c}(X,Y)'" for c in ("r","g","b")) if preserve_rgb else "r=255:g=255:b=255"
    return f"format=gbrap,geq={rgb}:a='{setup}255*({coverage})*{number(cfg['opacity'])}':interpolation=bilinear,format=rgba"


def validate_admission(suite,p,c,a,path,data):
    if not data:return
    from .auto_reframe import identity
    quick=identity(path);motion=data['trajectory'];saved=motion['source']
    if a['assetId']!=motion['assetId'] or any(quick[k]!=saved[v] for k,v in [('bytes','bytes'),('mtimeNs','mtimeNs'),('signature','sample')]):raise ValueError('A mídia da máscara mudou; analise novamente.')
    if float(c['sourceStart'])<motion['interval'][0]-1e-6 or float(c['sourceEnd'])>motion['interval'][1]+1e-6:raise ValueError('O recorte ultrapassa o intervalo rastreado.')


def apply(suite,pid,cid,raw,revision,context=None):
    with suite.lock:
        p,c,a,path=suite._reframe_context(pid,cid);suite._check_revision(p,revision)
        if context and (p['revision']!=context['revision'] or p.get('activeSequenceId')!=context['sequence'] or cid!=context['clipId']):raise ValueError('O contexto da máscara mudou; analise ou carregue novamente.')
        data=normalize(raw);validate_admission(suite,p,c,a,path,data)
        if data:c['maskTracking']=data
        else:c.pop('maskTracking',None)
        return suite._save_project(p)
