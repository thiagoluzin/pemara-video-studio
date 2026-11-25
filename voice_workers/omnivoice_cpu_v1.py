"""Offline OmniVoice process. Runs in the separate neural environment."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import time


def file_sha(path: Path) -> str:
    with path.open('rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(16*1024*1024),b''):
            digest.update(block)
        return digest.hexdigest()


def emit(stage: str, **fields) -> None:
    print(json.dumps({'stage':stage,**fields},ensure_ascii=False),flush=True)


PROBE_SHA256 = '525a6618c44b989320df59600f39974030b449e4b43c2da7f8008ff698c373dc'


def prewarm_runtime(runtime: Path, model_path: Path, manifest_path: Path) -> float:
    # Read large binaries sequentially before Windows maps their DLL pages.
    # Validate exactly the measured runtime; never alter OS security settings.
    import sys
    started = time.monotonic()
    measurement_path = runtime/'dll_startup_probe_r1_20261010.json'
    measurement = json.loads(measurement_path.read_bytes())
    assert file_sha(measurement_path) == PROBE_SHA256
    folder = Path(sys.prefix)/'Lib/site-packages/torch/lib'
    assert folder.resolve().is_relative_to(runtime.resolve())
    emit('warming_runtime')
    for record in sorted(measurement['dlls'], key=lambda row: row['bytes'], reverse=True):
        path = folder/record['name']
        assert path.is_file() and path.stat().st_size == record['bytes']
        assert file_sha(path) == record['sha256'], path.name
    manifest = json.loads(manifest_path.read_bytes())
    emit('warming_model')
    for installed in manifest['models']:
        for filename, record in installed['files'].items():
            path = Path(installed['path'])/filename
            assert path.resolve().is_relative_to(model_path)
            assert path.stat().st_size == record['bytes']
            assert file_sha(path) == record['sha256'], path.name
    seconds = time.monotonic()-started
    emit('runtime_warmed', seconds=seconds)
    return seconds

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--request-file',required=True)
    args = parser.parse_args()
    request = json.loads(Path(args.request_file).read_bytes())
    text = str(request['text']).strip()
    ref_text = str(request['referenceText']).strip()
    assert 0 < len(text) <= 5000 and 0 < len(ref_text) <= 5000
    assert request.get('language','pt') in ('pt','pt-BR')
    speed = float(request.get('speed',1))
    assert math.isfinite(speed) and .5 <= speed <= 2
    model_path = Path(request['modelPath']).resolve(strict=True)
    runtime = Path(request['runtimeRoot']).resolve(strict=True)
    reference = Path(request['referencePath']).resolve(strict=True)
    manifest_path = Path(request['modelManifestPath']).resolve(strict=True)
    output = Path(request['outputPath'])
    assert reference.is_file() and (model_path/'audio_tokenizer/model.safetensors').is_file()
    assert not output.exists()
    os.environ.update(HF_HOME=str(Path(request['privateCache'])/'hf-cache'), HF_HUB_OFFLINE='1',
                      TRANSFORMERS_OFFLINE='1', NUMBA_CACHE_DIR=str(Path(request['privateCache'])/'numba-cache'))
    prewarm_seconds = prewarm_runtime(runtime, model_path, manifest_path)
    emit('loading_runtime')
    import importlib.metadata
    import numpy as np
    import soundfile as sf
    import torch
    from omnivoice import OmniVoice, VoiceClonePrompt
    assert importlib.metadata.version('omnivoice') == '0.2.1'
    assert not torch.cuda.is_available(), 'This diagnostic is for the observed CPU-only environment.'
    torch.set_num_threads(2)
    started = time.monotonic()
    emit('loading_model',device='cpu',dtype='float32')
    model = OmniVoice.from_pretrained(str(model_path), device_map='cpu', dtype=torch.float32,
                                     local_files_only=True, attn_implementation='sdpa')
    signature = hashlib.sha256(json.dumps({'reference':file_sha(reference),
        'referenceText':ref_text,'modelManifest':file_sha(manifest_path),
        'runtime':'omnivoice-0.2.1'},sort_keys=True).encode('utf-8')).hexdigest()
    cache = reference.parent/'omnivoice_prompts'
    cache.mkdir(exist_ok=True)
    prompt_path = cache/(signature+'.pt')
    metadata_path = cache/(signature+'.json')
    prompt = None
    if prompt_path.is_file() and metadata_path.is_file() and prompt_path.stat().st_size < 128*1024*1024:
        metadata = json.loads(metadata_path.read_bytes())
        if metadata.get('signature') == signature and metadata.get('sha256') == file_sha(prompt_path):
            prompt = VoiceClonePrompt.load(str(prompt_path))
    cached = prompt is not None
    if prompt is None:
        emit('preparing_profile')
        sample, sample_rate = sf.read(reference,dtype='float32',always_2d=True)
        sample = sample.mean(axis=1)
        assert 3 <= len(sample)/sample_rate <= 30.1 and np.isfinite(sample).all()
        assert float(np.sqrt(np.mean(sample**2))) > .0001
        prompt = model.create_voice_clone_prompt(ref_audio=(torch.from_numpy(sample),sample_rate),ref_text=ref_text)
        temporary = prompt_path.with_suffix('.pt.tmp')
        prompt.save(str(temporary))
        os.replace(temporary,prompt_path)
        metadata = {'signature':signature,'sha256':file_sha(prompt_path)}
        temporary = metadata_path.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(metadata),encoding='utf-8')
        os.replace(temporary,metadata_path)
    emit('generating',profile_cached=cached)
    torch.manual_seed(int(request.get('seed',20261009)))
    generated = model.generate(text=text,language='pt',voice_clone_prompt=prompt,speed=speed,
        instruct=request.get('instruction') or None,num_step=32,audio_chunk_duration=15,
        audio_chunk_threshold=30)
    assert len(generated) == 1
    waveform = np.asarray(generated[0],dtype=np.float32)
    assert waveform.ndim == 1 and np.isfinite(waveform).all() and len(waveform)>0
    rate = int(model.sampling_rate)
    duration = len(waveform)/rate
    assert .25 < duration <= 1800 and float(np.sqrt(np.mean(waveform**2))) > .0001
    output.parent.mkdir(parents=True,exist_ok=True)
    temporary = output.with_name(output.name+'.tmp')
    sf.write(temporary,waveform,rate,subtype='PCM_16',format='WAV')
    os.replace(temporary,output)
    emit('completed',output=str(output),sha256=file_sha(output),duration=duration,sample_rate=rate,
         seconds=time.monotonic()-started,profile_cached=cached,
         peak_vram_bytes=0, prewarm_seconds=prewarm_seconds)


if __name__ == '__main__':
    main()
