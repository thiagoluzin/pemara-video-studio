"""Frame-relative transforms/crops applied after key/mask alpha is established."""
import math

DEFAULTS=dict(enabled=True,x=0.,y=0.,scale=1.,rotation=0.,opacity=1.,left=0.,right=0.,top=0.,bottom=0.)
RANGES=dict(x=(-1.,1.),y=(-1.,1.),scale=(.05,4.),rotation=(-180.,180.),opacity=(0.,1.),left=(0.,.95),right=(0.,.95),top=(0.,.95),bottom=(0.,.95))


def normalize_transform(raw):
    source=raw if isinstance(raw,dict) else {};out=dict(DEFAULTS)
    out['enabled']=bool(source.get('enabled',True))
    for key,(low,high) in RANGES.items():
        try:value=float(source.get(key,DEFAULTS[key]))
        except (TypeError,ValueError,OverflowError):value=DEFAULTS[key]
        out[key]=max(low,min(high,value)) if math.isfinite(value) else DEFAULTS[key]
    for a,b in (('left','right'),('top','bottom')):
        if out[a]+out[b]>.98:out[b]=max(0.,.98-out[a])
    return out


def transform_filters(base,raw,width,height,fps,duration,*,prefix,out):
    cfg=normalize_transform(raw);angle=cfg['rotation']*math.pi/180
    left=round(cfg['left']*width);right=round(cfg['right']*width)
    top=round(cfg['top']*height);bottom=round(cfg['bottom']*height)
    w=max(1,width-left-right);h=max(1,height-top-bottom)
    dx=(left-right)*cfg['scale']/2;dy=(top-bottom)*cfg['scale']/2
    tx=dx*math.cos(angle)-dy*math.sin(angle)+cfg['x']*width
    ty=dx*math.sin(angle)+dy*math.cos(angle)+cfg['y']*height
    chain=f'format=rgba,crop={w}:{h}:{left}:{top},scale=w=max(1\\,round(iw*{cfg["scale"]:.12g})):h=max(1\\,round(ih*{cfg["scale"]:.12g})):flags=lanczos'
    if abs(angle)>1e-10:chain+=f',rotate={angle:.12g}:ow=rotw({angle:.12g}):oh=roth({angle:.12g}):c=none'
    chain+=f',colorchannelmixer=aa={cfg["opacity"]:.12g}'
    return [f'{base}{chain}[{prefix}fg]',
        f'color=c=black@0:s={width}x{height}:r={fps:.12g}:d={duration:.12g},format=rgba[{prefix}bg]',
        f'[{prefix}bg][{prefix}fg]overlay=x=(W-w)/2+({tx:.12g}):y=(H-h)/2+({ty:.12g}):format=auto:shortest=1{out}']
