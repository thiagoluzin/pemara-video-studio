"""Publish one validated voice result with a truthful cancellation boundary."""
import math
import os
import shutil
import uuid

from .common import EditorSuiteError,TERMINAL_JOB_STATES,_clone,_float,_now_iso,_sha256_file


def publish_voice(suite,jid,pid,spec,source,probe):
    duration=float(probe.get('duration') or 0)
    if not probe.get('hasAudio') or not math.isfinite(duration) or duration<=0:
        raise EditorSuiteError('VOICE_OUTPUT_INVALID','O resultado não contém áudio com duração válida.',422)
    # Lock order matches the core job launch/replay paths. Cancellation either
    # precedes publication or observes the completed asset; never half a commit.
    with suite.lock,suite.job_service.lock:
        job=suite.get_job(jid)
        if job['status'] in TERMINAL_JOB_STATES:return None
        if suite.job_service._closing or suite.job_service.is_canceled(jid):
            suite._update_job(jid,status='canceled',progress=100,message='Narração cancelada antes da publicação.')
            return None
        project=suite._load_project(pid)
        if spec.get('addToTimeline') and (
                project['revision']!=spec['expectedRevision'] or
                project.get('activeSequenceId')!=spec.get('sourceSequenceId')):
            raise EditorSuiteError('VOICE_PUBLICATION_STALE','O projeto mudou durante a síntese. Confira a sequência e gere um novo pedido.',409)
        directory=suite._project_dir(pid)
        aid=uuid.uuid4().hex;target=directory/'media'/f'{aid}_narracao.wav'
        created=False;committed=False
        try:
            with target.open('xb') as output:
                created=True
                with source.open('rb') as audio:shutil.copyfileobj(audio,output)
                output.flush();os.fsync(output.fileno())
            if target.stat().st_size<=44:
                raise EditorSuiteError('VOICE_OUTPUT_INVALID','O arquivo de voz está vazio ou incompleto.',422)
            mode='preview' if spec.get('mode')=='preview' else 'final'
            provenance=_clone(spec.get('voiceProvenance') or {})
            provenance.update(outputSha256=_sha256_file(target),outputBytes=target.stat().st_size,
                              outputDurationSeconds=duration)
            asset=dict(assetId=aid,name='Previa de voz IA.wav' if mode=='preview' else 'Narracao IA.wav',
                kind='audio',relativePath=target.relative_to(directory).as_posix(),mediaType='audio/wav',
                size=target.stat().st_size,duration=duration,width=0,height=0,hasAudio=True,
                audioCodec=probe.get('audioCodec',''),audioStreams=_clone(probe.get('audioStreams') or []),
                createdAt=_now_iso(),source=f"tts:{spec['engine']}",provenance=provenance)
            project.setdefault('assets',[]).append(asset)
            if spec.get('addToTimeline'):
                clip=suite._normalize_clip(project,dict(clipId=uuid.uuid4().hex,assetId=aid,track='voice',
                    timelineStart=_float(spec.get('timelineStart'),0),sourceStart=0,sourceEnd=duration,
                    duration=duration,volume=1,muted=False,order=len([c for c in project.get('clips',[]) if c.get('track')=='voice']),
                    label='Narracao IA',createdAt=_now_iso()))
                project.setdefault('clips',[]).append(clip)
            saved=suite._save_project(project);committed=True
            decorated=suite._decorate_project(saved)
            output_asset=next(a for a in decorated['assets'] if a['assetId']==aid)
            message=('Previa de voz pronta na biblioteca; a timeline nao foi alterada.' if mode=='preview' else
                     'Narracao pronta e adicionada ao projeto.' if spec.get('addToTimeline') else 'Narracao pronta na biblioteca.')
            return suite._update_job(jid,status='completed',progress=100,message=message,
                                     result={'asset':output_asset,'project':decorated})
        except Exception:
            if created and not committed:
                # Do not erase a referenced asset if the project write committed
                # before a later history/diagnostic exception was raised.
                try:
                    current=suite._load_project(pid)
                    if not any(a.get('relativePath')==target.relative_to(directory).as_posix() for a in current.get('assets',[])):
                        target.unlink(missing_ok=True)
                except (OSError,EditorSuiteError):pass
            raise
