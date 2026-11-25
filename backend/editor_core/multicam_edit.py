"""Validated multicam settings and one atomic relation-aware overwrite batch."""
from __future__ import annotations
import math
import uuid
from .common import EditorSuiteError, _clone, _now_iso
from .source_av import _overwrite


def find_source(project,source_id):
    source=next((s for s in project.get('multicam',[]) if s.get('multicamId')==source_id),None)
    if source is None:raise EditorSuiteError('MULTICAM_NOT_FOUND','Fonte multicam não encontrada.',404)
    return source


def _number(value):
    try:result=float(value)
    except (ValueError,TypeError):raise EditorSuiteError('INVALID_MULTICAM_TIME','Tempo multicam inválido.') from None
    if not math.isfinite(result):raise EditorSuiteError('INVALID_MULTICAM_TIME','O tempo multicam precisa ser finito.')
    return result


def _stream(asset,ordinal,*,silent=True):
    if ordinal==-1 and silent:return -1
    choices=asset.get('audioStreams')
    if (type(ordinal) is not int or ordinal<0 or not asset.get('hasAudio')
            or (ordinal>=len(choices) if isinstance(choices,list) else ordinal!=0)):
        raise EditorSuiteError('INVALID_AUDIO_STREAM','A faixa de áudio escolhida não existe nesta câmera.',422)
    return ordinal


def validated_source(suite,project,value):
    source=_clone(value);angles=source.get('angles')
    if not isinstance(angles,list) or not 2<=len(angles)<=16:
        raise EditorSuiteError('INVALID_MULTICAM','A fonte precisa de dois a dezesseis ângulos.')
    identifiers=set()
    for angle in angles:
        aid=angle.get('angleId')
        if not isinstance(aid,str) or not aid or aid in identifiers:
            raise EditorSuiteError('INVALID_MULTICAM','Identificador de câmera inválido ou duplicado.')
        identifiers.add(aid)
        asset=suite._asset(project,str(angle.get('assetId') or ''))
        if asset.get('kind')!='video':raise EditorSuiteError('INVALID_ASSET_KIND','Multicam requer vídeo.')
        duration=_number(asset.get('duration',0))
        angle['offset']=round(_number(angle.get('offset',0)),6)
        angle['inPoint']=round(_number(angle.get('inPoint',0)),6)
        angle['outPoint']=round(_number(angle.get('outPoint',duration)),6)
        if abs(angle['offset'])>86400 or angle['inPoint']<0 or angle['outPoint']>duration+1e-6 or angle['outPoint']-angle['inPoint']<=.04:
            raise EditorSuiteError('MULTICAM_SOURCE_RANGE','O recorte da câmera precisa caber no vídeo e ter mais de 40 ms.')
        angle['audioStream']=_stream(asset,angle.get('audioStream',0 if asset.get('hasAudio') else -1))
    mode=source.get('audioMode','follow')
    if mode not in ('follow','master','none'):raise EditorSuiteError('INVALID_MULTICAM_AUDIO','Modo de áudio multicam inválido.')
    source['audioMode']=mode
    master=str(source.get('masterAngleId') or '')
    source['masterAngleId']=master;source['masterAudioStream']=source.get('masterAudioStream',0)
    if master and master not in identifiers:raise EditorSuiteError('ANGLE_NOT_FOUND','Câmera mestre não encontrada.',404)
    if mode=='master':
        if not master:raise EditorSuiteError('MULTICAM_MASTER_AUDIO','Escolha uma câmera com áudio para o mestre.')
        angle=next(a for a in angles if a['angleId']==master)
        _stream(suite._asset(project,angle['assetId']),source['masterAudioStream'],silent=False)
    return source


def capture_source(suite,project_id,source_id):
    project=suite._load_project(project_id)
    return {'revision':int(project.get('revision') or 0),'multicamCapture':{'multicamId':source_id,'value':_clone(find_source(project,source_id))}}


def patch_source(suite,project_id,source_id,spec):
    with suite.lock:
        project=_clone(suite._load_project(project_id));suite._check_revision(project,spec.expectedRevision)
        old=find_source(project,source_id);source=_clone(old)
        payload=spec.model_dump(exclude={'expectedRevision','angles'},exclude_none=True)
        source.update(payload)
        angles={a['angleId']:a for a in source['angles']};seen=set()
        for patch in spec.angles or []:
            if patch.angleId not in angles:raise EditorSuiteError('ANGLE_NOT_FOUND','Câmera não encontrada.',404)
            if patch.angleId in seen:raise EditorSuiteError('INVALID_MULTICAM','A câmera aparece duas vezes na alteração.')
            seen.add(patch.angleId)
            angles[patch.angleId].update(patch.model_dump(exclude={'angleId'},exclude_none=True))
        source=validated_source(suite,project,source)
        if source==old:return {'multicam':source,'revision':project['revision']}
        project['multicam'][project['multicam'].index(old)]=source
        saved=suite._save_project(project)
        return {'multicam':_clone(source),'revision':saved['revision']}


def restore_source(suite,project_id,revision,state):
    with suite.lock:
        project=_clone(suite._load_project(project_id));suite._check_revision(project,revision)
        old=find_source(project,str(state.get('multicamId') or ''))
        value=state.get('value')
        if not isinstance(value,dict) or value.get('multicamId')!=old['multicamId']:
            raise EditorSuiteError('INVALID_MULTICAM','Histórico multicam inválido.')
        source=validated_source(suite,project,value)
        project['multicam'][project['multicam'].index(old)]=source
        return suite._decorate_project(suite._save_project(project))


