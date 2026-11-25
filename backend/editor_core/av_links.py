"""Explicit two-member relations and atomic edits; legacy clips are unchanged."""
from __future__ import annotations

import math
import json
import uuid

from .common import EditorSuiteError, _clone, _now_iso
from .timeline import MAX_CLIPS, MIN_SPLIT_SECONDS, _recusa_travado
from .render_graph import MIN_CLIP_SECONDS

SHARED = {'timelineStart', 'sourceStart', 'sourceEnd', 'duration', 'speed', 'speedRamp',
          'reverse', 'freeze', 'assetId', 'audioStream'}


def _link_key(link):
    return link if isinstance(link, str) else ('invalid', json.dumps(link, sort_keys=True))


def _index(project):
    clips, groups = {}, {}
    for c in project.get('clips', []):
        if isinstance(c.get('clipId'), str):
            clips[c['clipId']] = c
        if 'avLinkId' in c:
            groups.setdefault(_link_key(c['avLinkId']), []).append(c)
    tracks = {t['trackId']: t for t in project.get('tracks', []) if isinstance(t.get('trackId'), str)}
    return clips, groups, tracks


def relation(project, clip_id, *, lookup=None):
    clips, groups, tracks = lookup if lookup is not None else _index(project)
    clip = clips.get(clip_id)
    if clip is None:
        raise EditorSuiteError('CLIP_NOT_FOUND', 'Clipe não encontrado.', 404)
    link = clip.get('avLinkId')
    if 'avLinkId' not in clip:
        return [clip]
    group = groups.get(_link_key(link), [])
    valid = (isinstance(link, str) and len(link) == 32 and all(ch in '0123456789abcdef' for ch in link)
             and len(group) == 2
             and all(isinstance(c.get('clipId'), str) and isinstance(c.get('avLinkRole'), str) for c in group)
             and len({c.get('clipId') for c in group}) == 2
             and {c.get('avLinkRole') for c in group} == {'video', 'audio'})
    if valid:
        visual = next(c for c in group if c['avLinkRole'] == 'video')
        audio = next(c for c in group if c['avLinkRole'] == 'audio')
        valid = (visual.get('track') == 'video' and not visual.get('audioLinked', True)
                 and audio.get('track') in ('voice', 'music', 'sfx') and audio.get('mediaComponent') == 'audio')
        for c in group:
            tid = c.get('trackId') or c['track']
            source_tracks=tracks
            if c.get('compositionGroupIds'):
                from .composition_tracks import source_context
                context=source_context(project,list(reversed(c['compositionGroupIds'])))
                source_tracks={t['trackId']:t for t in context['tracks']}
            track = source_tracks.get(tid) if isinstance(tid, str) else None
            valid = valid and track is not None and track.get('kind') == c['track']
        # A converted speech source spans the original source coordinates. The
        # two members retain their link while video and sound use distinct files.
        different_audio = visual.get('assetId') != audio.get('assetId')
        if different_audio:
            from .audio_streams import media_source_key
            assets = {item.get('assetId'): item for item in project.get('assets', [])}
            derived = assets.get(audio.get('assetId'), {})
            original = assets.get(visual.get('assetId'), {})
            valid = (valid and derived.get('source') == 'voice-conversion'
                     and derived.get('sourceAssetId') == visual.get('assetId')
                     and derived.get('sourceMediaKey') == media_source_key(original)
                     and derived.get('sourceAudioStream') == (visual.get('audioStream') or 0)
                     and audio.get('audioStream') == 0)
        keys = ('speedRamp', 'reverse', 'freeze') if different_audio else ('assetId', 'audioStream', 'speedRamp', 'reverse', 'freeze')
        for key in keys:
            valid = valid and visual.get(key) == audio.get(key)
        for key in ('timelineStart', 'sourceStart', 'sourceEnd', 'duration', 'speed'):
            a, b = visual.get(key, 1 if key == 'speed' else 0), audio.get(key, 1 if key == 'speed' else 0)
            valid = valid and isinstance(a, (int, float)) and isinstance(b, (int, float))
            valid = valid and math.isfinite(a) and math.isfinite(b) and abs(a - b) <= 1e-6
    if not valid:
        raise EditorSuiteError('INVALID_AV_LINK', 'O vínculo de vídeo/áudio está inconsistente. Desvincule para editar os membros separadamente.')
    return [clip] + [c for c in group if c is not clip]


