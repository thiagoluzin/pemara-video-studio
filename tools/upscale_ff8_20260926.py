"""Reproducible 1440p -> UHD workload fixture; original stays untouched."""
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/validation/20260926_4k'
MEDIA = ROOT / 'artifacts/media'
MEDIA.mkdir(parents=True, exist_ok=True)
SOURCE = ROOT / 'FF8 Intro.mp4'
DEST = MEDIA / 'FF8 Intro - 4K60 ampliado de 1440p.mp4'
report = {'source': str(SOURCE), 'output': str(DEST), 'method': 'Lanczos resize; H264 NVENC p7 CQ18; AAC copied', 'native4k': False}

def save():
    (OUT / 'upscale.json').write_text(json.dumps(report, indent=2), encoding='utf8')

def run(name, args):
    start = time.perf_counter()
    with (OUT / (name + '.log')).open('wb') as log:
        result = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT)
    report[name] = {'command': args, 'seconds': round(time.perf_counter()-start, 3), 'exit_code': result.returncode}
    save()
    print(name, report[name]['seconds'], result.returncode, flush=True)
    assert result.returncode == 0, name

ff, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
def metadata(name, path):
    data = json.loads(subprocess.check_output([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
    (OUT / (name + '_ffprobe.json')).write_text(json.dumps(data, indent=2), encoding='utf8')
    return data

with SOURCE.open('rb') as stream:
    report['source_sha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
before = metadata('source', SOURCE)
save()
run('source_decode', [ff, '-v', 'error', '-xerror', '-i', str(SOURCE), '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', '-'])
run('upscale', [ff, '-hide_banner', '-nostdin', '-n', '-i', str(SOURCE), '-map', '0:v:0', '-map', '0:a:0',
    '-vf', 'scale=3840:2160:flags=lanczos', '-c:v', 'h264_nvenc', '-preset', 'p7', '-tune', 'hq',
    '-rc', 'vbr', '-cq', '18', '-b:v', '0', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
    '-fps_mode', 'passthrough', '-c:a', 'copy', '-movflags', '+faststart',
    '-metadata', 'comment=Upscaled from 2560x1440 using Lanczos; not native 4K', str(DEST)])
after = metadata('upscaled', DEST)
video = next(s for s in after['streams'] if s['codec_type'] == 'video')
original_video = next(s for s in before['streams'] if s['codec_type'] == 'video')
assert (video['width'], video['height'], video['avg_frame_rate']) == (3840, 2160, '60/1')
assert video['nb_frames'] == original_video['nb_frames']
assert video['start_time'] == original_video['start_time']
assert abs(float(video['duration']) - float(original_video['duration'])) < 1/60
run('upscaled_decode', [ff, '-v', 'error', '-xerror', '-i', str(DEST), '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', '-'])
audio_hashes = []
for path in (SOURCE, DEST):
    audio_hashes.append(subprocess.check_output([ff, '-v', 'error', '-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 'hash', '-hash', 'sha256', '-']).decode().strip())
assert audio_hashes[0] == audio_hashes[1], audio_hashes
original_audio = next(s for s in before['streams'] if s['codec_type'] == 'audio')
audio = next(s for s in after['streams'] if s['codec_type'] == 'audio')
for key in ('start_time', 'duration', 'sample_rate', 'channels'):
    assert audio[key] == original_audio[key], (key, audio[key], original_audio[key])
with DEST.open('rb') as stream:
    report['output_sha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
with SOURCE.open('rb') as stream:
    assert report['source_sha256'] == hashlib.file_digest(stream, 'sha256').hexdigest()
report.update(ok=True, audio_pcm_hash=audio_hashes[0], frames=video['nb_frames'], output_bytes=DEST.stat().st_size)
save()
print('PASS upscale, complete decode, identical PCM and timestamps', flush=True)
