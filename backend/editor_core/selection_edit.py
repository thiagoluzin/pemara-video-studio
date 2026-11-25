"""Session selection closure and atomic horizontal group movement, without Qt."""
from __future__ import annotations
import math
import uuid
from .common import EditorSuiteError


def expand_selection(project, ids):
    from .av_links import expand_ids
    by_id = {c['clipId']: c for c in project.get('clips', [])}
    result = list(dict.fromkeys(ids))
    if any(cid not in by_id for cid in result):
        raise EditorSuiteError('CLIP_NOT_FOUND', 'Um dos clipes não existe mais.', 404)
    while True:
        previous = set(result)
        result = expand_ids(project, result)
        groups = {by_id[cid].get('groupId') for cid in result if by_id[cid].get('groupId')}
        result.extend(c['clipId'] for c in project['clips']
                      if c.get('groupId') in groups and c['clipId'] not in result)
        if set(result) == previous:
            return result


def shifted_positions(members, anchor_id, target):
    if not math.isfinite(target):
        raise EditorSuiteError('INVALID_TIME', 'Escolha uma posição válida.')
    anchor = next((c for c in members if c['clipId'] == anchor_id), None)
    if anchor is None:
        raise EditorSuiteError('CLIP_NOT_FOUND', 'O clipe de referência não está na seleção.')
    delta = max(target - anchor['timelineStart'], -min(c['timelineStart'] for c in members))
    positions = {c['clipId']: round(c['timelineStart'] + delta, 6) for c in members}
    return positions, positions[anchor_id]


def prepare_move(suite, project, ids, anchor_id, target, *, include_groups=True):
    from .timeline import _recusa_travado
    from .av_links import expand_ids
    expanded = set(expand_selection(project, ids) if include_groups else expand_ids(project, ids))
    members = [c for c in project['clips'] if c['clipId'] in expanded]
    for c in members:
        _recusa_travado(c)
    suite._edit_member_tracks(project,members)
    positions, actual = shifted_positions(members, anchor_id, target)
    return members, positions, actual


def move(suite, project_id, ids, anchor_id, target, revision):
    with suite.lock:
        project = suite._load_project(project_id)
        suite._check_revision(project, revision)
        members, positions, _ = prepare_move(suite, project, ids, anchor_id, target)
        if all(abs(c['timelineStart'] - positions[c['clipId']]) < 1e-9 for c in members):
            return suite._decorate_project(project)
        for c in members:
            c['timelineStart'] = positions[c['clipId']]
        return suite._decorate_project(suite._save_project(project))


def group(suite, project_id, spec, *, ungroup=False):
    from .timeline import _recusa_travado
    with suite.lock:
        project = suite._load_project(project_id)
        suite._check_revision(project, spec.expectedRevision)
        ids = set(expand_selection(project, spec.clipIds))
        members = [c for c in project['clips'] if c['clipId'] in ids]
        if not ungroup and len(members) < 2:
            raise EditorSuiteError('GROUP_REQUIRES_TWO', 'Selecione ao menos dois clipes.', 422)
        if not members:
            raise EditorSuiteError('CLIP_NOT_FOUND', 'Selecione clipes para desagrupar.')
        for c in members:
            _recusa_travado(c)
        suite._edit_member_tracks(project,members)
        gid = uuid.uuid4().hex
        changed = 0
        for c in members:
            if ungroup:
                if c.pop('groupId', None):
                    changed += 1
            else:
                c['groupId'] = gid
                changed += 1
        saved = suite._save_project(project) if changed else project
        return {'project': suite._decorate_project(saved), 'groupId': '' if ungroup else gid,
                'count': changed, 'ungrouped': changed if ungroup else 0}
