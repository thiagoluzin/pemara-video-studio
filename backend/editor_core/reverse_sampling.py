"""Extend reverse around its retained decoder clock, not through a new reverse."""
from .temporal_map import ClipTimeMap


def expanded_reverse_input(window, first_pts, source_limit, input_label, prefix):
    base = ClipTimeMap.from_clip(window.timing)
    start = max(0.0, base.source_start)
    physical_duration = min(base.source_end, source_limit)-start
    if physical_duration <= 0:
        raise ValueError('A janela reversa original nao cruza a fonte fisica.')
    prefix_duration = max(0.0, -base.consumed_at(min(0.0, window.start)))
    suffix_duration = max(0.0, base.consumed_at(max(base.output_duration, window.end))-base.source_duration)
    first_pts = float(first_pts)
    stop = first_pts+physical_duration
    rows = []
    if prefix_duration and stop < source_limit:
        rows.append(f'trim=start={stop:.17g}:end={stop+prefix_duration:.17g},reverse,'
                    f'settb=AVTB,setpts=PTS-STARTPTS-{prefix_duration:.17g}/TB')
    leading = max(0.0, base.source_end-source_limit)
    rows.append(f'trim=start={start:.6f}:duration={physical_duration:.6f},reverse,'
                'settb=AVTB,setpts=PTS-STARTPTS'+(f'+{leading:.17g}/TB' if leading else ''))
    if suffix_duration and base.source_start > 0:
        rows.append(f'trim=start={max(0.0,base.source_start-suffix_duration):.17g}:end={first_pts:.17g},reverse,'
                    f'settb=AVTB,setpts=PTS-STARTPTS+{base.source_duration:.17g}/TB')
    labels = [f'{prefix}input{i}' for i in range(len(rows))]
    out = f'{prefix}clock'
    filters = [f'[{input_label}]split={len(rows)}'+''.join(f'[{label}]' for label in labels)]
    outputs = []
    for i, (label, row) in enumerate(zip(labels, rows, strict=True)):
        result = f'{prefix}part{i}';outputs.append(result)
        filters.append(f'[{label}]{row}[{result}]')
    filters.append(''.join(f'[{label}]' for label in outputs)+f'interleave=nb_inputs={len(rows)}:duration=longest[{out}]')
    return filters, out
