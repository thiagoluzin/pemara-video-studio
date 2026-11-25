"""Probe, full decode and sampled A/V parity for the actual editor output."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/validation/20260926_4k'
if '--fixed' in sys.argv:
    OUT = OUT / 'audio_fixed_final'
ff, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
report = {'files': [], 'video': [], 'audio': []}
def save():
    (OUT/'media_validation.json').write_text(json.dumps(report, indent=2), encoding='utf8')

def run(args):
    result = subprocess.run(args, capture_output=True, timeout=900)
    assert result.returncode == 0 and not result.stderr.strip(), result.stderr.decode(errors='replace')[-2000:]
    return result.stdout

exports = list((OUT/'exports').glob('*.mp4'))
assert len(exports) == 1, exports
export = exports[0]
paths = [(OUT/'cold_4k.mp4',3840,2160), (OUT/'edit_4k.mp4',3840,2160),
         (OUT/'reduced_2.mp4',1920,1080), (OUT/'reduced_4.mp4',960,540),
         (OUT/'reduced_8.mp4',480,270), (export,3840,2160)]
for path, w, h in paths:
    data = json.loads(run([probe,'-v','error','-show_streams','-show_format','-of','json',str(path)]))
    (OUT/(path.stem+'_probe.json')).write_text(json.dumps(data,indent=2),encoding='utf8')
    v = next(s for s in data['streams'] if s['codec_type']=='video')
    a = next(s for s in data['streams'] if s['codec_type']=='audio')
    assert (v['width'],v['height'],v['avg_frame_rate'],int(v['nb_frames'])) == (w,h,'60/1',9015), v
    assert abs(float(v['duration'])-150.25) < .017
    assert a['channels']==2 and a['sample_rate']=='48000'
    assert abs(float(a['duration'])-150.25) < .04
    run([ff,'-v','error','-xerror','-i',str(path),'-map','0:v:0','-map','0:a:0','-f','null','-'])
    report['files'].append({'path':str(path),'width':w,'height':h,'frames':9015,'decoded':True})
    save()
    print('Decoded', path.name, flush=True)
for seconds in (10, 71.9, 72, 73.9, 75.9, 76, 148):
    reference = None
    for path in [export, OUT/'edit_4k.mp4', OUT/'reduced_2.mp4', OUT/'reduced_4.mp4', OUT/'reduced_8.mp4']:
        raw = run([ff,'-v','error','-ss',str(seconds),'-i',str(path),'-frames:v','6','-vf','scale=480:270','-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
        frames = np.frombuffer(raw,dtype=np.uint8).reshape(-1,270,480,3)
        assert frames.shape == (6,270,480,3)
        if reference is None:
            reference = frames
            continue
        error = float(np.abs(frames.astype(np.int16)-reference.astype(np.int16)).mean(axis=(1,2,3)).max())
        report['video'].append({'file':path.name,'seconds':seconds,'maxFrameMAE':error})
        save()
        assert error < 8, (path,seconds,error)
for seconds in (10,71.5,73.5,75.5,148):
    samples = []
    for path in (OUT/'edit_4k.mp4', export):
        raw = run([ff,'-v','error','-ss',str(seconds),'-i',str(path),'-t','1','-vn','-ac','2','-ar','48000','-f','f32le','pipe:1'])
        samples.append(np.frombuffer(raw,dtype='<f4').reshape(-1,2))
    assert samples[0].shape == samples[1].shape == (48000,2)
    for channel in (0,1):
        a,b = samples[0][:,channel],samples[1][:,channel]
        correlation = float(np.corrcoef(a,b)[0,1])
        rms = float(np.sqrt(np.mean((a-b)**2)))
        report['audio'].append({'seconds':seconds,'channel':channel,'correlation':correlation,'differenceRMS':rms})
        save()
        assert correlation > .98 and rms < .02, (seconds, channel,correlation,rms)
report['ok'] = True
save()
print('PASS full decoding and sampled A/V parity', flush=True)
