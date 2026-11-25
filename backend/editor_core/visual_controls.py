"""Projection/validation for manual mask and chroma controls, no Qt rules."""
import math
import re
from .mask_graph import MASK_SHAPES,CHROMA_PRESETS,normalize_mask,normalize_chroma_key
from .visual_transform import normalize_transform,RANGES


def parameter_specs(kind,width,height):
    if kind=='visualTransform':
        names=dict(x='Posição X (fração do quadro)',y='Posição Y (fração do quadro)',scale='Escala',rotation='Rotação (°)',opacity='Opacidade',left='Corte esquerdo',right='Corte direito',top='Corte superior',bottom='Corte inferior')
        return [dict(key=key,label=names[key],min=low,max=high,step=1 if key=='rotation' else .01) for key,(low,high) in RANGES.items()]
    if kind=='mask':
        return [dict(key=key,label=label,min=lo,max=hi,step=step) for key,label,lo,hi,step in [
            ('x','X (px)',-width,width,1),('y','Y (px)',-height,height,1),
            ('w','Largura (px)',1,width,1),('h','Altura (px)',1,height,1),
            ('feather','Suavização (px)',0,200,1),('expansion','Expansão (px)',-200,200,1),
            ('opacity','Opacidade',0,1,.01),('roundness','Cantos arredondados',0,1,.01)]]
    return [dict(key=key,label=label,min=lo,max=hi,step=step) for key,label,lo,hi,step in [
        ('similarity','Tolerância',.00001,1,.001),('blend','Borda',0,1,.001),
        ('feather','Suavização (px)',0,200,1),('pedestal','Pedestal',-.5,.5,.01),
        ('shadow','Sombras',0,.95,.01),('highlight','Altas luzes',.05,1,.01),
        ('transparency','Opacidade da chave',0,1,.01),('choke','Contrair matte',0,1,.01),
        ('soften','Suavizar matte',0,50,.1),('correctHue','Matiz',-180,180,1),
        ('correctSaturation','Saturação',-1,1,.01)]]


def update_visual(kind,raw,key,value,width,height):
    if kind not in ('mask','chromaKey','visualTransform'):raise ValueError('Controle visual desconhecido.')
    normalize=(lambda item:normalize_mask(item,width,height)) if kind=='mask' else (normalize_transform if kind=='visualTransform' else normalize_chroma_key)
    cfg=normalize(raw)
    numeric={p['key']:p for p in parameter_specs(kind,width,height)}
    if key in numeric:
        number=float(value)
        spec=numeric[key]
        if not math.isfinite(number) or not spec['min']<=number<=spec['max']:
            raise ValueError('Parâmetro visual fora da faixa permitida.')
        value=number
    elif key in ('enabled','invert','suppress'):value=bool(value)
    elif kind=='mask' and key=='shape':
        if value not in MASK_SHAPES:raise ValueError('Forma de máscara inválida.')
        if value in ('pen','freehand') and len(cfg.get('points') or [])<3:
            cfg['points']=[(width*.25,height*.25),(width*.75,height*.25),(width*.5,height*.75)]
    elif kind=='mask' and key=='points':
        points=[]
        for pair in str(value).split(';'):
            if not pair.strip():continue
            values=pair.split(',')
            if len(values)!=2:raise ValueError('Use vértices x,y separados por ponto e vírgula.')
            x,y=map(float,values)
            if not math.isfinite(x) or not math.isfinite(y) or not 0<=x<=width or not 0<=y<=height:
                raise ValueError('Vértice fora do quadro.')
            points.append((x,y))
        if not 3<=len(points)<=16:raise ValueError('A máscara aceita de 3 a 16 vértices.')
        value=points
    elif kind=='chromaKey' and key=='color':
        value=str(value).strip().replace('#','0x',1)
        if not re.fullmatch('0x[0-9a-fA-F]{6}',value):raise ValueError('Use uma cor #RRGGBB.')
    elif kind=='chromaKey' and key=='preset':
        if value not in CHROMA_PRESETS:raise ValueError('Preset de chave inválido.')
        cfg.update(CHROMA_PRESETS[value])
    elif kind=='chromaKey' and key=='engine':
        if value not in ('rgb','yuv','luma','ultra'):raise ValueError('Chave inválida.')
    else:raise ValueError('Campo visual inválido.')
    cfg[key]=value
    if kind=='visualTransform' and (cfg['left']+cfg['right']>.98 or cfg['top']+cfg['bottom']>.98):
        raise ValueError('O recorte precisa deixar uma área de imagem visível.')
    return normalize(cfg)
