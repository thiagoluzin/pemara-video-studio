"""Locate an independently installed neural runtime without importing torch."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys


class VoiceRuntimeError(ValueError):
    pass


def sha(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def runtime_config_path() -> Path:
    explicit = os.environ.get('PVS_OMNIVOICE_CONFIG','').strip()
    if explicit:
        return Path(explicit).expanduser()
    install = Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2]
    return install/'omnivoice_runtime.json'


def load_runtime() -> dict:
    config_path = runtime_config_path()
    if not config_path.is_file():
        raise VoiceRuntimeError('O motor de clonagem local ainda nao esta configurado.')
    if config_path.stat().st_size > 256*1024:
        raise VoiceRuntimeError('A configuracao de voz esta invalida.')
    try:
        config = json.loads(config_path.read_bytes())
        if config['schemaVersion'] != 1 or config['runtimeVersion'] != 'omnivoice-0.2.1':
            raise ValueError('version')
        paths = {}
        for field in ('runtimeRoot','pythonPath','workerPath','modelPath','modelManifestPath'):
            path = Path(config[field]).expanduser()
            if not path.is_absolute():
                path = config_path.parent/path
            paths[field] = path.resolve(strict=True)
        for field in ('pythonPath','workerPath','modelManifestPath'):
            if not paths[field].is_file():
                raise ValueError(field)
        for field in ('workerPath','modelManifestPath'):
            if sha(paths[field]) != config[field+'Sha256']:
                raise ValueError(field+' hash')
        manifest = json.loads(paths['modelManifestPath'].read_bytes())
        model_fingerprints = config['validatedModelFiles']
        for relative, record in model_fingerprints.items():
            path = (paths['modelPath']/relative).resolve(strict=True)
            if not path.is_relative_to(paths['modelPath']) or not path.is_file():
                raise ValueError(relative)
            stat = path.stat()
            if stat.st_size != record['bytes'] or stat.st_mtime_ns != record['mtimeNs']:
                raise ValueError(relative+' changed since validation')
        required = {'model.safetensors','config.json','tokenizer.json',
                    'audio_tokenizer/model.safetensors','audio_tokenizer/config.json',
                    'audio_tokenizer/preprocessor_config.json'}
        if not required <= set(model_fingerprints):
            raise ValueError('incomplete models')
        if config['generationValidation']['status'] != 'passed':
            raise ValueError('runtime validation pending')
        validation = config['generationValidation']
        proof_path = Path(validation['reportPath']).resolve(strict=True)
        if sha(proof_path) != validation['reportSha256']:
            raise ValueError('validation changed')
        proof = json.loads(proof_path.read_bytes())
        if (proof.get('status') != 'real_worker_generation_cache_speed_passed'
                or proof.get('worker_sha256') != config['workerPathSha256']):
            raise ValueError('worker validation mismatch')
        runtime={**config,**{k:str(v) for k,v in paths.items()},'manifest':manifest,
                'configPath':str(config_path.resolve())}
        from .voice_cpu import load_cpu_fallback
        try:runtime['cpuFallback']=load_cpu_fallback(config,runtime,config_path)
        except VoiceRuntimeError as exc:runtime.update(cpuFallback=None,cpuFallbackError=str(exc))
        return runtime
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise VoiceRuntimeError('O ambiente de voz precisa ser conferido novamente antes de gerar.') from exc


def runtime_status() -> dict:
    try:
        runtime = load_runtime()
    except VoiceRuntimeError as exc:
        return {'ready':False,'message':str(exc),'engine':'omnivoice','locale':'pt-BR'}
    return {'ready':True,'message':'Motor local PT-BR disponivel. Escolha um perfil de voz.',
            'engine':'omnivoice','locale':'pt-BR','runtimeVersion':runtime['runtimeVersion']}


def build_invocation(runtime: dict, request_path: Path) -> tuple[list[str],dict[str,str]]:
    env = dict(os.environ)
    for key in ('PYTHONPATH','PYTHONHOME','TYPESAFE_API_KEY','JEV_API_KEY','HF_TOKEN','HUGGINGFACE_HUB_TOKEN'):
        env.pop(key,None)
    root = Path(runtime['runtimeRoot'])
    env.update(HF_HOME=str(root/'hf-cache'),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
               NUMBA_CACHE_DIR=str(root/'numba-cache'),TEMP=str(root/'tmp'),TMP=str(root/'tmp'),
               PYTHONUNBUFFERED='1',PYTHONIOENCODING='utf-8',PYTHONUTF8='1',
               CUDA_CACHE_PATH=str(root/'cuda-cache'),HF_HUB_DISABLE_TELEMETRY='1')
    return [runtime['pythonPath'],runtime['workerPath'],'--request-file',str(request_path)],env
