"""Offline speech-to-speech conversion: HDemucs residual bed + OpenVoice V2 flow.

OpenVoice algorithm/model: myshell-ai/OpenVoice, MIT, revision 74a1d147b17a.
The input performance is encoded directly; this worker never transcribes or uses TTS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time


def emit(stage, **values):
    print(json.dumps({'stage': stage, **values}), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--request-file', required=True)
    request = json.loads(Path(parser.parse_args().request_file).read_bytes())
    root = Path(request['runtimeRoot']).resolve(strict=True)
    source = Path(request['inputPath']).resolve(strict=True)
    reference = Path(request['referencePath']).resolve(strict=True)
    output = Path(request['outputPath']).resolve()
    assert not output.exists() and source != output and reference != output
    sys.path.insert(0, str(root/'source'))
    os.environ.update(TORCH_HOME=str(root/'torch-cache'),NUMBA_CACHE_DIR=str(root/'numba-cache'),
                      HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio
    from openvoice.models import SynthesizerTrn
    from openvoice.mel_processing import spectrogram_torch

    torch.set_num_threads(2)
    torch.manual_seed(711)
    device = torch.device(request.get('device', 'cuda:0'))
    if device.type == 'cuda':
        assert torch.cuda.is_available(), 'GPU CUDA indisponível'
        torch.cuda.reset_peak_memory_stats()
    started = time.monotonic()
    original, sr = sf.read(source, dtype='float32', always_2d=True)
    assert sr == 44100 and original.shape[1] == 2 and 0 < len(original) <= sr*600
    assert np.isfinite(original).all()
    speech = original.copy()
    block, context = sr*8, sr//4
    count = math.ceil(len(original)/block)
    separated = bool(request.get('preserveBackground', True))
    if separated:
        emit('separating', progress=10)
        separator = torchaudio.models.hdemucs_high(sources=['drums','bass','other','vocals'])
        separator.load_state_dict(torch.load(root/'models/hdemucs_high_trained.pt',map_location='cpu',weights_only=True))
        separator.to(device).eval()
        for index,start in enumerate(range(0,len(original),block)):
            left,right=max(0,start-context),min(len(original),start+block+context)
            chunk=torch.from_numpy(original[left:right].T.copy()).unsqueeze(0).to(device)
            scale=chunk.std().clamp_min(1e-6)
            with torch.inference_mode():
                vocals=separator(chunk/scale)[0,3]*scale
            values=vocals.cpu().numpy().T
            stop=min(len(original),start+block)
            speech[start:stop]=values[start-left:stop-left]
            emit('separating',progress=10+int(25*(index+1)/count))
        del separator,chunk,vocals
        if device.type=='cuda':torch.cuda.empty_cache()
    bed=original-speech if separated else np.zeros_like(original)
    config=json.loads((root/'models/converter.json').read_bytes())
    data=config['data']; model_rate=int(data['sampling_rate'])
    converter=SynthesizerTrn(0,data['filter_length']//2+1,n_speakers=data['n_speakers'],**config['model'])
    weights=torch.load(root/'models/converter.pth',map_location='cpu',weights_only=True)
    result=converter.load_state_dict(weights['model'],strict=False)
    assert not result.missing_keys and not result.unexpected_keys, str(result)
    converter.to(device).eval()

    def resample(values,old_rate):
        tensor=torch.from_numpy(np.ascontiguousarray(values)).float()
        return torchaudio.functional.resample(tensor,old_rate,model_rate).to(device)

    def spectrogram(tensor):
        return spectrogram_torch(tensor.unsqueeze(0),data['filter_length'],model_rate,
                                 data['hop_length'],data['win_length'],center=False)

    ref,ref_rate=sf.read(reference,dtype='float32',always_2d=True)
    assert 3 <= len(ref)/ref_rate <= 30.1 and np.isfinite(ref).all()
    source_mono=speech.mean(axis=1)
    assert float(np.sqrt(np.mean(source_mono**2)))>1e-5, 'Não foi encontrada voz para converter'
    with torch.inference_mode():
        target_se=converter.ref_enc(spectrogram(resample(ref.mean(axis=1),ref_rate)).transpose(1,2)).unsqueeze(-1)
        source_se=converter.ref_enc(spectrogram(resample(source_mono[:sr*20],sr)).transpose(1,2)).unsqueeze(-1)
    converted=np.zeros(len(original),dtype=np.float32)
    emit('converting',progress=40)
    for index,start in enumerate(range(0,len(original),block)):
        left,right=max(0,start-context),min(len(original),start+block+context)
        tensor=resample(source_mono[left:right],sr)
        spec=spectrogram(tensor)
        lengths=torch.LongTensor([spec.shape[-1]]).to(device)
        with torch.inference_mode():
            values=converter.voice_conversion(spec,lengths,source_se,target_se,tau=.3)[0][0,0]
            values=torchaudio.functional.resample(values,model_rate,sr).cpu().numpy()
        stop=min(len(original),start+block)
        segment=values[start-left:stop-left]
        converted[start:start+len(segment)]=segment
        emit('converting',progress=40+int(45*(index+1)/count))
    # Preserve actual source pauses and avoid hallucinated low-level speech in gaps.
    frame=sr//50
    envelopes=np.array([np.sqrt(np.mean(source_mono[i:i+frame]**2)) for i in range(0,len(original),frame)])
    threshold=max(1e-5,float(envelopes.max())*.015)
    gate=np.repeat((envelopes>threshold).astype(np.float32),frame)[:len(original)]
    gate=np.convolve(gate,np.ones(sr//100,dtype=np.float32)/(sr//100),mode='same')
    converted*=gate
    source_rms=float(np.sqrt(np.mean(source_mono**2)))
    converted_rms=float(np.sqrt(np.mean(converted**2)))
    assert converted_rms>1e-6 and np.isfinite(converted).all()
    converted*=min(4.0,source_rms/converted_rms)
    final=bed+converted[:,None]
    assert len(final)==len(original) and np.isfinite(final).all()
    # Float WAV keeps headroom; clip gain/mix/export remain responsible for output levels.
    sf.write(output,final,sr,subtype='FLOAT')
    if request.get('keepStems'):
        sf.write(output.parent/'converted_voice.wav',converted,sr,subtype='FLOAT')
        sf.write(output.parent/'background.wav',bed,sr,subtype='FLOAT')
    with output.open('rb') as file:digest=hashlib.file_digest(file,'sha256').hexdigest()
    emit('completed',sha256=digest,frames=len(final),sample_rate=sr,channels=2,
         seconds=time.monotonic()-started,preserved_background=separated,
         peak=float(abs(final).max()),source_rms=source_rms,
         peak_vram_bytes=torch.cuda.max_memory_allocated() if device.type=='cuda' else 0,
         openvoice_revision='74a1d147b17a8c3092dd5430504bd83ef6c7eb23')


if __name__=='__main__':
    main()
