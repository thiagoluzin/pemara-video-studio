"""Clip-relative affine animation, sampled by FFmpeg at the actual frame PTS.

Inverse mapping keeps a fixed output canvas and transparent outside/crop regions.
Curves share the editor's segment coefficients, not a temporal sampling grid.
"""
from .keyframes import KEYFRAME_RANGES, normalize_keyframes
from .audio_automation import _expression
from .visual_transform import normalize_transform


def curve_expression(points, default, prop, time='T'):
    if not points:return format(float(default),'.17g')
    expression=_expression(points,clock=time)
    low,high=KEYFRAME_RANGES[prop]
    # Reparametrizar uma reta/cubica apos split muda os ultimos bits do
    # double. Em uma borda inteira, geq pode entao escolher outro pixel.
    # Canonizar apenas o VALOR em cada PTS; nao quantizar tempos ou pontos.
    return f'(round(clip({expression},{low:.17g},{high:.17g})*1000000000)/1000000000)'


def animated_transform_filters(base,raw,keyframes,width,height,*,out,time_offset=0.0):
    cfg=normalize_transform(raw);curves=normalize_keyframes(keyframes)
    time = f'(T+{time_offset:.17g})' if time_offset else 'T'
    expressions={p:curve_expression(curves.get(p),cfg[p],p,time=time) for p in KEYFRAME_RANGES}
    if not any(curves.get(p) for p in KEYFRAME_RANGES if p != 'opacity') and cfg['scale']==1 and not any(cfg[p] for p in ('x','y','rotation','left','right','top','bottom')):
        return [base+"format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*("+expressions['opacity']+")':interpolation=bilinear,format=rgba"+out]
    # Registers belong to each expression/slice, and are initialized per pixel.
    # Pixel centres give symmetric rotation without a one-pixel displacement.
    setup=(f"st(2,({expressions['rotation']})*PI/180);"
           f"st(3,{expressions['scale']});st(4,{expressions['x']});st(5,{expressions['y']});"
           f"st(6,{expressions['opacity']});")
    x=f'(X-({width}-1)/2-ld(4)*{width})'
    y=f'(Y-({height}-1)/2-ld(5)*{height})'
    setup+=(f'st(0,(cos(ld(2))*{x}+sin(ld(2))*{y})/ld(3)+({width}-1)/2);'
            f'st(1,(-sin(ld(2))*{x}+cos(ld(2))*{y})/ld(3)+({height}-1)/2);')
    left=round(cfg['left']*width);right=width-round(cfg['right']*width)
    top=round(cfg['top']*height);bottom=height-round(cfg['bottom']*height)
    inside=f'gte(ld(0),{left})*lt(ld(0),{right})*gte(ld(1),{top})*lt(ld(1),{bottom})'
    channels=[f"{p}='{setup}{p}(ld(0),ld(1))'" for p in ('r','g','b')]
    channels.append(f"a='{setup}alpha(ld(0),ld(1))*ld(6)*({inside})'")
    return [base+'format=gbrap,geq='+':'.join(channels)+':interpolation=bilinear,format=rgba'+out]