def validate_project(project, *, unchanged_invalid=None):
    # Active sequence is mirrored at the top. Check each sequence separately,
    # not as four duplicate members across that mirror.
    views = [project] + [s for s in project.get('sequences', []) if s.get('sequenceId') != project.get('activeSequenceId')]
    for view in views:
        current = {**project, 'clips':view.get('clips', []), 'tracks':view.get('tracks', project.get('tracks', [])),
                   'compositionGroups':view.get('compositionGroups',[])}
        lookup = _index(current)
        previous = None
        if unchanged_invalid is not None:
            old_view = unchanged_invalid if view is project else next((s for s in unchanged_invalid.get('sequences', [])
                if s.get('sequenceId') == view.get('sequenceId')), None)
            if old_view is not None:
                previous = {**unchanged_invalid, 'clips':old_view.get('clips', []),
                    'tracks':old_view.get('tracks', unchanged_invalid.get('tracks', [])),
                    'compositionGroups':old_view.get('compositionGroups',[])}
        old_lookup = _index(previous) if previous is not None else None
        checked = set()
        for c in view.get('clips', []):
            if 'avLinkId' not in c:
                continue
            key = _link_key(c['avLinkId'])
            if key in checked:
                continue
            try:
                relation(current, c['clipId'], lookup=lookup)
            except EditorSuiteError as error:
                # Explicit unlink and its captured history may preserve known
                # damaged groups, never changed/new relations or track context.
                unchanged = (error.code == 'INVALID_AV_LINK' and old_lookup is not None
                    and current['tracks'] == previous['tracks']
                    and lookup[1].get(key) == old_lookup[1].get(key))
                if not unchanged:
                    raise
                try:
                    relation(previous, c['clipId'], lookup=old_lookup)
                except EditorSuiteError as old_error:
                    if old_error.code != 'INVALID_AV_LINK':
                        raise error from old_error
                else:
                    raise error
            checked.add(key)


def expand_ids(project, ids):
    expanded, seen = [], set()
    lookup = _index(project)
    for cid in ids:
        for c in relation(project, cid, lookup=lookup):
            if c['clipId'] not in seen:
                seen.add(c['clipId'])
                expanded.append(c['clipId'])
    return expanded


def expand_tracks(suite, project, tids, at, end=None):
    """A shift/collision affecting one member also covers its partner lane."""
    tids = set(tids)
    while True:
        before = set(tids)
        for c in project.get('clips', []):
            if str(c.get('trackId') or c['track']) not in tids or not c.get('avLinkId'):
                continue
            cs, ce = suite._clip_span(c)
            if ce <= at + 1e-6 or (end is not None and cs >= end - 1e-6):
                continue
            tids |= {str(x.get('trackId') or x['track']) for x in relation(project, c['clipId'])}
        if tids == before:
            return suite._edit_track_ids(project, tids, False)


def tail_relation(tail, original, remap):
    if original.get('avLinkId'):
        tail['avLinkId'] = remap.setdefault(original['avLinkId'], uuid.uuid4().hex)


def _editable(suite, project, members):
    for c in members:
        _recusa_travado(c)
    return suite._edit_member_tracks(project,members)


