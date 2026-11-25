"""Recuperação explícita de um projeto ilegível, mantendo seu original."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import uuid

from .common import (EditorSuiteError, ProjectCreate, SCHEMA_VERSION,
    _atomic_json, _clone, _discard_temp, _now_iso, _replace_com_espera, _safe_id)
from .sequences import _ensure_sequences
from .timeline import MAX_CLIPS


def validate_project_schema(data: dict) -> None:
    version = data.get('schemaVersion', 1)
    if type(version) is not int or version != SCHEMA_VERSION:
        raise EditorSuiteError('PROJECT_VERSION_UNSUPPORTED',
            'Esta versão de projeto não é suportada. Abra em uma versão compatível do editor. O original foi mantido.', 422)


def validate_project_format(settings: dict, name: str) -> None:
    for key in ('width', 'height', 'fps'):
        value = settings.get(key)
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
            raise ValueError('Formato inválido')
    ProjectCreate(name=name, width=settings['width'], height=settings['height'], fps=settings['fps'])


def validate_project_structure(data: dict) -> None:
    """Reject malformed stored structure before legacy defaults can replace it.

    Absent sequences/settings in the old flat format remain supported. Present
    containers and identities must be valid; a normalizer cannot infer which
    damaged sequence the user intended to keep.
    """
    def invalid(detail):
        raise EditorSuiteError('CORRUPT_STATE',
            f'Estrutura do projeto inválida ({detail}). O arquivo original foi mantido.',422)
    if type(data.get('revision')) is not int or data['revision']<1:invalid('revisão')
    for key in ('clips','assets'):
        if not isinstance(data.get(key),list) or any(not isinstance(v,dict) for v in data[key]):invalid(key)
    for key in ('tracks','sequences','compositionGroups'):
        if key in data and (not isinstance(data[key],list) or any(not isinstance(v,dict) for v in data[key])):invalid(key)
    sequences=data.get('sequences') or []
    ids=[]
    for sequence in sequences:
        sid=sequence.get('sequenceId')
        if not isinstance(sid,str) or not sid.strip() or sid in ids:invalid('identidade da sequência')
        ids.append(sid)
        for key in ('clips','tracks','compositionGroups'):
            if key in sequence and (not isinstance(sequence[key],list) or any(not isinstance(v,dict) for v in sequence[key])):invalid(f'{key} da sequência')
        if 'settings' in sequence:
            settings=sequence['settings']
            if not isinstance(settings,dict):invalid('formato da sequência')
            if settings:
                try:validate_project_format(settings,str(sequence.get('name') or sid))
                except (ValueError,TypeError,KeyError):invalid('formato da sequência')
    if sequences and 'activeSequenceId' in data and data['activeSequenceId'] not in ids:invalid('sequência ativa')


def validate_snapshot(suite, pid: str, data: dict) -> dict:
    """Valida cópia em memória; nenhum normalizador escreve no arquivo."""
    if not isinstance(data, dict) or data.get('projectId') != pid:
        raise ValueError('Identidade do projeto inválida')
    if type(data.get('revision')) is not int or data['revision'] < 1:
        raise ValueError('Revisão inválida')
    validate_project_schema(data)
    validate_project_structure(data)
    for key in ('clips','assets'):
        if not isinstance(data.get(key),list) or any(not isinstance(v,dict) for v in data[key]):
            raise ValueError(f'{key} inválido')
    for key in ('tracks','sequences','exports','compositionGroups'):
        if key in data and (not isinstance(data[key],list) or any(not isinstance(v,dict) for v in data[key])):
            raise ValueError(f'{key} inválido')
    settings = data.get('settings')
    if not isinstance(settings,dict):
        raise ValueError('Configuração inválida')
    validate_project_format(settings, str(data.get('name') or pid))
    project_dir = suite._project_dir(pid)
    asset_ids = set()
    for asset in data['assets']:
        aid = _safe_id(str(asset.get('assetId') or ''),'Arquivo')
        if aid in asset_ids: raise ValueError('Arquivo duplicado')
        asset_ids.add(aid)
        relative = asset.get('relativePath')
        if not isinstance(relative,str) or not relative or Path(relative).is_absolute():
            raise ValueError('Caminho de mídia inválido')
        if not (project_dir/relative).resolve().is_relative_to(project_dir):
            raise ValueError('Mídia fora do projeto')
    probe = _clone(data)
    if probe.get('sequences') and probe.get('activeSequenceId') not in [s.get('sequenceId') for s in probe['sequences']]:
        raise ValueError('Sequência ativa inválida')
    _ensure_sequences(probe)
    ids = [s.get('sequenceId') for s in probe['sequences']]
    if not all(ids) or len(ids) != len(set(ids)) or probe['activeSequenceId'] not in ids:
        raise ValueError('Sequências inválidas')
    for sequence in [{'sequenceId':probe['activeSequenceId'],'clips':probe['clips'],
            'tracks':probe.get('tracks')}, *probe['sequences']]:
        clips = sequence.get('clips')
        if not isinstance(clips,list) or len(clips) > MAX_CLIPS or any(not isinstance(c,dict) for c in clips):
            raise ValueError('Clipes inválidos')
        tracks = sequence.get('tracks')
        if tracks is not None and (not isinstance(tracks,list) or any(not isinstance(t,dict) for t in tracks)):
            raise ValueError('Faixas inválidas')
        clip_ids = set()
        context = {**probe,'activeSequenceId':sequence['sequenceId'],
            'tracks':sequence.get('tracks') or probe.get('tracks')}
        suite._ensure_tracks(context)
        for clip in clips:
            cid = _safe_id(str(clip.get('clipId') or ''),'Clipe')
            if cid in clip_ids: raise ValueError('Clipe duplicado')
            clip_ids.add(cid)
            for key in ('duration','timelineStart','sourceStart','sourceEnd','speed'):
                if key in clip and (isinstance(clip[key],bool) or not isinstance(clip[key],(float,int))
                        or not math.isfinite(clip[key]) or clip[key] < 0):
                    raise ValueError('Tempo de clipe inválido')
            suite._normalize_clip(context,_clone(clip))
    from .group_composition import sequence_dependencies
    sequence_dependencies(probe)
    suite._decorate_project(_clone(probe))
    return _clone(data)


def _read_current(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _describe(suite,pid):
    path = suite._project_path(pid)
    if not path.parent.is_dir():
        raise EditorSuiteError('NOT_FOUND','Projeto não encontrado.',404)
    current = _read_current(path)
    try:
        if current is not None:
            validate_snapshot(suite,pid,json.loads(current))
            return {},None,current
    except (ValueError,TypeError,KeyError,AttributeError,EditorSuiteError):
        pass
    versions = [(int(m[1]),p) for p in suite._history_dir(pid).glob('r*.json')
        if (m := re.fullmatch(r'r(\d+)\.json',p.name))]
    for revision,history in sorted(versions,reverse=True):
        try:
            content = history.read_bytes()
            data = validate_snapshot(suite,pid,json.loads(content))
            if data['revision'] != revision: continue
        except (OSError,ValueError,TypeError,KeyError,AttributeError,EditorSuiteError):
            continue
        token = hashlib.sha256(json.dumps([hashlib.sha256(current).hexdigest() if current is not None else None,
            history.name,hashlib.sha256(content).hexdigest()]).encode()).hexdigest()
        return {'projectId':pid,'available':True,'name':str(data.get('name') or pid),
            'revision':data['revision'],'savedAt':str(data.get('updatedAt') or ''),
            'clipCount':len(data['clips']),'token':token},data,current
    return {'projectId':pid,'available':False,'name':pid,
        'message':'Não há versão válida no histórico. O arquivo original foi mantido.'},None,current


def describe_recovery(suite,pid):
    with suite.lock:
        return _describe(suite,pid)[0]


def _preserve_original(directory: Path,content: bytes, *, prefix: str = 'project-damaged') -> str:
    folder = directory/'recovery'
    folder.mkdir(exist_ok=True)
    target = folder/f'{prefix}-{uuid.uuid4().hex}.json'
    temp = target.with_name('.'+target.name+'.tmp')
    try:
        with temp.open('xb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        _replace_com_espera(temp,target)
    finally:
        _discard_temp(temp)
    return target.relative_to(directory).as_posix()


def restore_recovery(suite,pid,expected_token):
    with suite.lock:
        info,snapshot,current = _describe(suite,pid)
        if not info or not info.get('available'):
            raise EditorSuiteError('RECOVERY_NOT_AVAILABLE','Não há versão válida para restaurar.',409)
        if not expected_token or expected_token != info['token']:
            raise EditorSuiteError('RECOVERY_CHANGED','O projeto ou a versão salva mudou. Abra a recuperação novamente.',409)
        suite._check_project_lock(pid)
        path = suite._project_path(pid)
        preserved = _preserve_original(path.parent,current) if current is not None else ''
        if _read_current(path) != current or _describe(suite,pid)[0].get('token') != expected_token:
            raise EditorSuiteError('RECOVERY_CHANGED','O projeto mudou. O original foi preservado; abra novamente.',409)
        revisions = [int(m[1]) for p in suite._history_dir(pid).glob('r*.json')
            if (m := re.fullmatch(r'r(\d+)\.json',p.name))]
        snapshot['revision'] = max(revisions+[snapshot['revision']])+1
        snapshot['updatedAt'] = _now_iso()
        _atomic_json(path,snapshot)
        suite._record_history(snapshot)
        history = getattr(suite,'task_history',None)
        if callable(getattr(history,'clear_project',None)):
            history.clear_project(pid)
        return {'project':suite._decorate_project(_clone(snapshot)),
            'preservedRelativePath':preserved,'restoredRevision':info['revision']}
