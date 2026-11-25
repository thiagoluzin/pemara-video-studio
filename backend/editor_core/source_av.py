"""Atomic Source assembly and relation-aware insert/overwrite planning."""
from __future__ import annotations

import uuid

from .common import EditorSuiteError, SourceAVAssembly, _clone, _now_iso
from .timeline import MAX_CLIPS, _recusa_travado


def _members(suite, project, spec):
    asset = suite._asset(project, str(spec.assetId or ''))
    if asset.get('kind') != 'video' or not asset.get('hasAudio'):
        raise EditorSuiteError('SOURCE_AV_REQUIRES_AUDIO_VIDEO', 'Escolha um vídeo com áudio para montar o par.')
    tracks = {str(t['trackId']): t for t in suite._ensure_tracks(project)}
    visual_track = tracks.get(spec.trackId or 'video')
    if visual_track is None:
        raise EditorSuiteError('TRACK_NOT_FOUND', 'Faixa de vídeo não encontrada.', 404)
    if visual_track['kind'] != 'video':
        raise EditorSuiteError('INVALID_VIDEO_DESTINATION', 'Escolha uma faixa de vídeo para o primeiro membro.')
    audio_track = tracks.get(spec.audioTrackId)
    if audio_track is None:
        raise EditorSuiteError('TRACK_NOT_FOUND', 'Faixa de áudio não encontrada.', 404)
    if audio_track['kind'] not in ('voice', 'music', 'sfx'):
        raise EditorSuiteError('INVALID_AUDIO_DESTINATION', 'Escolha uma faixa de áudio para o segundo membro.')
    payload = spec.model_dump(exclude={'expectedRevision', 'atSeconds', 'useSyncLock', 'audioTrackId', 'mode','compositionPath','entryAtEnd','rootAtSeconds'})
    payload.update(createdAt=_now_iso(), order=0, timelineStart=spec.atSeconds,
                   avLinkId=uuid.uuid4().hex)
    visual = suite._normalize_clip(project, {**payload, 'clipId': uuid.uuid4().hex,
        'audioLinked': False, 'avLinkRole': 'video'})
    audio = suite._normalize_clip(project, {**payload, 'clipId': uuid.uuid4().hex,
        'track': audio_track['kind'], 'trackId': spec.audioTrackId,
        'mediaComponent': 'audio', 'avLinkRole': 'audio'})
    # Keep the same source/time map and audio ordinal; only the visual member
    # discards embedded sound. No source extraction or new asset is necessary.
    return visual, audio


def _insert(suite, project, members, tids):
    at = members[0]['timelineStart']
    moving_ids = suite._ripple_clip_ids(project, tids, at)
    suite._edit_track_ids(project, {str(c.get('trackId') or c['track'])
        for c in project.get('clips', []) if c['clipId'] in moving_ids}, False)
    extra = []
    from .av_links import tail_relation
    links = {}
    for other in list(project.get('clips', [])):
        if other['clipId'] not in moving_ids:
            continue
        start, end = suite._clip_span(other)
        if start < at - 1e-6 and end > at + 1e-6:
            _recusa_travado(other)
            from .video_sampling import ensure_sampling_window
            ensure_sampling_window(other)
            tail = _clone(other)
            tail_relation(tail, other, links)
            tail.update(clipId=uuid.uuid4().hex, createdAt=_now_iso(), transitionIn=None)
            suite._retime(other, timeline_end=at)
            extra.append(suite._retime(tail, timeline_start=at))
    project.setdefault('clips', []).extend(extra)
    if len(project['clips']) + len(members) > MAX_CLIPS:
        raise EditorSuiteError('TOO_MANY_CLIPS', 'Limite de clipes atingido.')
    # One union, one shift. Two public inserts would shift Sync Lock twice.
    moving_ids.update(c['clipId'] for c in extra)
    delta = suite._clip_output_duration(members[0])
    suite._check_ripple_member_collisions(project, tids, moving_ids, at, delta)
    suite._shift_track(project, '', at, delta, track_ids=tids, extra_clip_ids=moving_ids)
    project['clips'].extend(members)


def _cut_interval(suite, project, at, end, tids):
    from .av_links import expand_ids
    affected_ids = set(expand_ids(project, [c['clipId'] for c in project.get('clips', [])
        if str(c.get('trackId') or c['track']) in tids
        and suite._clip_span(c)[1] > at + 1e-6 and suite._clip_span(c)[0] < end - 1e-6]))
    suite._edit_track_ids(project, {str(c.get('trackId') or c['track'])
        for c in project.get('clips', []) if c['clipId'] in affected_ids}, False)
    kept = []
    from .av_links import tail_relation
    links = {}
    for other in project.get('clips', []):
        if other['clipId'] not in affected_ids:
            kept.append(other)
            continue
        start, stop = suite._clip_span(other)
        if stop <= at + 1e-6 or start >= end - 1e-6:
            kept.append(other)
            continue
        _recusa_travado(other)
        from .video_sampling import ensure_sampling_window
        ensure_sampling_window(other)
        if start >= at - 1e-6 and stop <= end + 1e-6:
            continue
        if start < at and stop > end:
            tail = _clone(other)
            tail_relation(tail, other, links)
            tail.update(clipId=uuid.uuid4().hex, createdAt=_now_iso(), transitionIn=None)
            kept.append(suite._retime(other, timeline_end=at))
            kept.append(suite._retime(tail, timeline_start=end))
        elif start < at:
            kept.append(suite._retime(other, timeline_end=at))
        else:
            kept.append(suite._retime(other, timeline_start=end))
    if len(kept) > MAX_CLIPS:
        raise EditorSuiteError('TOO_MANY_CLIPS', 'Limite de clipes atingido.')
    project['clips'] = kept


def _overwrite(suite, project, members, tids):
    at,end=suite._clip_span(members[0]);_cut_interval(suite,project,at,end,tids)
    if len(project['clips'])+len(members)>MAX_CLIPS:raise EditorSuiteError('TOO_MANY_CLIPS','Limite de clipes atingido.')
    project['clips'].extend(members)


def assemble_source_av(suite, project_id: str, spec: SourceAVAssembly):
    from .composition_interval import edit
    with suite.lock:
        project = _clone(suite._load_project(project_id))
        suite._check_revision(project, spec.expectedRevision)
        result,changed=edit(suite,project,'av-'+spec.mode,spec)
        return suite._decorate_project(suite._save_project(result) if changed else project)
