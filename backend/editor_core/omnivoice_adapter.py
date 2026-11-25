"""Validated profile and isolated offline synthesis for the existing voice job."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

from .common import EditorSuiteError, _atomic_json, _read_json, _sha256_file
from .omnivoice_runtime import VoiceRuntimeError, build_invocation, load_runtime


class VoiceProcess(subprocess.Popen):
    """The Windows venv launcher has a child interpreter; own the whole job tree."""

    def terminate(self):
        if os.name == 'nt' and self.poll() is None:
            try:
                killed = subprocess.run(['taskkill','/PID',str(int(self.pid)),'/T','/F'],
                    capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
                if killed.returncode == 0:
                    return
            except (OSError,subprocess.SubprocessError):
                pass
        if self.poll() is None:
            super().terminate()

    def kill(self):
        if os.name == 'nt':
            self.terminate()
        elif self.poll() is None:
            super().kill()


def prepare_voice(suite, spec) -> dict:
    try:
        runtime = load_runtime()
    except VoiceRuntimeError as exc:
        raise EditorSuiteError('OMNIVOICE_UNAVAILABLE',str(exc),503) from exc
    if spec.language.lower() not in ('pt','pt-br'):
        raise EditorSuiteError('VOICE_LOCALE_UNSUPPORTED','A narracao deve usar portugues brasileiro.',422)
    if not spec.voiceProfileId:
        raise EditorSuiteError('VOICE_PROFILE_REQUIRED','Selecione um perfil de voz.',422)
    reference = suite._voice_reference(spec.voiceProfileId)
    profile = _read_json(suite._voice_profile_path(spec.voiceProfileId))
    if profile.get('locale') != 'pt-BR' or not profile.get('consentConfirmed'):
        raise EditorSuiteError('VOICE_PROFILE_NOT_READY','Confira a referencia brasileira e a autorizacao deste perfil.',422)
    if _sha256_file(reference) != profile.get('sha256'):
        raise EditorSuiteError('VOICE_PROFILE_CHANGED','A referencia de voz mudou. Cadastre ou confira o perfil novamente.',409)
    text = spec.referenceText if spec.referenceText is not None else profile.get('referenceText')
    verified = spec.referenceTextVerified if spec.referenceText is not None else profile.get('referenceTextVerified')
    if not verified or not isinstance(text,str) or not 0 < len(text.strip()) <= 5000:
        raise EditorSuiteError('VOICE_REFERENCE_TEXT_REQUIRED','Transcreva e confira o texto falado na amostra deste perfil.',422)
    return {'runtime':runtime,'referencePath':str(reference),'referenceText':text.strip(),
            'referenceSha256':profile['sha256']}


def gpu_admission(suite, prepared: dict) -> dict:
    device=suite._voice_device_status(prepared['runtime'])
    cpu=None
    if not device['available']:
        from .voice_cpu import cpu_admission
        cpu=cpu_admission(prepared['runtime'],device)
        if cpu is None:
            raise EditorSuiteError('VOICE_DEVICE_CHECKING' if device['state']=='checking' else 'VOICE_DEVICE_UNAVAILABLE',prepared['runtime'].get('cpuFallbackError') or device['reason'],503)
    pending = suite._voice_gpu_job_id
    if pending:
        try:
            status = suite.get_job(pending).get('status')
        except EditorSuiteError:
            status = None
        if status in ('queued','pending','running','canceling'):
            raise EditorSuiteError('VOICE_GPU_BUSY','Outra voz local esta sendo gerada. Aguarde ou cancele a geracao atual.',409)
    if cpu:return cpu
    minimum = max(4.0,float(prepared['runtime'].get('minimumFreeVramGb',6)))
    free = suite._free_vram_gb()
    if free is not None and free < minimum:
        raise EditorSuiteError('VOICE_GPU_MEMORY','A GPU esta com pouca memoria livre. Libere a memoria e tente novamente.',503,
                               {'freeVramGb':free,'minimumFreeVramGb':minimum})
    return {'ready':True,'device':'cuda:0','freeVramGb':free,'minimumFreeVramGb':minimum}


def synthesize(suite, job_id: str, work_dir: Path, raw_output: Path, spec: dict) -> dict | None:
    if suite.job_service.is_canceled(job_id):
        return None
    prepared = spec['omnivoicePrepared']
    runtime = prepared['runtime']
    cpu_mode=(spec.get('gpuAdmission') or {}).get('device')=='cpu'
    # The worker copy is rechecked at the moment it is invoked.
    from .omnivoice_runtime import sha
    if sha(Path(runtime['workerPath'])) != runtime['workerPathSha256']:
        raise EditorSuiteError('OMNIVOICE_RUNTIME_CHANGED','O motor de voz mudou. Atualize o ambiente antes de gerar.',409)
    if cpu_mode:
        from .voice_cpu import load_cpu_fallback
        try:fallback=load_cpu_fallback(runtime,runtime,Path(runtime['configPath']))
        except VoiceRuntimeError as exc:raise EditorSuiteError('OMNIVOICE_RUNTIME_CHANGED',str(exc),409) from exc
        if fallback is None:raise EditorSuiteError('OMNIVOICE_RUNTIME_CHANGED','A alternativa CPU não está disponível.',409)
    request = {'text':spec['text'],'language':'pt','speed':spec.get('speed',1),
        'runtimeRoot':runtime['runtimeRoot'],'modelPath':runtime['modelPath'],
        'modelManifestPath':runtime['modelManifestPath'],'referencePath':prepared['referencePath'],
        'referenceText':prepared['referenceText'],'outputPath':str(raw_output),
        'instruction':spec.get('performanceDirection') or None}
    if cpu_mode:request['privateCache']=str(work_dir/'cpu-cache')
    request_path = work_dir/'omnivoice_request.json'
    _atomic_json(request_path,request)
    command,env = build_invocation({**runtime,'workerPath':fallback['workerPath']} if cpu_mode else runtime,request_path)
    if cpu_mode:env.update(PYTHONDONTWRITEBYTECODE='1',TORCH_HOME=str(work_dir/'cpu-cache/torch'),TEMP=str(work_dir),TMP=str(work_dir),OMP_NUM_THREADS='2',MKL_NUM_THREADS='2')
    suite._update_job(job_id,progress=20,message='Gerando voz por CPU; esta etapa pode levar vários minutos.' if cpu_mode else 'Gerando narracao com o perfil selecionado.')
    process = suite.start_process(job_id, VoiceProcess,command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
        encoding='utf-8',errors='replace',env=env,shell=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    guard=None
    if cpu_mode:
        from .voice_cpu import CpuMemoryGuard
        guard=CpuMemoryGuard(process)
    try:
        stdout,stderr = process.communicate(timeout=1200)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        stdout,stderr = process.communicate(timeout=30)
        raise EditorSuiteError('VOICE_GENERATION_TIMEOUT','A geracao excedeu o tempo previsto. Tente um texto menor.',503) from exc
    finally:
        if guard:guard.close()
    if suite.job_service.is_canceled(job_id):
        return None
    if guard and guard.reason:raise EditorSuiteError('VOICE_CPU_MEMORY',guard.reason,503)
    if process.returncode != 0 or not raw_output.is_file():
        raise EditorSuiteError('VOICE_GENERATION_FAILED','O motor local nao conseguiu gerar a narracao.',500,
                               (stderr or stdout)[-4000:])
    completion = None
    for line in stdout.splitlines():
        try:
            item = json.loads(line)
        except (json.JSONDecodeError,ValueError):
            continue
        if isinstance(item,dict) and item.get('stage')=='completed':
            completion = item
    if not completion or sha(raw_output) != completion.get('sha256'):
        raise EditorSuiteError('VOICE_OUTPUT_INVALID','A narracao gerada nao passou na verificacao do arquivo.',500)
    model = runtime['manifest']['models'][0]
    return {'model':model['repo'],'modelRevision':model['revision'],'runtimeVersion':runtime['runtimeVersion'],
            'referenceSha256':prepared['referenceSha256'],'profilePromptCached':bool(completion['profile_cached']),
            'generationSeconds':float(completion['seconds']),'generatedSampleRate':int(completion['sample_rate']),
            'peakVramBytes':int(completion['peak_vram_bytes']),'referenceTextVerified':True,
            'generationDevice':'cpu' if cpu_mode else 'cuda:0'}