def edit_pair(suite, project, clip_id, operation, spec, *, persist=True):
    members = relation(project, clip_id)
    ids = {c['clipId'] for c in members}
    if operation == 'patch':
        payload = spec.model_dump(exclude_none=True)
        payload.pop('expectedRevision', None)
        shared = {k: v for k, v in payload.items() if k in SHARED}
        if shared or any(k in payload for k in ('track', 'trackId')):
            _editable(suite, project, members)
        elif members[0].get('locked') and set(payload) - {'locked'}:
            _recusa_travado(members[0])
        updates = {}
        for c in members:
            changes = payload if c['clipId'] == clip_id else shared
            if c['avLinkRole'] == 'video' and changes.get('audioLinked'):
                raise EditorSuiteError('AV_AUDIO_DUPLICATION', 'O áudio do par está na faixa separada. Desvincule antes de ativar o som embutido.')
            out = suite._normalize_clip(project, changes, c)
            for flag, field, value in (('clearEffects', 'effects', []), ('clearAudioEffects', 'audioEffects', []),
                                       ('clearTransition', 'transitionIn', None), ('clearMask', 'mask', None),
                                       ('clearChromaKey', 'chromaKey', None),
                                       ('clearVisualTransform','visualTransform',None)):
                if changes.get(flag):
                    out[field] = value
            if out['track'] != c['track'] or out['trackId'] != c['trackId']:
                target = next((t for t in project['tracks'] if t['trackId'] == out['trackId']), None)
                if not target or target['kind'] != out['track']:
                    raise EditorSuiteError('TRACK_KIND_MISMATCH', 'A faixa de destino não aceita este membro.')
                suite._edit_track_ids(project, {out['trackId']}, False)
            updates[c['clipId']] = out
        project['clips'] = [updates.get(c['clipId'], c) for c in project['clips']]
    elif operation == 'split':
        _editable(suite, project, members)
        start, end = suite._clip_span(members[0])
        offset = spec.atSeconds - start
        if offset <= MIN_SPLIT_SECONDS or end - spec.atSeconds <= MIN_SPLIT_SECONDS:
            raise EditorSuiteError('INVALID_SPLIT_POINT', 'Escolha um ponto no meio do par.')
        if len(project['clips']) + 2 > MAX_CLIPS:
            raise EditorSuiteError('TOO_MANY_CLIPS', 'Limite de clipes atingido.')
        tails, heads, tail_link = [], {}, uuid.uuid4().hex
        for c in members:
            head, tail = _clone(c), _clone(c)
            if c['track'] == 'video' and (c.get('renderSpanId') or any(
                other.get('transitionClock') == 'composed' and other.get('trackId') == c['trackId']
                for other in project['clips'])):
                head['renderSpanId'] = tail['renderSpanId'] = c.get('renderSpanId') or uuid.uuid4().hex
            suite._trim_source_window(head, 0, offset)
            suite._trim_source_window(tail, offset, end - start)
            tail.update(clipId=uuid.uuid4().hex, avLinkId=tail_link, timelineStart=round(spec.atSeconds, 6),
                        createdAt=_now_iso(), transitionIn=None, order=int(c.get('order') or 0) + 1)
            heads[c['clipId']] = suite._normalize_clip(project, head)
            tails.append(suite._normalize_clip(project, tail))
        project['clips'] = [heads.get(c['clipId'], c) for c in project['clips']] + tails
    elif operation in ('trim', 'ripple_trim'):
        tids = _editable(suite, project, members)
        start, end = suite._clip_span(members[0])
        if operation == 'trim':
            limits = [suite._trim_output_limits(project, c) for c in members]
            lo, hi = max(x[0] for x in limits), min(x[1] for x in limits)
            head = max(lo, min(spec.atSeconds - start, end - start - MIN_CLIP_SECONDS)) if spec.edge == 'start' else 0
            tail = min(hi, max(spec.atSeconds - start, MIN_CLIP_SECONDS)) if spec.edge == 'end' else end - start
            new_start = start + head
        else:
            head = spec.atSeconds - start if spec.edge == 'start' else 0
            tail = spec.atSeconds - start if spec.edge == 'end' else end - start
            new_start = start
        if tail - head < MIN_CLIP_SECONDS:
            raise EditorSuiteError('INVALID_DURATION', 'O par ficaria curto demais.')
        if abs(head) < 1e-6 and abs(tail - (end - start)) < 1e-6:
            return suite._decorate_project(project)
        updates = {}
        for c in members:
            out = _clone(c)
            suite._trim_source_window(out, head, tail)
            out['timelineStart'] = round(new_start, 6)
            if operation == 'ripple_trim':
                asset = suite._asset(project, c['assetId'])
                if out['sourceStart'] < -1e-6 or (not out.get('freeze') and out['sourceEnd'] > float(asset.get('duration') or 0) + 1e-6):
                    raise EditorSuiteError('TRIM_SOURCE_LIMIT', 'O trim ultrapassa o limite da mídia.')
            updates[c['clipId']] = suite._normalize_clip(project, out)
        if operation == 'ripple_trim':
            delta = suite._clip_output_duration(updates[clip_id]) - (end - start)
            tids = suite._edit_track_ids(project, tids, spec.useSyncLock)
            moving_ids = suite._ripple_clip_ids(project, tids, end + min(delta, 0))
            suite._edit_track_ids(project, {str(c.get('trackId') or c['track']) for c in project['clips']
                                          if c['clipId'] in moving_ids}, False)
            # Refuse consuming/splitting another item until a linked plan can
            # preserve its identity. No silent drift or partial commit.
            for c in project['clips']:
                if c['clipId'] in ids or c['clipId'] not in moving_ids:
                    continue
                cs, ce = suite._clip_span(c)
                if cs < end - 1e-6 and ce > end + min(delta, 0) + 1e-6:
                    raise EditorSuiteError('RIPPLE_COLLISION', 'Outro clipe ocupa o trecho afetado pelo par.')
            suite._check_ripple_member_collisions(project, tids, moving_ids, end, delta, skip=ids)
            suite._shift_track(project, '', end, delta, skip=tuple(ids), track_ids=tids, extra_clip_ids=moving_ids)
        project['clips'] = [updates.get(c['clipId'], c) for c in project['clips']]
    elif operation == 'delete':
        _editable(suite, project, members)
        project['clips'] = [c for c in project['clips'] if c['clipId'] not in ids]
    else:
        raise ValueError(operation)
    validate_project(project)
    if not persist:
        return project
    return suite._decorate_project(suite._save_project(project))


