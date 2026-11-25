"""Caption defaults have field-scoped history; clip styles use ordinary snapshots."""
import copy
from .common import EditorSuiteError


def capture_default(project):
    return dict(present='captionStyle' in project,value=copy.deepcopy(project.get('captionStyle')))


def restored_default(project,change):
    if capture_default(project)!=change['expected']:
        raise EditorSuiteError('CAPTION_STYLE_CONFLICT','O estilo padrão mudou depois desta ação; restauração recusada.',409)
    project=copy.deepcopy(project);state=change['restore']
    if state['present']:project['captionStyle']=copy.deepcopy(state['value'])
    else:project.pop('captionStyle',None)
    return project


def restore_default(suite,project_id,revision,change):
    with suite.lock:
        project=suite._load_project(project_id);suite._check_revision(project,revision)
        return suite._save_project(restored_default(project,change))
