"""Local sound labels and reviewable speaker embeddings; no network or microphone."""
import argparse
import json
import os
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--request-file',required=True)
    request=json.loads(Path(parser.parse_args().request_file).read_bytes())
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio
    torch.set_num_threads(2)
    audio,sr=sf.read(request['inputPath'],dtype='float32',always_2d=True)
    assert sr==16000 and len(audio)<=sr*31
    mono=audio.mean(axis=1);result={'sounds':[],'speakers':[]}
    if request.get('sounds'):
        from transformers import ASTFeatureExtractor,ASTForAudioClassification
        root=request['soundModelPath']
        extractor=ASTFeatureExtractor.from_pretrained(root,local_files_only=True)
        model=ASTForAudioClassification.from_pretrained(root,local_files_only=True).eval()
        for begin in range(0,len(mono),sr*10):
            values=mono[begin:begin+sr*10]
            if not len(values):continue
            inputs=extractor(values,sampling_rate=sr,return_tensors='pt')
            with torch.inference_mode():scores=model(**inputs).logits.sigmoid()[0]
            top=torch.topk(scores,5)
            result['sounds'].append({'start':begin/sr,'end':min(len(mono),begin+sr*10)/sr,
                'labels':[{'text':model.config.id2label[int(i)],'score':round(float(s),4)}
                          for s,i in zip(top.values,top.indices,strict=True)]})
        del model
    if request.get('speakers') and request.get('segments'):
        root=Path(request['speakerModelPath']);sys.path.insert(0,str(root/'source'))
        from openvoice.models import SynthesizerTrn
        from openvoice.mel_processing import spectrogram_torch
        config=json.loads((root/'models/converter.json').read_bytes());data=config['data']
        model=SynthesizerTrn(0,data['filter_length']//2+1,n_speakers=data['n_speakers'],**config['model'])
        model.load_state_dict(torch.load(root/'models/converter.pth',map_location='cpu',weights_only=True)['model'])
        model.eval();rate=int(data['sampling_rate'])
        for segment in request['segments']:
            start=max(0,float(segment['start']));end=min(len(mono)/sr,float(segment['end']))
            if end-start<.5:continue
            samples=torch.from_numpy(np.ascontiguousarray(mono[int(start*sr):int(end*sr)]))
            samples=torchaudio.functional.resample(samples,sr,rate)
            with torch.inference_mode():
                spec=spectrogram_torch(samples.unsqueeze(0),data['filter_length'],rate,
                    data['hop_length'],data['win_length'],center=False)
                embedding=model.ref_enc(spec.transpose(1,2)).squeeze().numpy()
            norm=float(np.linalg.norm(embedding))
            if norm>0:result['speakers'].append({'start':start,'end':end,'embedding':(embedding/norm).tolist()})
    Path(request['outputPath']).write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':main()
