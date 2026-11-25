"""Typed replay of captured requests, never replay arbitrary methods."""
import threading

from .common import (AssistantCreate, CaptionCreate, EditorSuiteError, PreviewCreate,
                     RenderCreate, VoiceConvert, VoiceCreate, _clone)

TYPED = {'assistant':('start_assistant',AssistantCreate),
         'assistant-autonomous':('start_autonomous',AssistantCreate),
         'render':('start_render',RenderCreate),'preview':('start_preview',PreviewCreate),
         'captions':('start_captions',CaptionCreate),'analysis':('start_captions',CaptionCreate),
         'voice':('start_voice',VoiceCreate),'voice-conversion':('start_voice_conversion',VoiceConvert)}
SUPPORTED = set(TYPED) | {'content-index','auto-reframe','motion-analysis'}
REPLAY_STATES = {'failed','canceled','interrupted'}


def capture(suite, job, project, request, disclosure=None):
    data=dict(retryRequest=_clone(request),retryContext=dict(projectId=project['projectId'],
        revision=project['revision'],sequenceId=project.get('activeSequenceId')))
    if disclosure:data['dataDisclosure']=_clone(disclosure)
    origin=getattr(getattr(suite,'_replay_local',None),'origin',None)
    if origin:data['replayOf']=origin
    return suite._update_job(job['jobId'],**data)


def replay(suite, project_id, job_id):
    with suite.lock:
        original=suite.get_job(job_id)
        if original['projectId']!=project_id:
            raise EditorSuiteError('JOB_PROJECT_MISMATCH','A tarefa pertence a outro projeto.',409)
        if original['status'] not in REPLAY_STATES or original['kind'] not in SUPPORTED or not original.get('retryRequest'):
            raise EditorSuiteError('JOB_NOT_REPLAYABLE','Esta tarefa não tem pedido repetível. Use o painel que a criou.',409)
        # One child per attempt, durable link stored before the child starts.
        existing=next((j for j in suite.job_service.list(project_id,None) if j.get('replayOf')==job_id),None)
        if existing:return existing
        project=suite._load_project(project_id)
        context=original.get('retryContext') or {}
        if context!=dict(projectId=project_id,revision=project['revision'],sequenceId=project.get('activeSequenceId')):
            raise EditorSuiteError('JOB_REPLAY_STALE','O projeto ou a sequência mudou. Revise e envie um novo pedido.',409)
        if not hasattr(suite,'_replay_local'):suite._replay_local=threading.local()
        suite._replay_local.origin=job_id
        try:
            request=_clone(original['retryRequest']);kind=original['kind']
            if kind in TYPED:
                method,schema=TYPED[kind]
                return getattr(suite,method)(project_id,schema.model_validate(request))
            if kind=='content-index':
                return suite.start_content_index(project_id,request['assetIds'],request['options'],request['rebuild'])
            if kind=='motion-analysis':
                return suite.start_motion_analysis(project_id,request['clipId'],request['roi'],**({'anchor':request['anchor']} if 'anchor' in request else {}))
            return suite.start_auto_reframe(project_id,request['clipId'],request['roi'],request['aspect'])
        finally:suite._replay_local.origin=None
