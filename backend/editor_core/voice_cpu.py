"""Optional, proven OmniVoice CPU worker and live host-memory admission."""
import ctypes
import json
import os
from pathlib import Path
import threading
from .omnivoice_runtime import sha,VoiceRuntimeError
from .common import EditorSuiteError


def load_cpu_fallback(config,base,config_path):
    entry=config.get('cpuFallback')
    if entry is None:return None
    try:
        if entry['schemaVersion']!=1:raise ValueError('version')
        paths={}
        for key in ('workerPath','validationReportPath'):
            p=Path(entry[key]);p=p if p.is_absolute() else config_path.parent/p
            p=p.resolve(strict=True)
            if not p.is_file() or sha(p)!=entry[key+'Sha256']:raise ValueError(key)
            paths[key]=p
        report=json.loads(paths['validationReportPath'].read_bytes())
        if (report['status']!='cpu_worker_generation_passed' or report['worker_sha256']!=entry['workerPathSha256']
                or report['modelManifestSha256']!=base['modelManifestPathSha256']
                or report['pythonSha256']!=sha(Path(base['pythonPath']))
                or report['workerDevice']!='cpu' or report['workerDtype']!='float32'
                or report['fullDecode'] is not True):raise ValueError('proof')
        output=Path(report['outputPath']);output=output if output.is_absolute() else paths['validationReportPath'].parent/output
        if not output.is_file() or sha(output)!=report['outputSha256']:raise ValueError('output')
        minimum=max(10.0,float(entry.get('minimumFreeRamGb',10)))
        if not 10<=minimum<=1024:raise ValueError('memory')
        return {**entry,**{k:str(p) for k,p in paths.items()},'minimumFreeRamGb':minimum}
    except (KeyError,ValueError,TypeError,OSError) as exc:
        raise VoiceRuntimeError('A alternativa de voz por CPU precisa ser conferida novamente.') from exc


def available_ram_gb():
    if os.name=='nt':
        class Memory(ctypes.Structure):
            _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),*[(name,ctypes.c_ulonglong) for name in ('total','available','pageTotal','pageAvailable','virtualTotal','virtualAvailable','extended')]]
        status=Memory();status.length=ctypes.sizeof(status)
        return status.available/1024**3 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None
    try:return os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')/1024**3
    except (ValueError,OSError,AttributeError):return None


def cpu_admission(runtime,device):
    fallback=runtime.get('cpuFallback')
    if not fallback or not device.get('cpuAvailable') or device.get('cudaAvailable') is not False:
        return None
    free=available_ram_gb();minimum=fallback['minimumFreeRamGb']
    if free is None or free<minimum:
        raise EditorSuiteError('VOICE_CPU_MEMORY','A voz por CPU precisa de mais memória RAM livre. Feche outras tarefas e tente novamente.',503,
                               {'freeRamGb':free,'minimumFreeRamGb':minimum})
    return dict(ready=True,device='cpu',freeRamGb=free,minimumFreeRamGb=minimum)


class CpuMemoryGuard:
    def __init__(self,process):
        self.process=process;self.reason=None;self.stop=threading.Event()
        self.thread=threading.Thread(target=self._watch,name='pvs-voice-cpu-memory',daemon=True);self.thread.start()
    def _watch(self):
        while not self.stop.wait(1):
            free=available_ram_gb()
            if free is not None and free<2 and self.process.poll() is None:
                self.reason='A memória RAM livre ficou baixa; a geração por CPU foi encerrada.'
                self.process.kill();return
    def close(self):
        self.stop.set();self.thread.join(timeout=2)
