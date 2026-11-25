"""A compiled encoder is not proof of a usable driver. Probe off the UI thread."""
from __future__ import annotations

import os
import subprocess
import threading
import time


class NvencProbe:
    def __init__(self,service,ffmpeg):
        self.service,self.ffmpeg=service,ffmpeg
        self.lock=threading.RLock();self.done=threading.Event();self.thread=None
        self.state=dict(available=False,state='unknown',reason='Verificação ainda não iniciada.')
        self.checked=None

    def read(self,*,wait=False,refresh=False):
        with self.lock:
            if self.service._closing:
                return dict(available=False,state='unavailable',reason='Editor encerrando.')
            if (self.thread is None or not self.thread.is_alive()) and (refresh or self.checked is None or time.monotonic()-self.checked>60):
                self.done.clear();self.state=dict(available=False,state='checking',reason='Verificando NVENC em segundo plano.')
                self.thread=threading.Thread(target=self._probe,name='pvs-nvenc-capability',daemon=True)
                try:self.thread.start()
                except RuntimeError as exc:
                    self.state=dict(available=False,state='unavailable',reason=str(exc));self.checked=time.monotonic();self.done.set()
        if wait:self.done.wait(9)
        with self.lock:return dict(self.state)

    def _probe(self):
        process=None;token=None;available=False;reason='Verificação interrompida.'
        try:
            command=[self.ffmpeg,'-hide_banner','-v','error','-f','lavfi','-i','color=s=64x64:r=1:d=1',
                     '-frames:v','1','-an','-c:v','h264_nvenc','-f','null','-']
            # Creation and ownership share the shutdown snapshot lock. Otherwise
            # shutdown can miss a child between Popen and registration.
            with self.service.process_lock:
                if self.service._closing:return
                process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                token=self.service.register_auxiliary_process(process)
            _,stderr=process.communicate(timeout=8)
            available=process.returncode==0 and not self.service._closing
            reason='' if available else (stderr.decode('utf-8',errors='replace').strip()[-1600:] or 'NVENC não conseguiu codificar um quadro de verificação.')
        except subprocess.TimeoutExpired:reason='A verificação de NVENC excedeu 8s. Use CPU ou tente novamente.'
        except OSError as exc:reason=str(exc)
        finally:
            if process is not None:
                if process.poll() is None:
                    try:process.kill();process.wait(timeout=3)
                    except (OSError,subprocess.TimeoutExpired):pass
                for stream in (process.stdout,process.stderr):
                    if stream:
                        try:stream.close()
                        except (OSError,ValueError):pass
            if token:self.service.unregister_process(token)
            with self.lock:
                self.state=dict(available=available,state='available' if available else 'unavailable',reason=reason)
                self.checked=time.monotonic();self.done.set()
