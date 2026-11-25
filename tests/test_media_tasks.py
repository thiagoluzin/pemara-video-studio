"""Atomic preview failure and cancellation of real owned media processes."""
import errno
import json
import os
from pathlib import Path
import wave
import pytest
from engines.media.waveform import ensure_waveform
from engines.media.process import run_media_process,MediaProcessCancelled


def audio(path):
    with wave.open(str(path),'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(8000);out.writeframes(b'\x01\x10'*8000)


@pytest.mark.ffmpeg
def test_waveform_failed_write_preserves_previous_cache_and_removes_partial(tmp_path,monkeypatch):
    source=tmp_path/'voice.wav';audio(source)
    folder=tmp_path/'cache';folder.mkdir();target=folder/'wave.json'
    original=json.dumps({'buckets':2,'peaks':[.25,.75]}).encode();target.write_bytes(original)
    os.utime(target,(1,1))
    write=Path.write_text
    def no_space(path,*args,**kwargs):
        if path.parent==folder:
            write(path,'{partial',encoding='utf-8')
            raise OSError(errno.ENOSPC,'private cache full')
        return write(path,*args,**kwargs)
    monkeypatch.setattr(Path,'write_text',no_space)
    assert ensure_waveform('ffmpeg',source,target,duration=1) is None
    assert target.read_bytes()==original
    assert list(folder.iterdir())==[target]


@pytest.mark.ffmpeg
def test_cancel_reaps_real_ffmpeg_and_cleans_progress_file(tmp_path):
    import time
    from threading import Event
    event=Event();processes=[];progress=[];start=time.monotonic()
    def report(pct):
        progress.append(pct)
        if pct>0:event.set()
    with pytest.raises(MediaProcessCancelled):
        run_media_process(['ffmpeg','-v','error','-re','-f','lavfi','-i','sine=duration=60','-f','null','-'],
            timeout=5,cancel_event=event,progress=report,duration=60,progress_dir=tmp_path,process_started=processes.append)
    assert time.monotonic()-start<4 and processes and processes[0].poll() is not None
    assert any(p>0 for p in progress) and list(tmp_path.iterdir())==[]


@pytest.mark.ffmpeg
def test_timeout_reaps_owned_process(tmp_path):
    import subprocess
    processes=[]
    with pytest.raises(subprocess.TimeoutExpired):
        run_media_process(['ffmpeg','-v','error','-re','-f','lavfi','-i','sine=duration=60','-f','null','-'],
            timeout=.25,process_started=processes.append)
    assert processes and processes[0].poll() is not None


@pytest.mark.ffmpeg
def test_corrupt_newer_waveform_is_regenerated_instead_of_reused(tmp_path):
    from engines.media.waveform import read_peaks
    source=tmp_path/'voice.wav';audio(source);target=tmp_path/'wave.json'
    target.write_text('{"peaks":["broken",null]}',encoding='utf-8')
    assert read_peaks(target)==[]
    assert ensure_waveform('ffmpeg',source,target,buckets=12,duration=1)==target
    peaks=read_peaks(target)
    assert len(peaks)==12 and max(peaks)>0
