"""Luminance represented by decoded HDR signals, never a monitor measurement."""
from __future__ import annotations

import numpy as np

PRIMARIES={'bt709':(.2126,.7152,.0722),'bt2020':(.2627,.6780,.0593)}


def unavailable(message):
    return dict(available=False,message=message,waveform=[],parade=[],physicalMeasurement=False)


def represented_luminance(rgb, transfer, primaries):
    """PQ absolute EOTF; HLG uses an explicit ideal 1000-nit/gamma1.2 model.

    Chroma reconstruction/matrix decoding happen before this function. The
    primaries used for linear Y are deliberately independent of that matrix.
    """
    if primaries not in PRIMARIES:return unavailable('Primárias RGB não identificadas/suportadas para luminância HDR.')
    if transfer not in ('ST2084','STD_B67'):return unavailable('Este quadro não usa PQ/HLG; os gráficos de código continuam disponíveis.')
    signals=np.asarray(rgb,dtype=np.float64)
    if signals.ndim!=3 or signals.shape[0]!=3 or not signals.size or not np.isfinite(signals).all():
        raise ValueError('Componentes HDR inválidos.')
    invalid=np.any((signals < -1e-6)|(signals > 1+1e-6),axis=0)
    bounded=np.clip(signals,0,1)
    weights=np.array(PRIMARIES[primaries])[:,None,None]
    if transfer=='ST2084':
        e=bounded**(32/2523)
        linear=10000*(np.maximum(e-3424/4096,0)/(2413/128-2392/128*e))**(16384/2610)
        ceiling=10000
        model='PQ ST2084; nits representados pelo sinal'
        assumed=False
    else:
        scene=np.where(bounded<=.5,bounded**2/3,(np.exp((bounded-.55991073)/.17883277)+.28466892)/12)
        scene_y=np.sum(scene*weights,axis=0)
        # Shared luminance-dependent OOTF, not independent per-channel gamma.
        linear=1000*scene*scene_y[None,:,:]**.2
        ceiling=1000
        model='HLG: modelo ideal de referência 1000 nits, gama de sistema 1,2'
        assumed=True
    luminance=np.sum(linear*weights,axis=0)
    h,w=luminance.shape;columns=np.broadcast_to(np.linspace(0,63,w).astype(int),(h,w))
    def density(values):
        vertical=np.clip(np.rint((1-np.log10(1+values)/np.log10(1+ceiling))*63),0,63).astype(int)
        counts=np.bincount((vertical*64+columns).ravel(),minlength=4096)
        return np.sqrt(counts/max(1,counts.max())).round(4).tolist()
    return dict(available=True,message='',primaries=primaries,model=model,unit='cd/m² (nits)',
                referenceAssumed=assumed,referencePeakNits=ceiling,physicalMeasurement=False,
                minimum=float(luminance.min()),maximum=float(luminance.max()),mean=float(luminance.mean()),
                percentile95=float(np.percentile(luminance,95)),outOfDomainSamples=int(invalid.sum()),
                clampingPolicy='RGB′ fora de 0–1 é limitado para aplicar a curva; amostras afetadas são contadas.',
                waveform=density(luminance),parade=[density(v) for v in linear],
                channelMaximum=[float(v.max()) for v in linear],
                axis='log10(1+nits)',axisTicks=[0,1,10,100,1000,10000] if ceiling==10000 else [0,1,10,100,1000])


def verified_primaries(profile, *, matrix, transfer, limited):
    """A file header is usable only when it agrees with this decoded frame."""
    if transfer not in ('ST2084','STD_B67'):return None,'Quadro SDR: as escalas HDR em nits não se aplicam.'
    if not profile:return None,'Aguardando metadados da fonte para luminância HDR.'
    if profile.get('dynamicHdr'):return None,'Dolby Vision não está homologado para este cálculo de nits.'
    spaces={'bt709':'BT709','bt2020nc':'BT2020','smpte170m':'BT601','bt470bg':'BT601'}
    transfers={'smpte2084':'ST2084','arib-std-b67':'STD_B67'}
    ranges={'tv':True,'pc':False}
    if (spaces.get(profile.get('color_space'))!=matrix or transfers.get(profile.get('color_transfer'))!=transfer
            or ranges.get(profile.get('color_range')) is not limited):
        return None,'Metadados da fonte não confirmam matriz/faixa/transferência deste quadro; nits indisponíveis.'
    primaries=profile.get('color_primaries')
    if primaries not in PRIMARIES:return None,'Primárias RGB ausentes ou não suportadas; não serão inferidas pela matriz YUV.'
    return primaries,''
