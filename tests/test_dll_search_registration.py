"""Real Windows loader registration in a fresh private subprocess."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name != 'nt', reason='Windows DLL search registration')
def test_repeated_and_concurrent_bootstrap_keeps_one_cookie_and_pyav_imports():
    script = '''
import json
import os
from concurrent.futures import ThreadPoolExecutor
from app import bootstrap

real = os.add_dll_directory
calls = []
def counted(path):
    calls.append(os.path.normcase(os.path.abspath(path)))
    return real(path)
os.add_dll_directory = counted
for _ in range(400):
    bootstrap.ensure_bin_on_path()
with ThreadPoolExecutor(max_workers=8) as pool:
    list(pool.map(lambda _: bootstrap.ensure_bin_on_path(), range(400)))
directory = os.path.normcase(os.path.abspath(str(bootstrap.BIN_DIR)))
assert calls.count(directory) == 1
assert len(bootstrap._DLL_DIRECTORIES) == 1
import av
assert calls.count(directory) == 1
bootstrap._close_dll_directories()
assert bootstrap._DLL_DIRECTORIES == {}
bootstrap.ensure_bin_on_path()
assert calls.count(directory) == 2 and len(bootstrap._DLL_DIRECTORIES) == 1
bootstrap._close_dll_directories()
assert bootstrap._DLL_DIRECTORIES == {}
print(json.dumps({'registered_once': True, 'concurrent_calls': 400, 'serial_calls': 400,
                  'pyav_version': av.__version__, 'close_and_reopen': True}))
'''
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    env.pop('PYTEST_ADDOPTS', None)
    result = subprocess.run([sys.executable, '-c', script], cwd=ROOT, env=env,
                            capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    proof = json.loads(result.stdout)
    assert proof['registered_once'] and proof['close_and_reopen'] and proof['pyav_version']
