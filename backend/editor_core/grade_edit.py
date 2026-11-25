"""Field-scoped global grade history, preserving independent edits."""
import copy
from .grade_graph import normalize_grade


def capture_grade(project):
    return copy.deepcopy(normalize_grade(project.get('grade')))


def grade_changes(before,after):
    return {key:dict(expected=copy.deepcopy(after.get(key)),restore=copy.deepcopy(before.get(key)))
            for key in before.keys()|after.keys() if before.get(key)!=after.get(key)}


def inverse_changes(changes):
    return {key:dict(expected=copy.deepcopy(row['restore']),restore=copy.deepcopy(row['expected'])) for key,row in changes.items()}


def merge_grade_changes(older,newer):
    merged=copy.deepcopy(older)
    for key,row in newer.items():
        if key in merged:
            if merged[key]['expected']!=row['restore']:return None
            merged[key]['expected']=copy.deepcopy(row['expected'])
        else:merged[key]=copy.deepcopy(row)
    return {k:v for k,v in merged.items() if v['expected']!=v['restore']}


def restored_grade(project,changes):
    """Validate all touched values before returning a pure restored grade."""
    from .common import EditorSuiteError
    current=capture_grade(project)
    if any(current.get(key)!=row['expected'] for key,row in changes.items()):
        raise EditorSuiteError('GRADE_CONFLICT','A correção de cor mudou depois desta ação; restauração recusada.',409)
    for key,row in changes.items():
        if row['restore'] is None:current.pop(key,None)
        else:current[key]=copy.deepcopy(row['restore'])
    return normalize_grade(current)


def restore_grade(suite,project_id,revision,changes):
    with suite.lock:
        project=suite._load_project(project_id);suite._check_revision(project,revision)
        project['grade']=restored_grade(project,changes)
        return suite._save_project(project)