def animated_overlay_filters(base,spec,width,height,fps,*,prefix,out):
    """Preserve overlay's free-space position semantics on a fixed canvas."""
    from .render_graph import build_video_graph
    from .overlay_graph import OVERLAY_DEFAULTS
    sw=max(1,int(spec.get('sourceWidth') or width));sh=max(1,int(spec.get('sourceHeight') or height))
    source_w=width;source_h=max(2,2*round(width*sh/sw/2))
    start=max(0.,float(spec.get('start',0.)));end=float(spec.get('end',0.))
    clip=dict(spec.get('sourceSpec') or {})
    clip.update(input=spec['input'],timelineStart=0)
    clip.setdefault('duration',end-start);clip.setdefault('sourceStart',0);clip.setdefault('speed',1)
    filters,label,_=build_video_graph([clip],source_w,source_h,fps,prefix=prefix+'src',preserve_alpha=True)
    curves=normalize_keyframes(spec.get('keyframes'))
    expressions={p:curve_expression(curves.get(p),spec.get(p,OVERLAY_DEFAULTS['overlay'+p.title()]),p) for p in KEYFRAME_RANGES}
    setup=(f"st(2,({expressions['rotation']})*PI/180);st(3,{expressions['scale']});"
           f"st(4,{expressions['x']});st(5,{expressions['y']});st(6,{expressions['opacity']});"
           f"st(7,ld(3)*(abs(cos(ld(2)))*{source_w}+abs(sin(ld(2)))*{source_h}));"
           f"st(8,ld(3)*(abs(sin(ld(2)))*{source_w}+abs(cos(ld(2)))*{source_h}));")
    x=f'(X-(({width}-ld(7))*ld(4)+(ld(7)-1)/2))'
    y=f'(Y-(({height}-ld(8))*ld(5)+(ld(8)-1)/2))'
    setup+=(f'st(0,(cos(ld(2))*{x}+sin(ld(2))*{y})/ld(3)+({source_w}-1)/2);'
            f'st(1,(-sin(ld(2))*{x}+cos(ld(2))*{y})/ld(3)+({source_h}-1)/2);')
    inside=f'gte(ld(0),0)*lt(ld(0),{source_w})*gte(ld(1),0)*lt(ld(1),{source_h})'
    channels=[f"{p}='{setup}{p}(ld(0),ld(1))'" for p in ('r','g','b')]
    channels.append(f"a='{setup}alpha(ld(0),ld(1))*ld(6)*({inside})'")
    retained=spec.get('retainedWindow')
    filters.append(f'[{label}]format=gbrap,pad=w=max(iw\\,{width}):h=max(ih\\,{height}):x=0:y=0:color=black@0,geq='+':'.join(channels)+f':interpolation=bilinear,crop={width}:{height}:0:0,format=rgba[{prefix}uncropped]')
    label=prefix+'uncropped'
    if retained:
        from .overlay_window import sample
        label=sample(filters,label,retained,prefix+'sample')
    filters.append(f'[{label}]setpts=PTS+{start:.17g}/TB{out}')
    return filters


def native_overlay_filters(spec,width,height,fps,*,prefix,current,out):
    """Use frame-evaluated overlay coordinates when scale/rotation are fixed."""
    import math
    from .render_graph import build_video_graph
    from .overlay_graph import OVERLAY_DEFAULTS,overlay_scale_width
    sw=max(1,int(spec.get('sourceWidth') or width));sh=max(1,int(spec.get('sourceHeight') or height))
    source_h=max(2,2*round(width*sh/sw/2));start=max(0.,float(spec.get('start',0)));end=float(spec.get('end',0))
    clip=dict(spec.get('sourceSpec') or {});clip.update(input=spec['input'],timelineStart=0)
    clip.setdefault('duration',end-start);clip.setdefault('sourceStart',0);clip.setdefault('speed',1)
    filters,label,_=build_video_graph([clip],width,source_h,fps,prefix=prefix+'src',preserve_alpha=True)
    curves=normalize_keyframes(spec.get('keyframes'))
    values={p:spec.get(p,OVERLAY_DEFAULTS['overlay'+p.title()]) for p in KEYFRAME_RANGES}
    pieces=['format=rgba',f"scale={overlay_scale_width(width,values['scale'])}:-2",'setsar=1']
    angle=math.radians(max(-180,min(180,float(values['rotation']))))
    if abs(angle)>1e-10:pieces.append(f'rotate={angle:.17g}:ow=rotw({angle:.17g}):oh=roth({angle:.17g}):c=none')
    if curves.get('opacity'):
        expression=curve_expression(curves['opacity'],values['opacity'],'opacity')
        pieces.append("format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*("+expression+")',format=rgba")
    elif values['opacity']<1:pieces.append(f"colorchannelmixer=aa={float(values['opacity']):.17g}")
    retained=spec.get('retainedWindow')
    if not retained:pieces.append(f'setpts=PTS+{start:.17g}/TB')
    fg=prefix+'fg';filters.append(f'[{label}]'+','.join(pieces)+f'[{fg}]')
    if retained:
        from .overlay_window import sample,clock
        sampled=sample(filters,fg,retained,prefix+'sample')
        fg=prefix+'placed';filters.append(f'[{sampled}]setpts=PTS-STARTPTS+{start:.17g}/TB[{fg}]')
    local=clock(retained,f'(t-{start:.17g})') if retained else f'(t-{start:.17g})'
    x=curve_expression(curves.get('x'),values['x'],'x',time=local)
    y=curve_expression(curves.get('y'),values['y'],'y',time=local)
    filters.append(f"[{current}][{fg}]overlay=x='(W-w)*({x})':y='(H-h)*({y})':eval=frame:format=auto:enable='gte(t,{start:.17g})*lt(t,{end:.17g})'[{out}]")
    return filters
