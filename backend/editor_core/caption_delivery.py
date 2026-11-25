"""Subtitle intervals on the same composed output clock as video rendering."""
from __future__ import annotations

import copy

from .common import EditorSuiteError
from .group_composition import prepare_flatten_groups,sequence_source_clock
from .render_graph import to_output_time
from .temporal_map import ClipTimeMap


def is_subtitle(clip: dict) -> bool:
    return clip.get('track')=='caption' or (clip.get('track')=='text' and clip.get('generatedBy') in ('offline_cpu_asr','caption_import'))


def output_segments(project: dict, *, stack: tuple[str,...]=()) -> list[dict]:
    """Map direct and nested captions, preserving multiple simultaneous cues.

    Rebuild live flattened owners just as the compositor does. Child intervals
    are already in the child's output clock before the parent's source trim,
    reverse, speed ramp or freeze is applied.
    """
    prepared=prepare_flatten_groups(project)
    clock=sequence_source_clock(prepared)
    rows=[]
    for clip in prepared.get('clips') or []:
        text=str(clip.get('text') or '').strip()
        if text and is_subtitle(clip):
            start=float(clip.get('timelineStart') or 0)
            rows.append(dict(start=to_output_time(start,clock.time_map),
                             end=to_output_time(start+float(clip.get('duration') or 0),clock.time_map),text=text))
        sid=str(clip.get('sequenceId') or '')
        if not sid:
            continue
        if sid in stack or sid==str(prepared.get('activeSequenceId') or '') or len(stack)>=8:
            raise EditorSuiteError('SEQUENCE_CYCLE','Ciclo ou limite de aninhamento excedido na legenda.',422)
        sequence=next((s for s in prepared.get('sequences') or [] if str(s.get('sequenceId'))==sid),None)
        if sequence is None:
            raise EditorSuiteError('SEQUENCE_NOT_FOUND','Sequência da legenda aninhada ausente.',404)
        child=copy.deepcopy(prepared)
        child.update(activeSequenceId=sid,clips=copy.deepcopy(sequence.get('clips') or []),
                     tracks=copy.deepcopy(sequence.get('tracks') or []),
                     settings=copy.deepcopy(sequence.get('settings') or prepared.get('settings') or {}),
                     compositionGroups=copy.deepcopy(sequence.get('compositionGroups') or []))
        temporal=ClipTimeMap.from_clip(clip)
        base=to_output_time(float(clip.get('timelineStart') or 0),clock.time_map)
        for cue in output_segments(child,stack=(*stack,sid)):
            for interval in temporal.source_intervals(cue['start'],cue['end']):
                rows.append(dict(start=base+interval.output_start,end=base+interval.output_end,text=cue['text']))
        if len(rows)>100000:
            raise EditorSuiteError('CAPTION_LIMIT','A exportação excedeu 100 mil intervalos de legenda.',422)
    result=[]
    for row in rows:
        start=max(0.,row['start']);end=min(clock.duration,row['end'])
        if end-start>=.001:
            result.append(dict(start=start,end=end,text=row['text']))
    return sorted(result,key=lambda row:(row['start'],row['end'],row['text']))
