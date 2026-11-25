"""Isolated Qt decoder latency/throughput; complementary to native UI checks."""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/validation/20260926_4k'
sys.path[:0] = [str(ROOT), str(ROOT/'backend'), str(ROOT/'build/cache_visual_20260924/diagnostics')]
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from desktop.controllers.player_controller import PlayerController
import psutil

app = QGuiApplication.instance() or QGuiApplication([])
player = PlayerController()
player.setMuted(True)
frames, errors = [], []
process = psutil.Process()
player.videoSink.videoFrameChanged.connect(lambda f: frames.append((time.perf_counter(), f.startTime(), f.width(), f.height())) if f.isValid() else None)
player.errorOccurred.connect(errors.append)
report = {'cases': [], 'mode': 'Qt PlayerController file playback with QVideoSink, offscreen; audio muted', 'errors':errors}
def save():
    (OUT/'decoder.json').write_text(json.dumps(report,indent=2),encoding='utf8')

def until(predicate, seconds=20):
    deadline = time.monotonic()+seconds
    while not predicate() and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.003)
    assert predicate(), 'Decoder timed out'

try:
    for name in ('edit_4k','reduced_2','reduced_4','reduced_8'):
        frames.clear()
        start=time.perf_counter()
        assert player.playFile(str(OUT/(name+'.mp4')))
        until(lambda: bool(frames))
        case = {'name':name, 'first_frame_ms':round((frames[0][0]-start)*1000,2), 'dimensions':frames[0][2:], 'seeks':[]}
        report['cases'].append(case)
        player.pause()
        for target in (73,10,148,71.9,76):
            count=len(frames)
            start=time.perf_counter()
            player.seek(round(target*1000))
            until(lambda count=count, target=target: len(frames)>count and abs(frames[-1][1]/1e6-target)<.05)
            case['seeks'].append({'target':target,'frame_pts':frames[-1][1]/1e6,'ms':round((frames[-1][0]-start)*1000,2)})
        player.seek(68000)
        count=len(frames)
        until(lambda count=count:len(frames)>count and abs(frames[-1][1]/1e6-68)<.05)
        frames.clear()
        rss=0
        start=time.perf_counter()
        player.play()
        while time.perf_counter()-start<8:
            app.processEvents()
            rss=max(rss,process.memory_info().rss)
            time.sleep(.003)
        player.pause()
        pts=[row[1] for row in frames]
        gaps=sum(max(0,round((b-a)/1e6*60)-1) for a,b in zip(pts,pts[1:],strict=False))
        case.update(playback_wall_seconds=round(time.perf_counter()-start,3), delivered_frames=len(pts), pts_gap_frames=gaps,
                    peak_rss_bytes=rss, last_position_ms=player.position)
        save()
        print(name,case,flush=True)
        assert not errors, errors
        assert len(pts)>400, case
        player.stop()
    report['ok']=True
    save()
finally:
    player.stop()
    player._player.setSource(QUrl())
    app.processEvents()
