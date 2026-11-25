"""Bounded speech conversion jobs and a single atomic, undoable A/V replacement."""
from collections import deque

from .common import *  # noqa: F401,F403
from .audio_streams import media_source_key
from .av_links import relation
from .voice_conversion_runtime import load_runtime, sha
from .owned_process import TreeProcess


def source_clip(project, clip_id):
    members=relation(project,clip_id)
    return next((c for c in members if c.get('avLinkRole')=='audio'),members[0]),members


# Campos que precisam casar entre o video e a voz convertida para que o
# alinhamento A/V sobreviva a transicoes, vazios e mapas temporais capturados.
ALIGNMENT_FIELDS = ('timelineStart','sourceStart','sourceEnd','outputStart','outputEnd',
                    'speed','speedRamp','reverse','freeze','volume','audioEffects',
                    'volumeKeyframes','transitionIn','transitionClock')


def av_alignment_report(project, video_clip_id=None):
    """V08.03: mede o alinhamento A/V no mesmo relogio do render.

    Nao executa FFmpeg nem ouve audio. Usa `sequence_source_clock` (inclui o
    `timeMap` de uma faixa capturada) e compara, para cada par A/V, as
    coordenadas de fonte, o instante de saida e os campos temporais. Um clipe
    deslocado ou com rampa/trava diferente aparece em `errors`.
    """
    from .group_composition import sequence_source_clock
    from .render_graph import clip_output_duration, to_output_time

    clock = sequence_source_clock(project)
    points = clock.time_map

    def entry(clip):
        inicio = float(clip.get('timelineStart') or 0.0)
        duracao = float(clip_output_duration(clip))
        output_start = to_output_time(inicio, points)
        return {
            'clipId': clip.get('clipId'), 'track': clip.get('track'),
            'trackId': clip.get('trackId'), 'role': clip.get('avLinkRole'),
            'avLinkId': clip.get('avLinkId'), 'assetId': clip.get('assetId'),
            'timelineStart': round(inicio, 6),
            'sourceStart': round(float(clip.get('sourceStart') or 0.0), 6),
            'sourceEnd': round(float(clip.get('sourceEnd') or 0.0), 6),
            'outputStart': round(output_start, 6),
            'outputEnd': round(output_start + duracao, 6),
            'speed': round(float(clip.get('speed') or 1.0), 6),
            'speedRamp': clip.get('speedRamp'),
            'reverse': bool(clip.get('reverse', False)),
            'freeze': bool(clip.get('freeze', False)),
            'volume': round(1.0 if clip.get('volume') is None else float(clip['volume']), 6),
            'audioEffects': clip.get('audioEffects'),
            'volumeKeyframes': (clip.get('keyframes') or {}).get('volume'),
            'transitionIn': clip.get('transitionIn'),
            'transitionClock': clip.get('transitionClock'),
            'audioLinked': bool(clip.get('audioLinked', True)),
            'muted': bool(clip.get('muted', False)),
        }

    clips = project.get('clips') or []
    audio_clips = [entry(c) for c in clips
                   if c.get('track') in ('voice', 'music', 'sfx') or c.get('avLinkRole') == 'audio']
    grupos = {}
    for clip in clips:
        link = clip.get('avLinkId')
        if link:grupos.setdefault(link, []).append(clip)
    pairs = []
    for link, members in grupos.items():
        video = next((c for c in members if c.get('avLinkRole') == 'video'), None)
        audio = next((c for c in members if c.get('avLinkRole') == 'audio'), None)
        if video is None or audio is None:
            if video_clip_id and (video is None or video.get('clipId') != video_clip_id):
                continue
            errors = []
            if video is None:
                errors.append('missing_video')
            if audio is None:
                errors.append('missing_audio')
            pairs.append({
                'link': link,
                'video': entry(video) if video is not None else None,
                'audio': entry(audio) if audio is not None else None,
                'errors': errors,
                'aligned': False,
            })
            continue
        if video_clip_id and video.get('clipId') != video_clip_id:continue
        v, a = entry(video), entry(audio)
        errors = [key for key in ALIGNMENT_FIELDS if v[key] != a[key]]
        if v['audioLinked'] is not False:errors.append('video.audioLinked')
        if a['audioLinked'] is not True:errors.append('audio.audioLinked')
        pairs.append({'link': link, 'video': v, 'audio': a,
                      'errors': errors, 'aligned': not errors})
    return {
        'duration': round(float(clock.duration), 6),
        'timeMap': [list(ponto) for ponto in points],
        'audioTracks': sorted({c['trackId'] for c in audio_clips if c['trackId']}),
        'audioClips': audio_clips,
        'pairs': pairs,
        'aligned': bool(pairs) and all(par['aligned'] for par in pairs),
    }


