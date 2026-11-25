"""First-order scanline camera-pose correction with explicit sensor readout.

Not a high-frequency motion/occlusion solver: readout is a user calibration,
and image-space camera velocity is estimated from the observed frame poses.
"""
from __future__ import annotations
import math
import re

DIRECTIONS=('top-bottom','bottom-top','left-right','right-left')


def settings(raw):
    if raw is None:return dict(enabled=False,readoutMs=0.,direction='top-bottom')
    if not isinstance(raw,dict) or not isinstance(raw.get('enabled',False),bool):
        raise ValueError('Configuração de rolling shutter inválida.')
    try:ms=float(raw.get('readoutMs',0.))
    except (ValueError,TypeError) as exc:raise ValueError('Tempo de leitura inválido.') from exc
    direction=raw.get('direction','top-bottom')
    if not math.isfinite(ms) or not 0<=ms<=1000/30+1e-6 or direction not in DIRECTIONS:
        raise ValueError('Use leitura de 0 a 33,333 ms e uma direção válida.')
    return dict(enabled=raw.get('enabled',False),readoutMs=ms,direction=direction)


def velocity(data):
    import numpy as np
    width,height=data['geometry'];points=data['points'];n=len(points)
    normal=np.diag([1/width,1/height,1.]);denormal=np.diag([width,height,1.])
    poses=[np.array([[p['a'],-p['b'],p['x']],[p['b'],p['a'],p['y']],[0,0,1.]]) for p in points]
    values=[]
    for index,current in enumerate(poses):
        lo=max(0,index-1);hi=min(n-1,index+1)
        seconds=points[hi]['t']-points[lo]['t']
        if seconds<=0:raise ValueError('Relógio da análise inválido.')
        # Derivative per 30fps working frame, expressed in current normalized
        # image coordinates. Central differences, one-sided at the endpoints.
        rate=(poses[hi]-poses[lo])/(seconds*30)
        rate=normal@rate@np.linalg.inv(current)@denormal
        values.append(rate[:2])
    return values


def readout(config):
    cfg=settings(config)
    if not cfg['enabled']:return 0.,1
    factor=cfg['readoutMs']*30/1000
    if cfg['direction'] in ('bottom-top','right-left'):factor=-factor
    return factor,0 if cfg['direction'] in ('left-right','right-left') else 1


def crop_bound(matrix,rate,factor,axis,width,height):
    """Conservative analytic envelope, including the quadratic row-pose term.

    q = c + L*u/z, u in [-.5,.5]^2
    sample = q + r*(q_axis-.5)*(V*q + v)
    Bounds of linear and quadratic terms give A/z+B/z² <= source margin.
    """
    import numpy as np
    center=matrix@np.array([.5,.5,1.]);linear=matrix[:2,:2]
    vcenter=rate[:,:2]@center[:2]+rate[:,2]
    target=center[:2]+factor*(center[axis]-.5)*vcenter
    row=linear[axis];vary=rate[:,:2]@linear
    first=linear+factor*((center[axis]-.5)*vary+np.outer(vcenter,row))
    second=abs(factor)*np.sum(np.abs(row))*.5*np.sum(np.abs(vary),axis=1)*.5
    margin=np.minimum(target,1-target)-np.array([1/width,1/height])
    if np.any(margin<=0):raise ValueError('Leitura/movimento excede o quadro; reduza a leitura ou o trecho.')
    a=np.sum(np.abs(first),axis=1)*.5
    return max(1.,float(np.max((a+np.sqrt(a*a+4*margin*second))/(2*margin))))


def filter_chain(data,maps):
    from .audio_automation import _expression
    factor,axis=readout(data.get('rollingShutter'));rates=velocity(data)
    def expression(values):
        return re.sub(r'\bt\b','T',_expression([dict(t=p['t'],v=float(v)) for p,v in zip(maps,values,strict=True)]))
    m=[expression([p['m'][i] for p in maps]) for i in range(6)]
    v=[expression([rate.ravel()[i] for rate in rates]) for i in range(6)]
    setup=(f'st(0,({m[0]})*X/W+({m[1]})*Y/H+({m[2]}));'
           f'st(1,({m[3]})*X/W+({m[4]})*Y/H+({m[5]}));'
           f'st(2,{factor:.17g}*(ld({axis})-.5));'
           f'st(3,(ld(0)+ld(2)*(({v[0]})*ld(0)+({v[1]})*ld(1)+({v[2]})))*W);'
           f'st(4,(ld(1)+ld(2)*(({v[3]})*ld(0)+({v[4]})*ld(1)+({v[5]})))*H);')
    channels=[f"{p}='{setup}{p}(ld(3),ld(4))'" for p in ('r','g','b')]
    channels.append(f"a='{setup}alpha(ld(3),ld(4))*gte(ld(3),0)*lt(ld(3),W)*gte(ld(4),0)*lt(ld(4),H)'")
    begin,end=data['interval']
    return ['fps=fps=30:start_time=0',f'trim=start={begin:.9f}:end={end:.9f}',
            'format=gbrap','geq='+':'.join(channels)+':interpolation=bilinear','format=rgba']
