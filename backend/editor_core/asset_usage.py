"""Exact references to media across every sequence; no inference involved."""
from __future__ import annotations

import copy

from .common import EditorSuiteError


def used_asset_ids(project):
    from .composition_support import support_records
    active=str(project.get('activeSequenceId') or '')
    contexts=[project,*[s for s in project.get('sequences') or [] if str(s.get('sequenceId') or '')!=active]]
    return {str(c['assetId']) for context in contexts
            for c in [*(context.get('clips') or []),*[c for _gid,c in support_records(context)]] if c.get('assetId')}


def asset_references(project: dict, asset_id: str) -> list[dict]:
    active = str(project.get('activeSequenceId') or '')
    sequences = [seq for seq in project.get('sequences') or [] if isinstance(seq, dict)]
    names = {str(seq.get('sequenceId') or ''): str(seq.get('name') or 'Sequência sem nome')
             for seq in sequences}
    sources = [(active, project)]
    sources += [(str(seq.get('sequenceId') or ''), seq)
                for seq in sequences if str(seq.get('sequenceId') or '') != active]
    result = []
    from .composition_support import support_records
    for sid, context in sources:
        clips=context.get('clips') or []
        for clip in clips:
            if isinstance(clip, dict) and str(clip.get('assetId') or '') == str(asset_id):
                result.append({'sequenceId': sid, 'sequenceName': names.get(sid, 'Timeline principal'),
                               'clipId': str(clip.get('clipId') or ''),
                               'track': str(clip.get('track') or ''), 'active': sid == active})
        for gid,clip in support_records(context):
            if str(clip.get('assetId') or '')==str(asset_id):
                result.append(dict(sequenceId=sid,sequenceName=names.get(sid,'Timeline principal')+' — contexto de transição',
                    clipId=str(clip.get('clipId') or ''),track=str(clip.get('track') or ''),active=sid==active,
                    compositionGroupId=gid,compositionSupport=True))
    return result


def retire_asset(project: dict, asset_id: str) -> None:
    asset = next((item for item in project.get('assets') or []
                  if str(item.get('assetId') or '') == str(asset_id)), None)
    if asset is None:
        raise EditorSuiteError('ASSET_NOT_FOUND', 'Arquivo não encontrado.', 404)
    retired = [item for item in project.get('retiredAssets') or []
               if isinstance(item, dict) and str(item.get('assetId') or '') != str(asset_id)]
    retired.append(copy.deepcopy(asset))
    project['retiredAssets'] = retired
    project['assets'] = [item for item in project.get('assets') or [] if item.get('assetId') != asset_id]


def restore_retired_asset(project: dict, asset_id: str) -> None:
    if any(str(item.get('assetId') or '') == str(asset_id) for item in project.get('assets') or []):
        return  # Keep the latest registered generation and its metadata.
    asset = next((item for item in project.get('retiredAssets') or []
                  if isinstance(item, dict) and str(item.get('assetId') or '') == str(asset_id)), None)
    if asset is None:
        raise EditorSuiteError('ASSET_NOT_FOUND', 'Arquivo não encontrado no registro de mídia removida.', 404)
    project.setdefault('assets', []).append(copy.deepcopy(asset))
    project['retiredAssets'] = [item for item in project.get('retiredAssets') or []
                              if isinstance(item, dict) and str(item.get('assetId') or '') != str(asset_id)]


def restore_media_dependencies(project: dict, incoming: dict) -> None:
    from .composition_support import support_records
    clips = list(incoming.get('clips') or [])
    clips.extend(c for _gid,c in support_records(incoming))
    state = incoming.get('sequenceState')
    if isinstance(state, dict) and isinstance(state.get('sequences'), list):
        for sequence in state['sequences']:
            if isinstance(sequence, dict) and isinstance(sequence.get('clips'), list):
                clips.extend(sequence['clips'])
                clips.extend(c for _gid,c in support_records(sequence))
    else:
        # Legacy snapshots replace only the active clips; inactive sequences stay.
        clips.extend(c for _gid,c in support_records(project))
        active = str(project.get('activeSequenceId') or '')
        for sequence in project.get('sequences') or []:
            if isinstance(sequence, dict) and str(sequence.get('sequenceId') or '') != active:
                clips.extend(sequence.get('clips') or [])
                clips.extend(c for _gid,c in support_records(sequence))
    wanted = {str(clip.get('assetId')) for clip in clips
              if isinstance(clip, dict) and clip.get('assetId')}
    change = incoming.get('mediaChange')
    if change is not None:
        if (not isinstance(change, dict) or not isinstance(change.get('assetId'), str)
                or not change['assetId'] or type(change.get('present')) is not bool):
            raise EditorSuiteError('INVALID_PROJECT', 'Alteração de biblioteca inválida.', 422)
        aid = change['assetId']
        if change['present']:
            restore_retired_asset(project, aid)
        else:
            if aid in wanted:
                raise EditorSuiteError('ASSET_IN_USE', 'A mídia ainda é necessária pela timeline restaurada.', 409)
            if any(item.get('assetId') == aid for item in project.get('assets') or []):
                retire_asset(project, aid)
    available = {str(item.get('assetId') or '') for item in project.get('assets') or []}
    retired = {str(item.get('assetId') or '') for item in project.get('retiredAssets') or [] if isinstance(item, dict)}
    for aid in sorted((wanted - available) & retired):
        restore_retired_asset(project, aid)