def _range(angle,start,duration,*,master=False):
    first=start-angle['offset']+angle['inPoint'];last=first+duration
    if first<angle['inPoint']-1e-6 or last>angle['outPoint']+1e-6:
        code='MULTICAM_MASTER_RANGE' if master else 'MULTICAM_SOURCE_RANGE'
        raise EditorSuiteError(code,'O trecho não cabe no áudio mestre.' if master else 'O trecho não cabe nesta câmera. Revise offset, início e duração.')
    return round(max(first,angle['inPoint']),6),round(min(last,angle['outPoint']),6)


def apply_cuts(suite,project_id,spec):
    with suite.lock:
        project=_clone(suite._load_project(project_id));suite._check_revision(project,spec.expectedRevision)
        source=validated_source(suite,project,find_source(project,spec.multicamId))
        angles={a['angleId']:a for a in source['angles']}
        cuts=sorted(spec.cuts,key=lambda c:c.start)
        if any(a.start+a.duration>b.start+1e-6 for a,b in zip(cuts,cuts[1:],strict=False)):
            raise EditorSuiteError('MULTICAM_CUT_OVERLAP','Os cortes multicam não podem se sobrepor.')
        tracks={str(t['trackId']):t for t in suite._ensure_tracks(project)}
        video_id=spec.trackId or next((tid for tid,t in tracks.items() if t['kind']=='video'),'video')
        if video_id not in tracks:raise EditorSuiteError('TRACK_NOT_FOUND','Destino de vídeo não encontrado.',404)
        if tracks[video_id]['kind']!='video':raise EditorSuiteError('INVALID_VIDEO_DESTINATION','Escolha uma faixa de vídeo.')
        mode=spec.audioMode or source['audioMode'];members=[]
        timeline_shift=0 if spec.atSeconds is None else spec.atSeconds-cuts[0].start
        for cut in cuts:
            if cut.angleId not in angles:raise EditorSuiteError('ANGLE_NOT_FOUND','Câmera não encontrada.',404)
            angle=angles[cut.angleId];asset=suite._asset(project,angle['assetId'])
            first,last=_range(angle,cut.start,cut.duration)
            stream=(angle['audioStream'] if cut.audioStream is None else _stream(asset,cut.audioStream)) if mode=='follow' else -1
            payload={'clipId':uuid.uuid4().hex,'track':'video','trackId':video_id,'assetId':angle['assetId'],
                'sourceStart':first,'sourceEnd':last,'timelineStart':round(cut.start+timeline_shift,6),'order':0,
                'audioLinked':mode=='follow' and stream>=0,'label':angle.get('name','Multicam'),
                'multicamId':spec.multicamId,'angleId':cut.angleId,'multicamTime':cut.start,'createdAt':_now_iso()}
            if mode=='follow' and stream>=0:payload['audioStream']=stream
            members.append(suite._normalize_clip(project,payload))
        master_clips=[];audio_id=None
        if mode=='master':
            master=angles.get(source['masterAngleId'])
            if master is None:raise EditorSuiteError('MULTICAM_MASTER_AUDIO','Escolha uma câmera mestre.')
            asset=suite._asset(project,master['assetId'])
            ordinal=_stream(asset,source['masterAudioStream'],silent=False)
            audio_id=spec.audioTrackId or next((tid for tid,t in tracks.items() if t['kind']=='voice'),'voice')
            if audio_id not in tracks:raise EditorSuiteError('TRACK_NOT_FOUND','Destino do áudio mestre não encontrado.',404)
            if tracks[audio_id]['kind'] not in ('voice','music','sfx'):
                raise EditorSuiteError('INVALID_AUDIO_DESTINATION','Escolha uma faixa de áudio para o mestre.')
            intervals=[]
            for cut in cuts:
                end=cut.start+cut.duration
                if intervals and cut.start<=intervals[-1][1]+1e-6:intervals[-1][1]=max(intervals[-1][1],end)
                else:intervals.append([cut.start,end])
            for begin,stop in intervals:
                first,last=_range(master,begin,stop-begin,master=True)
                master_clips.append(suite._normalize_clip(project,{'clipId':uuid.uuid4().hex,'track':tracks[audio_id]['kind'],
                    'trackId':audio_id,'assetId':master['assetId'],'mediaComponent':'audio','audioStream':ordinal,
                    'sourceStart':first,'sourceEnd':last,'timelineStart':round(begin+timeline_shift,6),'order':0,
                    'multicamId':spec.multicamId,'angleId':master['angleId'],'multicamRole':'masterAudio',
                    'multicamTime':begin,'label':'Multicam · áudio mestre','createdAt':_now_iso()}))
        originals={c['clipId']:_clone(c) for c in project.get('clips',[])}
        targets={video_id}|({audio_id} if master_clips else set())
        suite._edit_track_ids(project,targets,False)
        # Mutate only this clone. Any late locked A/V partner or failed trim
        # refuses the whole batch without a revision or partial disk write.
        for member in members:_overwrite(suite,project,[member],{video_id})
        for master_clip in master_clips:_overwrite(suite,project,[master_clip],{audio_id})
        project['clips']=[suite._normalize_clip(project,c) if originals.get(c['clipId'])!=c else c for c in project['clips']]
        saved=suite._save_project(project)
        return {'project':suite._decorate_project(saved),'cuts':len(cuts),'audioMode':mode}
