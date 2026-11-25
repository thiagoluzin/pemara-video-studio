"""Measure outside the edit transaction, then commit a guarded effect delta."""
import copy
from pathlib import Path
from .common import EditorSuiteError,ClipPatch
from .color_graph import average_rgb,color_match_gains
from .timeline import _recusa_travado
from engines.media.process import check_cancelled,cancellable_lock


def signatures(suite,project,clips):
    result=[]
    for clip in clips:
        path=suite._asset_local_path(project,str(clip.get('assetId') or ''));stat=path.stat()
        result.append(dict(clipId=clip['clipId'],path=str(path.resolve()),bytes=stat.st_size,mtime=stat.st_mtime_ns))
    return result


def targets(suite,project,target_id,reference_id):
    clips=[]
    for cid in (target_id,reference_id):
        clip=next((c for c in project['clips'] if c['clipId']==cid),None)
        if clip is None:raise EditorSuiteError('CLIP_NOT_FOUND','Clipe de destino ou referência não encontrado.',404)
        if clip['track'] not in ('video','overlay'):raise EditorSuiteError('COLOR_MATCH_REQUIRES_VIDEO','Escolha clipes de vídeo ou imagem.',422)
        clips.append(clip)
    _recusa_travado(clips[0]);suite._edit_track_ids(project,{str(clips[0].get('trackId') or clips[0]['track'])},False)
    return clips


def analyze_reference(suite,project_id,target_id,spec,cancel_event=None):
    with cancellable_lock(suite.lock,cancel_event):
        project=suite._load_project(project_id);suite._check_revision(project,spec.expectedRevision)
        clips=copy.deepcopy(targets(suite,project,target_id,spec.referenceClipId));sources=signatures(suite,project,clips)
        if any(spec.at>=float(c['sourceEnd'])-float(c['sourceStart']) for c in clips):
            raise EditorSuiteError('COLOR_MATCH_SAMPLE_OUTSIDE','O instante de referência ultrapassa um dos recortes.',422)
    colors=[]
    for clip,source in zip(clips,sources,strict=True):
        check_cancelled(cancel_event)
        colors.append(average_rgb(suite.ffmpeg,Path(source['path']),at=float(clip['sourceStart'])+spec.at,cancel_event=cancel_event))
    return dict(projectId=project_id,targetId=target_id,referenceId=spec.referenceClipId,revision=spec.expectedRevision,
                sources=sources,gains=color_match_gains(*colors,forca=spec.strength),targetRgb=list(colors[0]),referenceRgb=list(colors[1]))


def apply_reference(suite,project_id,target_id,spec,analysis,cancel_event=None):
    with cancellable_lock(suite.lock,cancel_event):
        project=suite._load_project(project_id);suite._check_revision(project,spec.expectedRevision)
        if (analysis['projectId'],analysis['targetId'],analysis['referenceId'],analysis['revision'])!=(project_id,target_id,spec.referenceClipId,spec.expectedRevision):
            raise EditorSuiteError('COLOR_MATCH_CONTEXT','A análise é de outro contexto; meça novamente.',409)
        clips=targets(suite,project,target_id,spec.referenceClipId)
        if signatures(suite,project,clips)!=analysis['sources']:raise EditorSuiteError('MEDIA_CHANGED','Uma fonte mudou durante a análise; meça novamente.',409)
        effects=[copy.deepcopy(e) for e in clips[0].get('effects',[]) if e.get('type')!='color_match'];g=analysis['gains']
        effects.append(dict(type='color_match',params=dict(red=g['r'],green=g['g'],blue=g['b']),enabled=True))
        check_cancelled(cancel_event)
        suite._patch_clip_in_project(project,target_id,ClipPatch(expectedRevision=spec.expectedRevision,effects=effects))
        saved=suite._save_project(project)
    return dict(project=suite._decorate_project(saved),gains=g,targetRgb=analysis['targetRgb'],referenceRgb=analysis['referenceRgb'])
