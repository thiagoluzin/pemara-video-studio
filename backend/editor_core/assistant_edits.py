"""Apply reviewed legacy actions through the timeline's ordinary edit rules.

Only the caller persists the loaded project, after every action succeeds.
"""
from .common import (AssistantAction,ClipCreate,ClipPatch,ClipReorder,ClipSplit,
                     ClipTransition,EditorSuiteError,_safe_project_name)
from .timeline import _recusa_travado

FIELDS={
    'rename_project':{'name'},'add_text':{'text','start','duration'},
    'trim_clip':{'clipId','start','end'},'move_clip':{'clipId','start','order'},
    'set_volume':{'clipId','volume'},'delete_clip':{'clipId'},
    'split_clip':{'clipId','atSeconds'},'set_speed':{'clipId','speed'},
    'add_transition':{'clipId','transitionType','transitionDuration'},
    'clear_transition':{'clipId'},'set_effect':{'clipId','effectType','effectValue'},
    'clear_effects':{'clipId'},'reorder_clip':{'clipId','order','start'},
}

def invalid(message):
    raise EditorSuiteError('INVALID_ASSISTANT_ACTION',message,422)

def effective_edit_state(suite,project):
    """Compare the normalized edit result without revision, timestamps or writes."""
    from .common import _clone
    from .sequences import _ensure_sequences,_sync_active_sequence
    from .group_composition import finish_composition_shifts,upgrade_legacy_windows,sequence_dependencies
    from .av_links import validate_project
    state=_clone(project);finish_composition_shifts(state);_ensure_sequences(state)
    suite._ensure_tracks(state);suite._ensure_submixes(state);suite._reflow_video(state)
    _sync_active_sequence(state);upgrade_legacy_windows(state);sequence_dependencies(state);validate_project(state)
    for key in ('revision','updatedAt'):state.pop(key,None)
    return state

def trim_source_window(suite,project,clip,action):
    from .av_links import relation
    from .common import _clone
    from .temporal_map import ClipTimeMap
    if clip.get('freeze'):
        invalid('Use a duração do quadro congelado; o recorte de fonte não tem uma borda temporal única.')
    start=action.get('start',clip['sourceStart']);end=action.get('end',clip['sourceEnd'])
    if not 0<=start<end or end>suite._clip_source_limit(project,clip)+1e-6:
        invalid('O recorte proposto ultrapassa os limites da mídia.')
    mapping=ClipTimeMap.from_clip(clip)
    head=mapping.output_at(end if mapping.reverse else start,handles=True)
    tail=mapping.output_at(start if mapping.reverse else end,handles=True)
    members=relation(project,clip['clipId'])
    suite._edit_track_ids(project,{str(c.get('trackId') or c['track']) for c in members},False)
    updates={}
    for member in members:
        _recusa_travado(member)
        if end>suite._clip_source_limit(project,member)+1e-6:
            invalid('O recorte ultrapassa o limite de um membro do par.')
        out=_clone(member);suite._trim_source_window(out,head,tail)
        updates[member['clipId']]=suite._normalize_clip(project,out)
    project['clips']=[updates.get(c['clipId'],c) for c in project['clips']]

