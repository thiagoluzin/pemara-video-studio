"""Read-only inventory, including ignored files; never traverse reparse points."""
import json
import os
import stat
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/validation/20260926_4k'
OUT.mkdir(parents=True, exist_ok=True)
rows, links = [], []
for base, dirs, files in os.walk(ROOT, followlinks=False):
    for name in list(dirs):
        path = Path(base) / name
        if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            links.append(str(path))
            dirs.remove(name)
    for name in files:
        path = Path(base) / name
        s = path.lstat()
        if s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            links.append(str(path))
            continue
        rows.append({'path': path.relative_to(ROOT).as_posix(), 'bytes': s.st_size,
                     'mtime_ns': s.st_mtime_ns, 'links': s.st_nlink})
summary = defaultdict(lambda: {'bytes': 0, 'files': 0})
for row in rows:
    parts = row['path'].split('/')
    key = '/'.join(parts[:2]) if parts[0] == 'build' else parts[0]
    summary[key]['bytes'] += row['bytes']
    summary[key]['files'] += 1
result = {'root': str(ROOT), 'reparse_points_skipped': links, 'files': rows,
          'summary': dict(sorted(summary.items(), key=lambda item: -item[1]['bytes']))}
(OUT / 'inventory_before.json').write_text(json.dumps(result, indent=2), encoding='utf8')
(OUT / 'git_status_before.txt').write_text(subprocess.check_output(
    ['git', 'status', '--short'], cwd=ROOT, text=True), encoding='utf8')
print(json.dumps({'summary': result['summary'], 'reparse_points': links}, indent=2))
