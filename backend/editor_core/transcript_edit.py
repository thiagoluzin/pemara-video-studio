"""Reviewed source transcripts: bound word edits and explicit sequence placement."""
import copy
import hashlib
import json
import math
import uuid
from pathlib import Path

from .audio_streams import media_source_key
from .common import EditorSuiteError, MAX_TRACKS, _track_payload


def publish_analysis(suite,job_id,project_id,spec,snapshot,analysis,model_path):
    """Unrelated timeline edits are allowed; source/human corrections are authoritative."""
    from .captions import _CaptionCanceled
    from .common import _atomic_json, _now_iso
    with suite.lock,suite.job_service.lock:
        if suite.job_service.is_canceled(job_id):raise _CaptionCanceled()
        current=suite._load_project(project_id);asset=None
        if spec.get('source')=='asset':
            original=suite._asset(snapshot,spec['assetId']);asset=suite._asset(current,spec['assetId'])
            if (media_source_key(original)!=media_source_key(asset)
                    or original.get('audioStream',0)!=asset.get('audioStream',0)):
                raise EditorSuiteError('TRANSCRIPT_SOURCE_CHANGED','A fonte ou faixa de áudio mudou. Transcreva novamente.',409)
            if original.get('transcript')!=asset.get('transcript'):
                raise EditorSuiteError('TRANSCRIPT_CHANGED','Uma revisão da transcrição foi salva durante a análise; ela foi preservada.',409)
            if spec.get('_assetSignature') is not None:
                from .program_audio import asset_signature
                if tuple(spec['_assetSignature'])!=asset_signature(suite,current,spec['assetId']):
                    raise EditorSuiteError('TRANSCRIPT_SOURCE_CHANGED','O arquivo de áudio mudou durante a análise.',409)
            analysis.update(sourceMediaKey=media_source_key(asset),sourceAudioStream=asset.get('audioStream',0))
        else:
            from .sequence_transcript import publish
            publish(suite,current,snapshot,spec,analysis,model_path)
        folder=suite._project_dir(project_id)/'analysis';folder.mkdir(exist_ok=True);target=folder/f'{job_id}.json'
        if target.exists():raise EditorSuiteError('ANALYSIS_ALREADY_PUBLISHED','Esta análise já foi publicada.',409)
        _atomic_json(target,analysis)
        try:
            if asset is not None:
                asset['transcript']=dict(language=analysis.get('language') or '',engine='faster-whisper',
                    model=Path(model_path).name,segments=suite.normalize_transcript(analysis['segments']),createdAt=_now_iso())
            suite._save_project(current)
            suite._update_job(job_id,status='completed',progress=100,
                message='Análise pronta. A timeline não foi alterada.',result={'analysis':analysis})
        except BaseException:
            target.unlink(missing_ok=True)
            raise


