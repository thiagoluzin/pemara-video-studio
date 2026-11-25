"""Small preflight for the separately stored, locally validated VC worker."""
import hashlib
import json
import os
from pathlib import Path
import sys


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def load_runtime():
    install=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2]
    config_path=Path(os.environ.get('PVS_VOICE_CONVERSION_CONFIG') or install/'voice_conversion_runtime.json')
    config=json.loads(config_path.read_bytes())
    assert config['schemaVersion']==1 and config['engine']=='openvoice_v2_hdemucs'
    root=Path(config['runtimeRoot']).resolve(strict=True)
    for name,record in config['validatedFiles'].items():
        path=(root/name).resolve(strict=True)
        assert path.is_relative_to(root) and path.is_file()
        info=path.stat()
        assert info.st_size==record['bytes'] and info.st_mtime_ns==record['mtimeNs']
    assert Path(config['pythonPath']).is_file()
    assert sha(config['workerPath'])==config['workerSha256']
    assert sha(config['validationPath'])==config['validationSha256']
    proof=json.loads(Path(config['validationPath']).read_bytes())
    assert proof['status']=='real_conversion_signal_and_text_passed'
    assert proof['worker_sha256']==config['workerSha256']
    from .conversion_cpu import load_cpu_fallback
    runtime={**config,'configPath':str(config_path.resolve())}
    try:runtime['cpuFallback']=load_cpu_fallback(config,config_path)
    except (OSError,ValueError,KeyError,TypeError,AssertionError):
        runtime.update(cpuFallback=None,cpuFallbackError='A alternativa CPU da conversão precisa ser conferida novamente.')
    return runtime


def runtime_status():
    try:
        load_runtime()
    except (OSError,ValueError,KeyError,TypeError,AssertionError):
        return {'ready':False,'message':'A conversão local de fala precisa de um motor instalado e conferido.'}
    return {'ready':True,'message':'Conversão local PT-BR disponível. Selecione um clipe com uma pessoa falando.'}