def unlink(suite, project, clip_id):
    clip = next((c for c in project['clips'] if c['clipId'] == clip_id), None)
    if not clip:
        raise EditorSuiteError('CLIP_NOT_FOUND', 'Clipe não encontrado.', 404)
    link = clip.get('avLinkId')
    if 'avLinkId' not in clip:
        return suite._decorate_project(project)
    group = [c for c in project['clips'] if 'avLinkId' in c and c.get('avLinkId') == link]
    _editable(suite, project, group)
    before = _clone(project)
    for c in group:
        c.pop('avLinkId', None)
        c.pop('avLinkRole', None)
    return suite._decorate_project(suite._save_project(project, av_unlink_before=before))


def _link_fields(clip):
    return {k: _clone(clip[k]) for k in ('avLinkId', 'avLinkRole') if k in clip}


def capture_unlink_history(project, clip_id):
    """Trusted in-session capture; no restore exception in the public schema."""
    selected = next((c for c in project['clips'] if c['clipId'] == clip_id), None)
    if selected is None:
        raise EditorSuiteError('CLIP_NOT_FOUND', 'Clipe não encontrado.', 404)
    members = [c for c in project['clips'] if 'avLinkId' in selected and 'avLinkId' in c
               and c['avLinkId'] == selected['avLinkId']]
    if len({c['clipId'] for c in members}) != len(members):
        raise EditorSuiteError('INVALID_AV_LINK', 'Identidades de clipes repetidas no vínculo.')
    return {'projectId': project['projectId'], 'sequenceId': project['activeSequenceId'],
            'clips': _clone(members), 'tracks': _clone(project['tracks'])}


def unlink_history_changes(capture, project):
    ids = {c['clipId'] for c in capture['clips']}
    after = {**capture, 'clips': _clone([c for c in project['clips'] if c['clipId'] in ids]),
             'tracks': _clone(project['tracks'])}
    if {c['clipId'] for c in after['clips']} != ids:
        raise EditorSuiteError('HISTORY_CONFLICT', 'Os membros do vínculo mudaram durante a ação.', 409)

    def direction(value, expected):
        prior = {c['clipId']: c for c in expected['clips']}
        return {'projectId': value['projectId'], 'sequenceId': value['sequenceId'],
                'reference': _clone(value),
                'clips': [{'clipId': c['clipId'], 'value': _link_fields(c),
                           'expected': _link_fields(prior[c['clipId']])} for c in value['clips']]}

    return direction(capture, after), direction(after, capture)