def apply_actions_in_project(suite,project,actions):
    from .common import ASSISTANT_EFFECTS,ASSISTANT_TRANSITIONS
    revision=project['revision']
    for raw in actions:
        action=AssistantAction.model_validate(raw).model_dump(exclude_none=True)
        kind=action.pop('type')
        if set(action)-FIELDS[kind]:invalid('A ação contém campos que não pertencem a ela. Gere outra proposta.')
        if kind=='rename_project':
            if not str(action.get('name') or '').strip():invalid('Informe o novo nome do projeto.')
            project['name']=_safe_project_name(action['name']);continue
        if kind=='add_text':
            text=str(action.get('text') or '').strip()
            if not text:invalid('O texto proposto está vazio.')
            start=action.get('start',0.0);duration=action.get('duration',3.0)
            if suite._duplica_legenda_asr(project,text,start,duration):
                invalid('O texto já existe como legenda nesse trecho. Gere outra proposta.')
            clip=suite._prepare_added_clip(project,ClipCreate(expectedRevision=revision,track='text',text=text,timelineStart=start,duration=duration))
            project['clips'].append(clip);continue
        clip_id=action.get('clipId')
        clip=next((c for c in project['clips'] if c['clipId']==clip_id),None)
        if clip is None:raise EditorSuiteError('CLIP_NOT_FOUND','Um clipe da proposta não existe mais. Gere outra proposta.',404)
        _recusa_travado(clip)
        suite._edit_track_ids(project,{str(clip.get('trackId') or clip['track'])},False)
        if kind=='delete_clip':suite._delete_clip_in_project(project,clip_id);continue
        if kind=='split_clip':
            offset=action.get('atSeconds',suite._clip_output_duration(clip)/2)
            suite._split_clip_in_project(project,clip_id,ClipSplit(expectedRevision=revision,atSeconds=clip['timelineStart']+offset));continue
        patch={};expected={}
        if kind=='trim_clip':
            if clip['track'] in ('text','caption'):invalid('Apare texto pela duração; esta ação exige mídia.')
            if not any(key in action for key in ('start','end')):invalid('O corte não informa entrada nem saída.')
            trim_source_window(suite,project,clip,action);continue
        elif kind in ('move_clip','reorder_clip'):
            if clip['track']=='video':
                if 'order' not in action or 'start' in action:invalid('Para reordenar vídeo, informe somente a ordem de destino.')
                tid=str(clip.get('trackId') or clip['track'])
                others=sorted((c for c in project['clips'] if c['track']=='video' and str(c.get('trackId') or c['track'])==tid and c['clipId']!=clip_id),key=lambda c:(c['timelineStart'],c['order']))
                if action['order']>len(others):invalid('A ordem proposta está fora da faixa de vídeo.')
                others.insert(action['order'],clip)
                suite._reorder_clips_in_project(project,ClipReorder(expectedRevision=revision,track='video',clipIds=[c['clipId'] for c in others]));continue
            if 'start' not in action or 'order' in action:invalid('Para mover esta faixa, informe somente o tempo de destino.')
            patch={'timelineStart':action['start']};expected=dict(patch)
        elif kind in ('set_volume','set_speed'):
            field='volume' if kind=='set_volume' else 'speed'
            if field not in action:invalid(f'A ação não informa {field}.')
            if kind=='set_speed' and clip['track'] in ('text','caption'):invalid('A velocidade exige um clipe de mídia.')
            patch={field:action[field]};expected=dict(patch)
        elif kind=='add_transition':
            if clip['track']!='video':invalid('A transição exige uma faixa de vídeo.')
            transition=action.get('transitionType','fade');duration=action.get('transitionDuration',.6)
            if transition not in ASSISTANT_TRANSITIONS:invalid('O tipo de transição não é suportado.')
            patch={'transitionIn':ClipTransition(type=transition,duration=duration)}
        elif kind=='clear_transition':patch={'clearTransition':True}
        elif kind=='set_effect':
            effect=action.get('effectType')
            if effect not in ASSISTANT_EFFECTS or 'effectValue' not in action:invalid('Informe um efeito suportado e seu valor.')
            patch={'effects':[e for e in (clip.get('effects') or []) if e['type']!=effect]+[dict(type=effect,value=action['effectValue'])]}
        elif kind=='clear_effects':patch={'clearEffects':True}
        suite._patch_clip_in_project(project,clip_id,ClipPatch(expectedRevision=revision,**patch))
        actual=next(c for c in project['clips'] if c['clipId']==clip_id)
        if any(abs(float(actual[key])-value)>1e-6 for key,value in expected.items()):
            invalid('O valor proposto ultrapassa os limites do clipe. Gere outra proposta.')
        if kind=='set_effect' and not any(e['type']==effect and abs(e['value']-action['effectValue'])<1e-6 for e in actual['effects']):
            invalid('O valor do efeito ultrapassa os limites permitidos.')
    return project
