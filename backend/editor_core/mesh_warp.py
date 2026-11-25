"""Nine-point, piecewise affine image deformation with an injective mesh."""
from __future__ import annotations
import math

GRID=[dict(x=x/2,y=y/2) for y in range(3) for x in range(3)]
TRIANGLES=[tri for y in range(2) for x in range(2) for tri in
           [(3*y+x,3*y+x+1,3*y+x+4),(3*y+x,3*y+x+4,3*y+x+3)]]


def identity():return dict(enabled=True,points=[dict(p) for p in GRID])


def cross(a,b,c):return (b['x']-a['x'])*(c['y']-a['y'])-(b['y']-a['y'])*(c['x']-a['x'])


def _intersects(a,b,c,d):
    values=[cross(a,b,c),cross(a,b,d),cross(c,d,a),cross(c,d,b)]
    if values[0]*values[1]<-1e-14 and values[2]*values[3]<-1e-14:return True
    for value,p,q,r in [(values[0],c,a,b),(values[1],d,a,b),(values[2],a,c,d),(values[3],b,c,d)]:
        if abs(value)<1e-10 and min(q['x'],r['x'])-1e-10<=p['x']<=max(q['x'],r['x'])+1e-10 and min(q['y'],r['y'])-1e-10<=p['y']<=max(q['y'],r['y'])+1e-10:
            return True
    return False


def normalize(raw):
    if raw is None or raw=={}:return {}
    if not isinstance(raw,dict) or not isinstance(raw.get('enabled',True),bool):raise ValueError('Malha Warp inválida.')
    points=raw.get('points')
    if not isinstance(points,list) or len(points)!=9:raise ValueError('Warp exige nove pontos em uma malha3×3.')
    out=[]
    for point in points:
        try:x,y=float(point['x']),float(point['y'])
        except (KeyError,TypeError,ValueError,OverflowError) as exc:raise ValueError('Ponto de malha inválido.') from exc
        if not all(math.isfinite(v) and -.5<=v<=1.5 for v in (x,y)):raise ValueError('Use coordenadas de malha entre -0,5 e1,5.')
        out.append(dict(x=x,y=y))
    for a,b,c in TRIANGLES:
        if cross(out[a],out[b],out[c])<=1e-5:raise ValueError('A malha está dobrada ou achatada; afaste os pontos.')
    edges=sorted({tuple(sorted(edge)) for a,b,c in TRIANGLES for edge in ((a,b),(b,c),(c,a))})
    for index,(a,b) in enumerate(edges):
        for c,d in edges[index+1:]:
            if not {a,b}&{c,d} and _intersects(out[a],out[b],out[c],out[d]):raise ValueError('As linhas da malha não podem se cruzar.')
    return dict(enabled=raw.get('enabled',True),points=out)


def active(raw):
    data=normalize(raw)
    return bool(data and data['enabled'] and data['points']!=GRID)


def inverse_triangles(raw):
    points=normalize(raw)['points'];result=[]
    for ids in TRIANGLES:
        a,b,c=[points[i] for i in ids];det=cross(a,b,c)
        ux=(c['y']-a['y'])/det;uy=-(c['x']-a['x'])/det
        vx=-(b['y']-a['y'])/det;vy=(b['x']-a['x'])/det
        result.append(dict(ids=ids,u=(ux,uy,-ux*a['x']-uy*a['y']),v=(vx,vy,-vx*a['x']-vy*a['y'])))
    return result


def chain(raw):
    if not active(raw):return []
    triangles=inverse_triangles(raw)
    def number(v):return format(float(v),'.17g')
    def affine(values):return f'({number(values[0])}*ld(0)+{number(values[1])}*ld(1)+{number(values[2])})'
    select='-1'
    for index,tri in reversed(list(enumerate(triangles))):
        # Shared edges have the same source coordinates; deterministic first
        # triangle ownership avoids seams or double blending on the diagonal.
        test=f"st(5,{affine(tri['u'])});st(6,{affine(tri['v'])});gte(ld(5),-0.000000001)*gte(ld(6),-0.000000001)*lte(ld(5)+ld(6),1.000000001)"
        select=f'if({test},{index},{select})'
    setup=f'st(0,X/W);st(1,Y/H);st(4,{select});'
    for register,axis in [(2,'x'),(3,'y')]:
        expr='0'
        for index,tri in reversed(list(enumerate(triangles))):
            a,b,c=[GRID[i][axis] for i in tri['ids']]
            expr=f'if(eq(ld(4),{index}),({number(a)}+ld(5)*({number(b-a)})+ld(6)*({number(c-a)})),{expr})'
        setup+=f'st({register},{expr}*'+('W' if axis=='x' else 'H')+');'
    channels=[f"{p}='{setup}{p}(ld(2),ld(3))'" for p in ('r','g','b')]
    channels.append(f"a='{setup}alpha(ld(2),ld(3))*gte(ld(4),0)'")
    return ['format=gbrap','geq='+':'.join(channels)+':interpolation=bilinear','format=rgba']


def filters(base,raw,out):
    pieces=chain(raw)
    return [base+','.join(pieces)+out] if pieces else [base+'null'+out]