def restore_unlink_history(suite, project, change):
    """Restore only captured relation fields; all other edits remain current."""
    if (not isinstance(change, dict) or change.get('projectId') != project['projectId']
            or not isinstance(change.get('clips'), list) or not isinstance(change.get('reference'), dict)):
        raise EditorSuiteError('INVALID_PROJECT', 'Histórico de vínculo inválido.')
    if change.get('sequenceId') != project['activeSequenceId']:
        raise EditorSuiteError('HISTORY_CONFLICT', 'Volte à sequência desta ação antes de desfazer.', 409)
    reference = change['reference']
    if (reference.get('projectId') != project['projectId'] or reference.get('sequenceId') != change['sequenceId']
            or not isinstance(reference.get('clips'), list) or not isinstance(reference.get('tracks'), list)):
        raise EditorSuiteError('INVALID_PROJECT', 'Referência de vínculo inválida.')
    if any(not isinstance(c, dict) or not isinstance(c.get('clipId'), str) for c in reference['clips']):
        raise EditorSuiteError('INVALID_PROJECT', 'Membros inválidos na referência do vínculo.')
    current = {c['clipId']: c for c in project['clips']}
    original = {c['clipId']: c for c in reference['clips']}
    if len(original) != len(reference['clips']):
        raise EditorSuiteError('INVALID_PROJECT', 'Identidades repetidas no histórico de vínculo.')
    seen, members, owned_links = set(), [], set()
    for item in change['clips']:
        if (not isinstance(item, dict) or set(item) != {'clipId', 'value', 'expected'}
                or not isinstance(item['clipId'], str) or item['clipId'] in seen
                or any(not isinstance(item[k], dict) or set(item[k]) - {'avLinkId', 'avLinkRole'}
                       for k in ('value', 'expected'))):
            raise EditorSuiteError('INVALID_PROJECT', 'Campos inválidos no histórico de vínculo.')
        cid = item['clipId']
        if cid not in current:
            raise EditorSuiteError('CLIP_NOT_FOUND', 'Um membro do vínculo não existe mais.', 404)
        if cid not in original or _link_fields(original[cid]) != item['value']:
            raise EditorSuiteError('INVALID_PROJECT', 'O histórico não corresponde à relação capturada.')
        if _link_fields(current[cid]) != item['expected']:
            raise EditorSuiteError('HISTORY_CONFLICT', 'O vínculo mudou depois desta ação.', 409)
        seen.add(cid)
        members.append(current[cid])
        for fields in (item['value'], item['expected']):
            if 'avLinkId' in fields:
                owned_links.add(_link_key(fields['avLinkId']))
    if seen != set(original):
        raise EditorSuiteError('INVALID_PROJECT', 'O histórico omite um membro da relação.')
    if not members:
        return suite._decorate_project(project)
    if any(c['clipId'] not in seen and 'avLinkId' in c and _link_key(c['avLinkId']) in owned_links
           for c in project['clips']):
        raise EditorSuiteError('HISTORY_CONFLICT', 'Outro clipe passou a usar o vínculo desta ação.', 409)
    _editable(suite, project, members)
    baseline = _clone(project)
    baseline['clips'] = [_clone(original[c['clipId']]) if c['clipId'] in seen else c
                         for c in baseline['clips']]
    baseline['tracks'] = _clone(reference['tracks'])
    for item in change['clips']:
        clip = current[item['clipId']]
        for key in ('avLinkId', 'avLinkRole'):
            clip.pop(key, None)
        clip.update(_clone(item['value']))
    return suite._decorate_project(suite._save_project(project, av_unlink_before=baseline))


def copy_at(suite, project, snapshots, at, compositions=None):
    """Preserve the complete snapshots and remap relations in a single save."""
    if not snapshots or not math.isfinite(at) or at < 0:
        raise EditorSuiteError('INVALID_CLIP_COPY', 'Escolha os clipes e um instante válido.')
    if len(project['clips']) + len(snapshots) > MAX_CLIPS:
        raise EditorSuiteError('TOO_MANY_CLIPS', 'Limite de clipes atingido.')
    from .group_composition import capture_copy_compositions
    if compositions is None:
        compositions = capture_copy_compositions(project, snapshots)
    validate_project({**project, 'clips': snapshots, 'compositionGroups':compositions,'sequences': []})
    from .composition_copy import prepare_groups,validate_copies
    composition_copies,owners,first=prepare_groups(suite,project,compositions,snapshots,at)
    from .composition_support import support_records
    support_count=sum(1 for _ in support_records(project))+sum(1 for _ in support_records({'compositionGroups':composition_copies}))
    if len(project['clips'])+len(snapshots)+support_count>MAX_CLIPS:
        raise EditorSuiteError('TOO_MANY_CLIPS','Limite de clipes e contexto de transição atingido.')
    destinations={str(c.get('trackId') or c['track']) for c in snapshots if not c.get('compositionGroupIds')}
    destinations.update(str(g['parent'].get('trackId') or 'video') for g in composition_copies)
    suite._edit_track_ids(project,destinations,False)
    old_ids={}
    links, groups, copies = {}, {}, []
    for original in snapshots:
        c = _clone(original)
        c.update(clipId=uuid.uuid4().hex, createdAt=_now_iso())
        old_ids[c['clipId']]=original['clipId']
        if not c.get('compositionGroupIds'):c['timelineStart']=at+c['timelineStart']-first
        tail_relation(c, original, links)
        if c.get('groupId'):
            c['groupId'] = groups.setdefault(c['groupId'], uuid.uuid4().hex)
        if c.get('compositionGroupIds'):
            owner=owners[c['compositionGroupIds'][-1]]
            c['compositionGroupIds'][-1:] = owner if isinstance(owner,list) else [owner]
        copies.append(suite._normalize_clip(project, c))
    validate_copies(project,composition_copies,copies,old_ids,at-first)
    if composition_copies:
        project.setdefault('compositionGroups', []).extend(composition_copies)
    project['clips'].extend(copies)
    return suite._decorate_project(suite._save_project(project))
