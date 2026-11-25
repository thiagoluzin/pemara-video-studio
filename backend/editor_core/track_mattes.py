"""Validated video-track matte dependencies; hidden references remain explicit."""
from __future__ import annotations
from .common import EditorSuiteError


def normalize_matte(raw):
    if not isinstance(raw,dict) or not raw.get('sourceTrackId'):return None
    mode=str(raw.get('mode') or 'alpha').lower()
    if mode not in ('alpha','luma'):mode='alpha'
    return dict(sourceTrackId=str(raw['sourceTrackId'])[:80],mode=mode,
                invert=bool(raw.get('invert')),showSource=bool(raw.get('showSource')))


def validate_mattes(tracks):
    by_id={str(t.get('trackId') or ''):t for t in tracks}
    for key,track in by_id.items():
        cfg=normalize_matte(track.get('trackMatte'))
        if cfg is None:continue
        if track.get('kind')!='video':
            raise EditorSuiteError('MATTE_TRACK_KIND','Track matte exige uma faixa de vídeo.',409)
        source=by_id.get(cfg['sourceTrackId'])
        if source is None or source.get('kind')!='video':
            raise EditorSuiteError('MATTE_SOURCE_MISSING','A faixa de vídeo do matte não existe.',409)
        seen={key};current=cfg['sourceTrackId']
        while current in by_id:
            if current in seen:
                raise EditorSuiteError('MATTE_CYCLE','Este track matte cria um ciclo entre faixas.',409)
            seen.add(current);next_cfg=normalize_matte(by_id[current].get('trackMatte'))
            if next_cfg is None:break
            current=next_cfg['sourceTrackId']


def layer_mattes(tracks):
    validate_mattes(tracks)
    indices={t['trackId']:i for i,t in enumerate(tracks)}
    result=[]
    for track in tracks:
        cfg=normalize_matte(track.get('trackMatte'))
        result.append({**cfg,'sourceIndex':indices[cfg['sourceTrackId']]} if cfg else None)
    return result


def prepare_layers(track_specs, configs, build, width, height, fps, total, filters):
    """Build a dependency DAG once, split each output for its real consumers."""
    from .mask_graph import track_matte_filters
    from .render_graph import fmt
    count=len(track_specs);configs=list(configs)+[None]*max(0,count-len(configs))
    references={i:[] for i in range(count)}
    for cfg in configs:
        if cfg is not None:
            source=cfg['sourceIndex']
            if not isinstance(source,int) or not 0<=source<count:raise ValueError('Fonte do matte inválida.')
            references[source].append(cfg)
    for index in range(count):
        seen=set();current=index
        while configs[current] is not None:
            if current in seen:raise ValueError('Ciclo entre faixas de matte.')
            seen.add(current);current=configs[current]['sourceIndex']
    visible=[bool(track_specs[i]) and (not references[i] or any(c.get('showSource') for c in references[i])) for i in range(count)]
    uses=[len(references[i])+int(visible[i]) for i in range(count)]
    ready={};visiting=set()
    def take(index):
        if index not in ready:
            if index in visiting:raise ValueError('Ciclo entre faixas de matte.')
            visiting.add(index)
            raw=build(index)
            if not raw:
                raw=f'vmat_empty_{index}'
                filters.append(f'color=c=black:s={width}x{height}:r={fmt(fps)},format=rgba,colorchannelmixer=aa=0,trim=duration={fmt(total)},setpts=PTS-STARTPTS[{raw}]')
            cfg=configs[index]
            if cfg is not None:
                source=take(cfg['sourceIndex']);output=f'vmat_done_{index}'
                filters.extend(track_matte_filters(cfg.get('mode','alpha'),base_label=f'[{raw}]',matte_label=f'[{source}]',
                    prefix=f'vmat_{index}_',out_label=f'[{output}]',invert=bool(cfg.get('invert'))))
                raw=output
            if uses[index]>1:
                copies=[f'vmat_copy_{index}_{j}' for j in range(uses[index])]
                filters.append(f'[{raw}]split={len(copies)}'+''.join(f'[{label}]' for label in copies))
            else:copies=[raw]
            ready[index]=copies;visiting.remove(index)
        if not ready[index]:raise ValueError('Saída de matte usada além do declarado.')
        return ready[index].pop()
    layers={i:take(i) for i in range(count) if visible[i]}
    for queue in ready.values():
        for label in queue:filters.append(f'[{label}]nullsink')
    return layers
