"""Inicia/encerra somente a instância OFM gerenciada pelo Pemara."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from ofm_runtime import ensure_service, stop_service  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('action', choices=['start', 'stop'])
args = parser.parse_args()
if args.action == 'stop':
    print(json.dumps({'stopped': stop_service()}))
else:
    result = ensure_service()
    print(json.dumps({'ready': True, 'baseUrl': result['baseUrl']}))
