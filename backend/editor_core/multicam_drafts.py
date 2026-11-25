"""Versioned, bounded project-local multicam queue drafts; no timeline writes."""
import math
from .common import EditorSuiteError,_atomic_json,_read_json,_clone

MAX_BYTES=4*1024*1024


def checked(project_id,data):
    if not isinstance(data,dict) or data.get('schemaVersion')!=1 or data.get('projectId')!=project_id:
        raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Rascunho multicam inválido.')
    sessions=data.get('sessions',{})
    if not isinstance(sessions,dict) or len(sessions)>256:raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Rascunho multicam excede o limite.')
    for sid,session in sessions.items():
        if not isinstance(sid,str) or len(sid)>80 or not isinstance(session,dict):raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Fonte do rascunho inválida.')
        cuts=session.get('cuts',[])
        if not isinstance(cuts,list) or len(cuts)>500:raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Fila do rascunho inválida.')
        for cut in cuts:
            if not isinstance(cut,dict) or not isinstance(cut.get('angleId'),str):raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Corte do rascunho inválido.')
            if any(type(cut.get(k)) not in (int,float) or not math.isfinite(cut[k]) for k in ('start','duration')) or cut['start']<0 or cut['duration']<=0:
                raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Tempo do rascunho inválido.')
            if 'audioStream' in cut and (type(cut['audioStream']) is not int or not -1<=cut['audioStream']<=63):raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Áudio do rascunho inválido.')
    return data


def load(suite,project_id):
    with suite.lock:
        suite._load_project(project_id)
        path=suite._project_dir(project_id)/'multicam-draft.json'
        if not path.exists():return {}
        if path.stat().st_size>MAX_BYTES:raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Rascunho multicam grande demais; arquivo conservado.')
        return _clone(checked(project_id,_read_json(path)))


def save(suite,project_id,data):
    import json
    data=checked(project_id,data)
    if len(json.dumps(data,ensure_ascii=False).encode('utf-8'))>MAX_BYTES:
        raise EditorSuiteError('INVALID_MULTICAM_DRAFT','Rascunho multicam grande demais; fila permanece na memória.')
    with suite.lock:
        suite._load_project(project_id)
        _atomic_json(suite._project_dir(project_id)/'multicam-draft.json',data)