class VoiceConversionMixin:
    def start_voice_conversion(self, project_id, spec):
        if not spec.singleSpeakerConfirmed:
            raise EditorSuiteError('VOICE_SINGLE_SPEAKER_REQUIRED','Confirme que o trecho tem uma pessoa falando.',422)
        try:runtime=load_runtime()
        except (OSError,ValueError,KeyError,TypeError,AssertionError) as exc:
            raise EditorSuiteError('VOICE_CONVERSION_UNAVAILABLE','O motor de conversão local precisa ser preparado.',503) from exc
        device=self._voice_device_status(runtime)
        cpu=None
        if not device['available']:
            from .voice_cpu import cpu_admission
            cpu=cpu_admission(runtime,device)
            if cpu is None:raise EditorSuiteError('VOICE_DEVICE_CHECKING' if device['state']=='checking' else 'VOICE_DEVICE_UNAVAILABLE',runtime.get('cpuFallbackError') or device['reason'],503)
        with self.lock, self.voice_gpu_lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            clip,_=source_clip(project,spec.clipId)
            asset=self._asset(project,clip['assetId'])
            previous_asset=asset
            if asset.get('source')=='voice-conversion':asset=self._asset(project,asset['sourceAssetId'])
            if not asset.get('hasAudio'):
                raise EditorSuiteError('VOICE_SOURCE_REQUIRED','Selecione um clipe com áudio.',422)
            begin=float(clip.get('sourceStart',0));end=float(clip.get('sourceEnd') or asset['duration'])
            if clip.get('freeze') or not .5 <= end-begin <= 600:
                raise EditorSuiteError('VOICE_CONVERSION_RANGE','Converta trechos de até dez minutos por vez.',422)
            reference=self._voice_reference(spec.voiceProfileId)
            profile=_read_json(self._voice_profile_path(spec.voiceProfileId))
            if profile.get('locale')!='pt-BR' or not profile.get('consentConfirmed') or sha(reference)!=profile.get('sha256'):
                raise EditorSuiteError('VOICE_PROFILE_NOT_READY','Confira a autorização e a referência brasileira.',422)
            if self._voice_gpu_job_id:
                pending=self.get_job(self._voice_gpu_job_id)
                if pending['status'] not in TERMINAL_JOB_STATES:
                    raise EditorSuiteError('VOICE_GPU_BUSY','Aguarde ou cancele a outra geração de voz.',409)
            free=self._free_vram_gb() if cpu is None else None
            if free is not None and free<2:
                raise EditorSuiteError('VOICE_GPU_MEMORY','A GPU está ocupada. Tente a conversão mais tarde.',503)
            original_id=asset['assetId']
            original_path,_=self.asset_path(project_id,original_id)
            stream=clip.get('audioStream') or 0
            if clip.get('avLinkId'):
                video=next(c for c in relation(project,clip['clipId']) if c['avLinkRole']=='video')
                stream=video.get('audioStream') or 0
            elif clip.get('assetId')!=original_id:stream=previous_asset.get('sourceAudioStream',0)
            job=self._create_job(project_id,'voice-conversion','Conversão de fala na fila.')
            job=self._capture_job_request(job,project,spec.model_dump(exclude_none=True))
            self._voice_gpu_job_id=job['jobId']
            captured={'sourceAssetId':original_id,'sourceMediaKey':media_source_key(asset),'sourceAudioStream':stream,
                'conversionClipId':clip['clipId'],'conversionClipAssetId':clip['assetId'],
                'conversionSequenceId':project.get('activeSequenceId'),'conversionRange':[begin,end],
                'voiceProfileId':spec.voiceProfileId,'referenceSha256':profile['sha256'],
                'preservedBackground':spec.preserveBackground,'engine':'openvoice_v2_hdemucs','conversionDevice':'cpu' if cpu else 'cuda:0'}
            data={'captured':captured,'runtime':runtime,'input':str(original_path),'reference':str(reference),
                  'sourceDuration':float(asset['duration']),'device':'cpu' if cpu else 'cuda:0'}
        thread=threading.Thread(target=self._voice_conversion_worker,args=(job['jobId'],project_id,data),daemon=True,
                                name='pvs-voice-convert-'+job['jobId'][:8])
        try:thread.start()
        except BaseException:
            with self.voice_gpu_lock:self._voice_gpu_job_id=''
            self._update_job(job['jobId'],status='failed',message='Não foi possível iniciar a conversão.')
            raise
        return job

    def _voice_conversion_process(self, job_id, command, env=None, timeout=300, events=False,cpu=False):
        if self.job_service.is_canceled(job_id):return None
        process=self.start_process(job_id, TreeProcess,command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            text=True,encoding='utf-8',errors='replace',env=env,
            creationflags=(subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name=='nt' else 0)
        lines=deque(maxlen=80);errors=deque(maxlen=80);completion={}
        def read_stdout():
            for line in process.stdout:
                lines.append(line)
                if events:
                    try:info=json.loads(line)
                    except ValueError:continue
                    if info.get('stage')=='completed':completion.update(info)
                    elif 'progress' in info and not self.job_service.is_canceled(job_id):
                        stage='Separando voz e ambiente' if info['stage']=='separating' else 'Convertendo a voz'
                        self._update_job(job_id,progress=min(88,int(info['progress'])),message=stage)
        def read_stderr():
            for line in process.stderr:errors.append(line)
        readers=[threading.Thread(target=read_stdout,daemon=True),threading.Thread(target=read_stderr,daemon=True)]
        for reader in readers:reader.start()
        guard=None
        if cpu:
            from .voice_cpu import CpuMemoryGuard
            guard=CpuMemoryGuard(process)
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            self._kill_process(job_id);process.wait(timeout=30)
            raise EditorSuiteError('VOICE_CONVERSION_TIMEOUT','O trecho excedeu o tempo de conversão. Use um trecho menor.',504) from exc
        finally:
            if guard:guard.close()
            for reader in readers:reader.join(timeout=5)
            self.unregister_process(job_id)
        if self.job_service.is_canceled(job_id):return None
        if guard and guard.reason:raise EditorSuiteError('VOICE_CPU_MEMORY',guard.reason,503)
        if process.returncode:
            raise EditorSuiteError('VOICE_CONVERSION_FAILED','O motor não conseguiu converter este trecho.',500,
                                   ''.join(errors)[-3000:])
        return completion if events else {'ok':True}

    def _voice_conversion_worker(self, job_id, project_id, data):
        work=self.runtime_root/job_id;work.mkdir()
        capture=data['captured'];begin,end=capture['conversionRange'];duration=end-begin
        target=None;published=False;created_targets=[]
        try:
            self._update_job(job_id,status='running',progress=2,message='Extraindo a faixa de fala selecionada.')
            extract=[self.ffmpeg,'-v','error','-i',data['input'],'-map',f"0:a:{capture['sourceAudioStream']}",
                '-vn','-af',f'atrim=start={begin}:end={end},asetpts=PTS-STARTPTS,aresample=44100,apad=whole_len={round(duration*44100)},atrim=end_sample={round(duration*44100)},asetpts=N/SR/TB',
                '-ac','2','-ar','44100','-c:a','pcm_f32le',str(work/'input.wav')]
            if self._voice_conversion_process(job_id,extract) is None:return
            runtime=data['runtime']
            cpu=data.get('device')=='cpu'
            if cpu:
                from .conversion_cpu import load_cpu_fallback
                try:proof=load_cpu_fallback(runtime,Path(runtime['configPath']))
                except (OSError,ValueError,KeyError,TypeError,AssertionError) as exc:
                    raise EditorSuiteError('VOICE_RUNTIME_CHANGED','A prova da conversão CPU mudou. Confira o motor.',409) from exc
                if proof is None:raise EditorSuiteError('VOICE_RUNTIME_CHANGED','A alternativa CPU não está disponível.',409)
            request={'runtimeRoot':runtime['runtimeRoot'],'inputPath':str(work/'input.wav'),
                'referencePath':data['reference'],'outputPath':str(work/'converted.wav'),
                'preserveBackground':capture['preservedBackground'],'device':data.get('device','cuda:0')}
            _atomic_json(work/'request.json',request)
            environment=dict(os.environ)
            for name in ('PYTHONPATH','PYTHONHOME','TYPESAFE_API_KEY','JEV_API_KEY','HF_TOKEN'):environment.pop(name,None)
            environment.update(TMP=str(work),TEMP=str(work),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
                CUDA_CACHE_PATH=str(Path(runtime['runtimeRoot'])/'cuda-cache'),PYTHONUNBUFFERED='1')
            if cpu:environment.update(PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='2',MKL_NUM_THREADS='2')
            if sha(runtime['workerPath'])!=runtime['workerSha256']:
                raise EditorSuiteError('VOICE_RUNTIME_CHANGED','O motor mudou. Atualize a configuração.',409)
            result=self._voice_conversion_process(job_id,[runtime['pythonPath'],runtime['workerPath'],'--request-file',str(work/'request.json')],
                environment,1200,True,cpu=cpu)
            if result is None:return
            if result.get('frames')!=round(duration*44100) or sha(work/'converted.wav')!=result.get('sha256'):
                raise EditorSuiteError('VOICE_OUTPUT_INVALID','A duração/assinatura da fala convertida está inválida.',500)
            self._update_job(job_id,progress=90,message='Preparando fonte independente, sem alterar o vídeo.')
            # Keep original source coordinates, including unconverted material outside this cut.
            pieces=[];filters=[];stream=f"0:a:{capture['sourceAudioStream']}"
            if begin>0:
                filters.append(f'[{stream}]atrim=end={begin},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo[pre]');pieces.append('[pre]')
            filters.append('[1:a]aformat=sample_rates=44100:channel_layouts=stereo[mid]');pieces.append('[mid]')
            if end<data['sourceDuration']-.000001:
                filters.append(f'[{stream}]atrim=start={end},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo[post]');pieces.append('[post]')
            count=round(data['sourceDuration']*44100)
            filters.append(''.join(pieces)+f'concat=n={len(pieces)}:v=0:a=1,apad=whole_len={count},atrim=end_sample={count},asetpts=N/SR/TB[out]')
            full=work/'voice-source.wav'
            command=[self.ffmpeg,'-v','error','-i',data['input'],'-i',str(work/'converted.wav'),'-filter_complex',';'.join(filters),
                '-map','[out]','-vn','-c:a','pcm_f32le','-rf64','auto',str(full)]
            if self._voice_conversion_process(job_id,command) is None:return
            probe=self._probe(full)
            with self.lock,self.job_service.lock:
                if self.job_service.is_canceled(job_id):return
                project=self._load_project(project_id)
                if media_source_key(self._asset(project,capture['sourceAssetId']))!=capture['sourceMediaKey']:
                    raise EditorSuiteError('MEDIA_CHANGED','A fonte mudou. Converta novamente a mídia atual.',409)
                if sha(data['reference'])!=capture['referenceSha256']:
                    raise EditorSuiteError('VOICE_PROFILE_CHANGED','A referência mudou durante a conversão.',409)
                asset_id=uuid.uuid4().hex;project_dir=self._project_dir(project_id)
                target=project_dir/'media'/f'{asset_id}_voz_convertida.wav'
                if target.exists():raise FileExistsError(target)
                os.replace(full,target)
                created_targets.append(target)
                asset={'assetId':asset_id,'name':'Voz convertida.wav','kind':'audio','mediaType':'audio/wav',
                    'relativePath':target.relative_to(project_dir).as_posix(),'size':target.stat().st_size,
                    'duration':probe['duration'],'hasAudio':True,'width':0,'height':0,'createdAt':_now_iso(),
                    'source':'voice-conversion',**capture,'conversionEngineResult':result}
                preview_id=uuid.uuid4().hex
                preview_target=project_dir/'media'/f'{preview_id}_previa_voz_convertida.wav'
                if preview_target.exists():raise FileExistsError(preview_target)
                os.replace(work/'converted.wav',preview_target);created_targets.append(preview_target)
                preview={'assetId':preview_id,'name':'Prévia da voz convertida.wav','kind':'audio','mediaType':'audio/wav',
                    'relativePath':preview_target.relative_to(project_dir).as_posix(),'size':preview_target.stat().st_size,
                    'duration':duration,'hasAudio':True,'width':0,'height':0,'createdAt':_now_iso(),
                    'source':'voice-conversion-preview','conversionSourceAssetId':asset_id}
                asset['previewAssetId']=preview_id
                project.setdefault('assets',[]).extend([asset,preview])
                saved=self._save_project(project);published=True
                self._update_job(job_id,status='completed',progress=100,message='Voz convertida pronta. Compare e aplique à timeline.',
                    result={'asset':asset,'previewAsset':preview,'project':self._decorate_project(saved)})
        except Exception as exc:
            if not self.job_service.is_canceled(job_id):
                self._update_job(job_id,status='failed',progress=100,message=str(exc)[:300],
                    error={'code':getattr(exc,'code','VOICE_CONVERSION_FAILED'),'message':str(exc)[:1000]})
        finally:
            if self.job_service.is_canceled(job_id) and not published:
                self._update_job(job_id,status='canceled',progress=100,message='Conversão cancelada; fonte preservada.')
            if created_targets and not published:
                try:
                    current=self._load_project(project_id)
                    for path in created_targets:
                        if not any(a.get('relativePath')==path.relative_to(self._project_dir(project_id)).as_posix() for a in current['assets']):path.unlink(missing_ok=True)
                except Exception:pass
            self.unregister_process(job_id)
            with self.voice_gpu_lock:
                if self._voice_gpu_job_id==job_id:self._voice_gpu_job_id=''
            shutil.rmtree(work,ignore_errors=True)
            self._finalize_job(job_id)

    def apply_voice_conversion(self, project_id, clip_id, asset_id, expected_revision):
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,expected_revision)
            clip,members=source_clip(project,clip_id)
            self._edit_member_tracks(project,members)
            asset=self._asset(project,asset_id)
            if (asset.get('source')!='voice-conversion' or asset.get('conversionClipId')!=clip['clipId']
                or asset.get('conversionSequenceId')!=project.get('activeSequenceId')
                or asset.get('conversionClipAssetId')!=clip.get('assetId')
                or asset.get('conversionRange')!=[clip.get('sourceStart',0),clip.get('sourceEnd')]):
                raise EditorSuiteError('VOICE_CONVERSION_CONTEXT_CHANGED','O clipe/trecho mudou. Converta o trecho atual novamente.',409)
            original=self._asset(project,asset['sourceAssetId'])
            if media_source_key(original)!=asset['sourceMediaKey']:
                raise EditorSuiteError('MEDIA_CHANGED','A fonte foi religada. Converta novamente.',409)
            if clip['track']=='video':
                from .common import MAX_TRACKS
                from .composition_tracks import source_context,owner_descriptor
                path=list(reversed(clip.get('compositionGroupIds') or []));context=source_context(project,path,check_parents=True)
                if path:
                    owner=owner_descriptor(project,path)
                    if not owner['sequence'].get('tracks'):owner['sequence']['tracks']=_clone(context['tracks'])
                    tracks=owner['sequence']['tracks']
                else:tracks=project['tracks']
                if len(tracks)>=MAX_TRACKS:raise EditorSuiteError('TOO_MANY_TRACKS','Limite de trilhas atingido.',422)
                old_track=self._find_track(context,clip.get('trackId') or clip['track'])
                track=self._normalize_track({'kind':'voice','trackId':'voice:'+uuid.uuid4().hex[:12],
                    'name':'Voz convertida','index':len(tracks),'targeted':False},old_track)
                tracks.append(track)
                link=uuid.uuid4().hex
                audio=self._normalize_clip(project,{'clipId':uuid.uuid4().hex,'assetId':asset_id,'track':'voice',
                    'trackId':track['trackId'],'mediaComponent':'audio','audioStream':0,'audioLinked':True},clip)
                audio.update(avLinkId=link,avLinkRole='audio')
                clip.pop('mediaComponent',None)
                clip.update(audioLinked=False,avLinkId=link,avLinkRole='video')
                project['clips'].append(audio)
            else:
                clip.update(assetId=asset_id,audioStream=0)
            return self._decorate_project(self._save_project(project))

    def voice_conversion_alignment(self, project_id):
        """V08.03: relatorio puro do alinhamento A/V do projeto atual."""
        with self.lock:
            return av_alignment_report(self._load_project(project_id))
