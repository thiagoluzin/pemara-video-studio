"""Versioned Program-time transcripts, scoped to a concrete sequence/mix."""
import copy
import hashlib
import json
import math
from pathlib import Path

from .common import EditorSuiteError,_now_iso
from .program_audio import signature


def view(project,sequence_id):
    if project.get('activeSequenceId')==sequence_id:return project
    sequence=next((s for s in project['sequences'] if s['sequenceId']==sequence_id),None)
    if sequence is None:raise EditorSuiteError('SEQUENCE_NOT_FOUND','A sequência da transcrição foi removida.',409)
    return {**project,**{k:copy.deepcopy(sequence.get(k,project.get(k))) for k in
        ('clips','tracks','settings','compositionGroups')},'activeSequenceId':sequence_id}


def container(project,sequence_id):
    item=project.get('sequenceTranscripts',{}).get(sequence_id)
    if not item:raise EditorSuiteError('TRANSCRIPT_EMPTY','Esta sequência ainda não tem transcrição salva.',409)
    return item


def capture(suite,project_id):
    with suite.lock:
        project=suite._load_project(project_id);sid=project['activeSequenceId'];item=container(project,sid)
        key=signature(suite,project)
        if item['programSignature']!=key:
            raise EditorSuiteError('TRANSCRIPT_SEQUENCE_CHANGED','O áudio da sequência mudou. Transcreva novamente antes de revisar ou aplicar.',409)
        stored=item['transcript'];transcript={**copy.deepcopy(stored),'assetId':'',
            'segments':suite.normalize_transcript(stored['segments'])}
        digest=hashlib.sha256(json.dumps(transcript,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return dict(projectId=project_id,assetId='',source='project',sequenceId=sid,revision=project['revision'],
            sourceKey=key,digest=digest,transcript=transcript,duration=float(item['outputDuration']))


def publish(suite,project,original,spec,analysis,model_path):
    sid=original['activeSequenceId'];key=spec['_programSignature']
    if project['activeSequenceId']!=sid or signature(suite,project)!=key:
        raise EditorSuiteError('TRANSCRIPT_SEQUENCE_CHANGED','A mixagem da sequência mudou durante a transcrição; o projeto foi preservado.',409)
    old=original.get('sequenceTranscripts',{}).get(sid)
    if old!=project.get('sequenceTranscripts',{}).get(sid):
        raise EditorSuiteError('TRANSCRIPT_CHANGED','Uma revisão da sequência foi salva durante a análise; ela foi preservada.',409)
    analysis.update(sequenceId=sid,clock='program',programSignature=key)
    duration=float(spec['_preparedDuration'])
    project.setdefault('sequenceTranscripts',{})[sid]=dict(analysisId=analysis['analysisId'],programSignature=key,
        outputDuration=duration,sourceRevision=spec['expectedRevision'],transcript=dict(language=analysis.get('language') or '',
            engine='faster-whisper',model=Path(model_path).name,segments=suite.normalize_transcript(analysis['segments']),createdAt=_now_iso()))


def history_target(suite,project,change):
    sid=change['sequenceId'];item=container(project,sid)
    if item['programSignature']!=change['sourceKey'] or signature(suite,view(project,sid))!=change['sourceKey']:
        raise EditorSuiteError('TRANSCRIPT_HISTORY_CONFLICT','O áudio da sequência mudou; restauração da palavra recusada.',409)
    return item


def place_payloads(project,payloads):
    from .group_composition import sequence_source_clock
    from .root_clock import timeline_time
    from .render_graph import to_output_time
    points=sequence_source_clock(project).time_map
    for item in payloads:
        start=item['timelineStart'];end=start+item['duration']
        raw_start=timeline_time(start,points);raw_end=timeline_time(end,points)
        if raw_end<=raw_start or abs(to_output_time(raw_start,points)-start)>1e-8 or abs(to_output_time(raw_end,points)-end)>1e-8:
            raise EditorSuiteError('TRANSCRIPT_CLOCK_AMBIGUOUS','Este trecho não possui colocação válida na régua da sequência.',409)
        item.update(timelineStart=raw_start,duration=raw_end-raw_start,sourceEnd=raw_end-raw_start)


def ruler_time(project,seconds,duration):
    from .group_composition import sequence_source_clock
    from .root_clock import timeline_time
    from .render_graph import to_output_time
    value=float(seconds)
    if not math.isfinite(value) or value<0 or value>duration+1e-8:
        raise EditorSuiteError('TRANSCRIPT_TIME_INVALID','O instante está fora da transcrição.',422)
    points=sequence_source_clock(project).time_map;raw=timeline_time(value,points)
    if abs(to_output_time(raw,points)-value)>1e-8:
        raise EditorSuiteError('TRANSCRIPT_CLOCK_AMBIGUOUS','Este instante não possui posição válida na régua.',409)
    return raw


def extraction_interval(project,start,end,duration):
    from .group_composition import sequence_source_clock
    from .root_clock import timeline_segments
    start=float(start);end=float(end)
    if not math.isfinite(end) or end-start<.01:
        raise EditorSuiteError('TRANSCRIPT_TIME_INVALID','O trecho deve ter pelo menos 10ms.',422)
    a=ruler_time(project,start,duration);b=ruler_time(project,end,duration)
    points=sequence_source_clock(project).time_map
    segments=timeline_segments(points,duration)
    # Navigation may select one alias; destructive edits must preserve every contributor.
    for i,left in enumerate(segments):
        for right in segments[i+1:]:
            if min(end,left.source_end,right.source_end)-max(start,left.source_start,right.source_start)>1e-9:
                raise EditorSuiteError('TRANSCRIPT_EXTRACT_OVERLAP','Este trecho atravessa uma transição com contribuintes sobrepostos. A exclusão por texto foi recusada para preservar a montagem.',409)
    if abs((b-a)-(end-start))>1e-8:
        raise EditorSuiteError('TRANSCRIPT_EXTRACT_OVERLAP','O trecho cruza uma mudança de relógio; exclusão recusada.',409)
    return a,b