def capture(suite, project_id, asset_id):
    with suite.lock:
        p=suite._load_project(project_id);a=suite._asset(p,asset_id)
        transcript=suite.get_transcript(project_id,asset_id)
        if not transcript['segments']:
            raise EditorSuiteError('TRANSCRIPT_EMPTY','Carregue uma transcrição salva antes de revisar.',409)
        digest=hashlib.sha256(json.dumps(transcript,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return dict(projectId=project_id,assetId=asset_id,source='asset',duration=float(a['duration']),revision=p['revision'],
                    sequenceId=p.get('activeSequenceId'),sourceKey=media_source_key(a),
                    digest=digest,transcript=transcript)


def checked(suite,context):
    if context.get('source')=='project':
        from .sequence_transcript import capture as capture_program
        current=capture_program(suite,context['projectId'])
    else:current=capture(suite,context['projectId'],context['assetId'])
    if any(current[k]!=context[k] for k in ('revision','sequenceId','sourceKey','digest')):
        raise EditorSuiteError('TRANSCRIPT_CONTEXT_CHANGED','O projeto ou a transcrição mudou. Carregue a versão salva e revise novamente.',409)
    return suite._load_project(context['projectId'])


def restore(suite,project_id,revision,change):
    with suite.lock:
        p=suite._load_project(project_id);suite._check_revision(p,revision)
        if change.get('source')=='project':
            from .sequence_transcript import history_target
            asset=history_target(suite,p,change)
        else:
            asset=suite._asset(p,change['assetId'])
            if media_source_key(asset)!=change['sourceKey']:
                raise EditorSuiteError('TRANSCRIPT_HISTORY_CONFLICT','A fonte da transcrição mudou.',409)
        if asset.get('transcript')!=change['expected']:
            raise EditorSuiteError('TRANSCRIPT_HISTORY_CONFLICT','A fonte ou transcrição mudou; restauração recusada.',409)
        asset['transcript']=copy.deepcopy(change['restore'])
        return suite._save_project(p)


def edit_word(suite,context,segment_index,word_index,text,start,end):
    from copilot.task_groups import get_history
    with suite.lock:
        p=checked(suite,context)
        if context.get('source')=='project':
            from .sequence_transcript import container
            asset=container(p,context['sequenceId'])
        else:asset=suite._asset(p,context['assetId'])
        text=' '.join(str(text).split())
        if not text or len(text)>200 or not all(math.isfinite(n) for n in (start,end)) or not 0<=start<end<=context['duration']:
            raise EditorSuiteError('TRANSCRIPT_WORD_INVALID','Use texto e tempos válidos dentro da duração da fonte.',422)
        rows=copy.deepcopy(context['transcript']['segments'])
        if not 0<=segment_index<len(rows) or not 0<=word_index<len(rows[segment_index]['words']):
            raise EditorSuiteError('TRANSCRIPT_WORD_INVALID','Escolha uma palavra existente.',422)
        segment=rows[segment_index];words=segment['words']
        if (word_index and start<words[word_index-1]['end']) or (word_index+1<len(words) and end>words[word_index+1]['start']):
            raise EditorSuiteError('TRANSCRIPT_WORD_ORDER','A palavra não pode invadir os tempos das palavras vizinhas.',422)
        words[word_index].update(text=text,start=round(start,3),end=round(end,3))
        if words[word_index]['end']-words[word_index]['start'] < .01-1e-12:
            raise EditorSuiteError('TRANSCRIPT_WORD_INVALID','A duração mínima de uma palavra revisada é de 10 milissegundos.',422)
        segment.update(text=' '.join(w['text'] for w in words),start=min(segment['start'],words[0]['start']),end=max(segment['end'],words[-1]['end']))
        old=copy.deepcopy(asset.get('transcript'));history=get_history(suite)
        before=dict(revision=p['revision'],transcriptCapture=dict(assetId=context['assetId'],source=context.get('source','asset'),
            sequenceId=context['sequenceId'],sourceKey=context['sourceKey'],value=old))
        if context.get('source')=='project':
            from .common import _now_iso
            asset['transcript']={k:copy.deepcopy(v) for k,v in context['transcript'].items() if k!='assetId'}
            asset['transcript'].update(segments=suite.normalize_transcript(rows),createdAt=_now_iso())
            suite._save_project(p);result=copy.deepcopy(asset)
        else:result=suite.save_transcript(context['projectId'],context['assetId'],p['revision'],{**context['transcript'],'segments':rows})
        history.commit(suite,context['projectId'],'Corrigir palavra da transcrição',before)
        return result


def caption_lane(p):
    lanes=[t for t in p['tracks'] if t['kind']=='caption']
    if lanes:
        lane=next((t for t in lanes if not t.get('locked')),None)
        if lane is None:raise EditorSuiteError('TRACK_LOCKED','Destrave uma faixa de legenda antes de aplicar.',409)
    else:
        if len(p['tracks'])>=MAX_TRACKS:raise EditorSuiteError('TOO_MANY_TRACKS','Limite de faixas atingido.',422)
        lane=_track_payload('caption',len(p['tracks']))
        if any(t['trackId']==lane['trackId'] for t in p['tracks']):lane['trackId']='caption-'+uuid.uuid4().hex
        p['tracks'].append(lane)
    return lane


def apply(suite,context,offset,granularity):
    from .captions import caption_clip_specs
    from copilot.task_groups import get_history
    if not math.isfinite(offset) or offset<0 or granularity not in ('segment','word'):
        raise EditorSuiteError('TRANSCRIPT_PLACEMENT_INVALID','Informe início não negativo e quebra por frases ou palavras.',422)
    with suite.lock:
        p=checked(suite,context);history=get_history(suite);before=history.capture(suite,context['projectId'])
        lane=caption_lane(p)
        transcript=context['transcript']
        payloads=caption_clip_specs(transcript['segments'],source_offset=offset,granularity=granularity,
            label='Transcrição revisada',language=transcript['language'],source=context.get('source','asset'),asset_id=context['assetId'],
            generated_by='reviewed_transcript',minimum_duration=.01,base_order=sum(c['track']=='caption' for c in p['clips']),style=p.get('captionStyle'))
        if context.get('source')=='project':
            from .sequence_transcript import place_payloads
            place_payloads(p,payloads)
        if not payloads:raise EditorSuiteError('TRANSCRIPT_EMPTY','A transcrição não contém trechos aplicáveis.',422)
        for payload in payloads:
            payload['trackId']=lane['trackId'];p['clips'].append(suite._normalize_clip(p,payload))
        saved=suite._save_project(p);history.commit(suite,context['projectId'],'Aplicar transcrição revisada',before)
        return dict(captionClipIds=[p['clipId'] for p in payloads],revision=saved['revision'])


def extract_program(suite,context,start,end):
    from .program_splice import extract
    from copilot.task_groups import get_history
    if context.get('source')!='project':
        raise EditorSuiteError('TRANSCRIPT_SOURCE_INVALID','Escolha uma transcrição da sequência.',422)
    with suite.lock:
        project=checked(suite,context)
        result=extract(suite,project,float(start),float(end))
        history=get_history(suite);before=history.capture(suite,context['projectId'])
        from .edit_publication import atomic_publication
        with atomic_publication(suite,context['projectId']) as transaction:
            transaction['project']=result
            saved=suite._save_project(result)
            history.commit(suite,context['projectId'],'Excluir frase do Programa',before)
        return saved
