"""Emit an allowlisted Vercel source manifest; never read environment files or data."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
files = []
allowed_roots = {'vercel.json', 'requirements.txt', '.python-version'}
for name in sorted(set(subprocess.check_output(['git', 'ls-files'], cwd=ROOT, text=True).splitlines())
                   | {p.relative_to(ROOT).as_posix() for p in (ROOT / 'api').glob('*')}
                   | allowed_roots):
    file = ROOT / name
    if not file.is_file():
        continue
    include = name in allowed_roots or (name.startswith('src/') and name.endswith('.py')) or name.startswith('api/')
    include |= name.startswith('Dashboard/src/') or name in {
        'Dashboard/package.json', 'Dashboard/package-lock.json', 'Dashboard/index.html',
        'Dashboard/vite.config.ts', 'Dashboard/tsconfig.json'}
    if include and '__pycache__' not in name:
        files.append({'file': name, 'data': file.read_text(encoding='utf-8'), 'encoding': 'utf-8'})
# New shared modules have not been committed yet.
for name in ('src/hosted_dataset.py',):
    if not any(row['file'] == name for row in files):
        files.append({'file': name, 'data': (ROOT / name).read_text(encoding='utf-8'), 'encoding': 'utf-8'})
print(json.dumps(files, ensure_ascii=True))
