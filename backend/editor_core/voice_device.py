"""Probe CUDA in the voice runtime, asynchronously and without loading models."""
import json
import os
import subprocess
import threading
import time

from .owned_process import TreeProcess

COMMAND='import json,torch;print(json.dumps(dict(cudaAvailable=torch.cuda.is_available(),deviceCount=torch.cuda.device_count(),cpuAvailable=bool(torch.ones(1).sum().item()==1))))'


class VoiceDeviceProbe:
    def __init__(self,service,python):
        self.service,self.python=service,str(python)
        self.lock=threading.RLock();self.done=threading.Event();self.thread=None;self.checked=None
        self.state=dict(available=False,state='unknown',reason='Dispositivo da voz ainda não verificado.')

    def read(self,*,wait=False,refresh=False):
        with self.lock:
            if self.service._closing:return dict(available=False,state='unavailable',reason='Editor encerrando.')
            if (self.thread is None or not self.thread.is_alive()) and (refresh or self.checked is None or time.monotonic()-self.checked>60):
                self.state=dict(available=False,state='checking',reason='Verificando CUDA no motor de voz em segundo plano.')
                self.done.clear();self.thread=threading.Thread(target=self._probe,name='pvs-voice-device',daemon=True)
                try:self.thread.start()
                except RuntimeError:
                    self.state=dict(available=False,state='unavailable',reason='Não foi possível iniciar a verificação do dispositivo.')
                    self.checked=time.monotonic();self.done.set()
        if wait:self.done.wait(16)
        with self.lock:return dict(self.state)

    def _probe(self):
        process=None;token=None;available=False;cpu_available=False;cuda_available=None;reason='Não foi possível verificar CUDA no motor de voz.'
        try:
            env=dict(os.environ)
            for key in ('PYTHONPATH','PYTHONHOME','TYPESAFE_API_KEY','JEV_API_KEY','HF_TOKEN','HUGGINGFACE_HUB_TOKEN'):
                env.pop(key,None)
            env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONUTF8='1')
            with self.service.process_lock:
                if self.service._closing:return
                process=TreeProcess([self.python,'-c',COMMAND],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                token=self.service.register_auxiliary_process(process)
            stdout,_stderr=process.communicate(timeout=15)
            if process.returncode==0:
                data=json.loads(stdout.decode('utf-8-sig').strip().splitlines()[-1])
                cpu_available=data.get('cpuAvailable') is True
                cuda_available=data.get('cudaAvailable') if isinstance(data.get('cudaAvailable'),bool) else None
                available=data.get('cudaAvailable') is True and int(data.get('deviceCount') or 0)>0 and not self.service._closing
                reason='' if available else 'CUDA está indisponível neste motor de voz. A síntese neural não pode iniciar neste ambiente.'
        except subprocess.TimeoutExpired:reason='A verificação de CUDA excedeu15s. Atualize para tentar novamente.'
        except (OSError,ValueError,IndexError):pass
        finally:
            if process is not None:
                if process.poll() is None:
                    try:process.kill();process.wait(timeout=5)
                    except (OSError,subprocess.TimeoutExpired):pass
                for pipe in (process.stdout,process.stderr):
                    if pipe:
                        try:pipe.close()
                        except (OSError,ValueError):pass
            if token:self.service.unregister_process(token)
            with self.lock:
                self.state=dict(available=available,state='available' if available else 'unavailable',reason=reason,cpuAvailable=cpu_available,cudaAvailable=cuda_available)
                self.checked=time.monotonic();self.done.set()
