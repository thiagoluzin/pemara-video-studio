"""Ponte OFM instalada separadamente; credencial permanece no processo Python."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request


def _service_wrapper() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) / 'backend' / 'ofm_service.mjs'
    return Path(__file__).with_name('ofm_service.mjs')


def runtime_config() -> dict:
    supplied = os.environ.get('PVS_OFM_CONFIG')
    root = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
    config = Path(supplied) if supplied else root / 'ofm_runtime.json'
    if not config.is_file():
        raise RuntimeError('A ponte OFM não está instalada nesta pasta do editor.')
    result = json.loads(config.read_text(encoding='utf-8-sig'))
    for name in ('nodePath', 'servicePath'):
        if not Path(result.get(name, '')).is_file():
            raise RuntimeError('Uma dependência da ponte OFM não foi encontrada.')
    if not Path(result['servicePath']).resolve().is_relative_to(Path(result['runtimeRoot']).resolve()):
        raise RuntimeError('Configuração do serviço OFM inválida.')
    if result.get('serviceSha256'):
        if hashlib.sha256(Path(result['servicePath']).read_bytes()).hexdigest() != result['serviceSha256']:
            raise RuntimeError('Os arquivos do serviço OFM foram alterados. Confira a instalação.')
    for patch in result.get('runtimePatches', []):
        path = (Path(result['runtimeRoot']) / patch['path']).resolve()
        if not path.is_relative_to(Path(result['runtimeRoot']).resolve()):
            raise RuntimeError('Manifesto de patches OFM inválido.')
        if hashlib.sha256(path.read_bytes()).hexdigest() != patch['sha256']:
            raise RuntimeError('A correção de encaminhamento OFM não corresponde à instalação validada.')
    return result


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == 'nt':
        from ctypes import wintypes
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        api.OpenProcess.restype = wintypes.HANDLE
        api.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = api.OpenProcess(0x1000, False, pid)
        if not handle:
            # Access denied não prova que o processo morreu.
            return ctypes.get_last_error() == 5
        try:
            code = wintypes.DWORD()
            return not api.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value == 259
        finally:
            api.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _read_state(config: dict) -> dict | None:
    path = Path(config['dataDir']) / 'pemara-service.json'
    if not path.is_file():
        return None
    state = json.loads(path.read_text(encoding='utf-8'))
    if state.get('servicePath') != config['servicePath'] or not _pid_alive(int(state.get('pid', 0))):
        return None
    port = int(state.get('port', 0))
    if not 1 <= port <= 65535:
        return None
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=1) as response:
            health = json.loads(response.read(8192))
        if health.get('service') == 'our-free-model-standalone' and health.get('ok'):
            return state
    except (OSError, ValueError):
        pass
    return None


def ensure_service(*, refresh: bool = True) -> dict:
    config = runtime_config()
    data = Path(config['dataDir']).resolve()
    data.mkdir(parents=True, exist_ok=True)
    state = _read_state(config)
    process = None
    if state is None:
        lock = data / 'service.lock'
        if lock.is_file():
            lock_state = json.loads(lock.read_text(encoding='utf-8'))
            if _pid_alive(int(lock_state.get('pid', 0))):
                raise RuntimeError('O OFM já está em uso por outra instância. Conecte pelo endereço e chave dessa instância.')
            if lock.is_symlink() or lock.resolve().parent != data:
                raise RuntimeError('Arquivo de trava OFM inválido.')
            lock.unlink()
        wrapper = _service_wrapper()
        with (data / 'pemara-service.stdout.log').open('ab') as stdout, (data / 'pemara-service.stderr.log').open('ab') as stderr:
            process = subprocess.Popen(
                [config['nodePath'], str(wrapper), config['servicePath'], str(data), 'online' if refresh else 'offline'],
                cwd=config['runtimeRoot'], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            )
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            state = _read_state(config)
            if state is not None:
                break
            if process.poll() is not None:
                raise RuntimeError('O serviço OFM não iniciou. Consulte o log em dados/ofm.')
            time.sleep(0.1)
        if state is None:
            # Estado incerto: não iniciar outro processo na tentativa seguinte.
            raise RuntimeError('O OFM está iniciando. Aguarde alguns segundos e tente conectar novamente.')
    settings = json.loads((data / 'settings.json').read_text(encoding='utf-8'))
    key = settings.get('forwardKey')
    if not isinstance(key, str) or not key:
        raise RuntimeError('A ponte OFM não forneceu uma chave de conexão.')
    return {'baseUrl': f"http://127.0.0.1:{state['port']}/v1", 'apiKey': key,
            'pid': state['pid'], 'instanceId': state['instanceId']}


def stop_service() -> bool:
    config = runtime_config()
    state = _read_state(config)
    if state is None:
        return False
    data = Path(config['dataDir'])
    (data / 'pemara-stop.json').write_text(json.dumps({'instanceId': state['instanceId']}), encoding='utf-8')
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if not _pid_alive(state['pid']):
            return True
        time.sleep(0.1)
    raise RuntimeError('O OFM ainda está encerrando as requisições. Aguarde antes de tentar novamente.')
