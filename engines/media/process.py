"""Bounded, cancellable FFmpeg/FFprobe ownership with file-backed progress."""
from contextlib import contextmanager
from pathlib import Path
import os
import subprocess
import time
import uuid


class MediaProcessCancelled(RuntimeError):
    code='MEDIA_TASK_CANCELLED'


def check_cancelled(event):
    if event is not None and event.is_set():raise MediaProcessCancelled('Processamento de mídia cancelado.')


@contextmanager
def cancellable_lock(lock,event):
    while not lock.acquire(timeout=.1):check_cancelled(event)
    try:
        check_cancelled(event);yield
    finally:lock.release()


def run_media_process(cmd,*,timeout,cancel_event=None,progress=None,duration=0,
                      progress_dir=None,process_started=None,text=False):
    check_cancelled(cancel_event)
    progress_file=None;process=None;last=-1
    if progress is not None and progress_dir is not None:
        progress_file=Path(progress_dir)/f'.media-progress-{uuid.uuid4().hex}.txt'
        cmd=[cmd[0],'-nostats','-progress',str(progress_file),*cmd[1:]]
    def report(value):
        nonlocal last
        value=max(0,min(100,int(value)))
        if progress is not None and value!=last:last=value;progress(value)
    try:
        process=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        if process_started is not None:process_started(process)
        report(0);deadline=time.monotonic()+timeout
        while True:
            check_cancelled(cancel_event)
            if time.monotonic()>=deadline:raise subprocess.TimeoutExpired(cmd,timeout)
            try:out,err=process.communicate(timeout=min(.1,max(.001,deadline-time.monotonic())));break
            except subprocess.TimeoutExpired:
                if progress_file is not None and duration>0:
                    try:
                        with progress_file.open('rb') as stream:
                            stream.seek(max(0,progress_file.stat().st_size-65536))
                            rows=stream.read().decode('utf-8',errors='replace').splitlines()
                        stamp=next(float(line.split('=',1)[1]) for line in reversed(rows) if line.startswith('out_time_us='))
                        report(min(99,stamp/1000000/duration*100))
                    except (OSError,ValueError,StopIteration):pass
        check_cancelled(cancel_event)
        if process.returncode==0:report(100)
        if text:out=out.decode('utf-8',errors='replace');err=err.decode('utf-8',errors='replace')
        return subprocess.CompletedProcess(cmd,process.returncode,out,err)
    finally:
        if process is not None:
            if process.poll() is None:process.kill()
            process.communicate()
        if progress_file is not None:
            try:progress_file.unlink(missing_ok=True)
            except OSError:pass
