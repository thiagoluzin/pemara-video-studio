"""Editable effect instances and ordering shared by presets and controllers."""
from __future__ import annotations
import copy
import uuid
from .effects_registry import EFFECTS

def editable_effects(raw, owner):
    """Repair legacy missing/duplicate IDs in a copy, without writing on read."""
    result=[];used=set()
    for index,item in enumerate(raw or []):
        if not isinstance(item,dict):continue
        entry=copy.deepcopy(item);identity=str(entry.get('id') or '')[:80]
        if not identity or identity in used:
            identity='legacy_'+uuid.uuid5(uuid.NAMESPACE_URL,f'{owner}:{index}:{identity}:{entry.get("type")}').hex
        entry['id']=identity;used.add(identity);result.append(entry)
    return result

def instantiate_effects(raw):
    """Every preset application owns new IDs and independent parameter objects."""
    result=copy.deepcopy(list(raw or []))
    for entry in result:entry['id']=uuid.uuid4().hex[:12]
    return result

def validate_effect_order(effects):
    for index,entry in enumerate(effects):
        effect=EFFECTS.get(str(entry.get('type') or ''))
        if effect is not None and effect.estrutural and index!=len(effects)-1:
            raise ValueError(f"'{effect.label}' muda a contagem de quadros: tem de ser o ultimo efeito da pilha.")


def master_effect_state(project, asset_id):
    asset=next((a for a in project.get('assets',[]) if a.get('assetId')==asset_id),None)
    if asset is None:raise ValueError('Mídia do efeito mestre não encontrada.')
    return {'present':'masterEffects' in asset,'effects':copy.deepcopy(asset.get('masterEffects') or [])}

def restore_master_effects(suite, project_id, revision, change):
    from .common import EditorSuiteError
    with suite.lock:
        project=suite._load_project(project_id);suite._check_revision(project,revision)
        asset_id=change['assetId'];actual=master_effect_state(project,asset_id)
        if actual!=change['expected']:
            raise EditorSuiteError('MASTER_EFFECTS_CONFLICT','Os efeitos do mestre mudaram depois desta ação; restauração recusada.',409)
        asset=suite._asset(project,asset_id);target=change['restore']
        if target['present']:asset['masterEffects']=copy.deepcopy(target['effects'])
        else:asset.pop('masterEffects',None)
        return suite._save_project(project)
