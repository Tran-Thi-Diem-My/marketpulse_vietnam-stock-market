"""F01 regression evidence. No live collection/publication; F04 is excluded."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'report/eod_stageF_acceptance_20261127'


def write(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def raw_metadata():
    result = {}
    bases = ['data/eod_runs', 'data/eod_sync/runs', 'data/intraday/raw',
             'data/intraday/stock_trial_20', 'data/intraday/stock_pilot']
    for base in bases:
        folder = ROOT / base
        if not folder.is_dir():
            continue
        pending = [folder]
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False) and not entry.name.endswith(('.lock', '.tmp', '.log')):
                        st = entry.stat(follow_symlinks=False)
                        result[Path(entry.path).relative_to(ROOT).as_posix()] = [st.st_size, st.st_mtime_ns]
    return result


def snapshot():
    source = {}
    for folder in ['src', 'scripts', 'configs', 'tests', 'docs', 'Dashboard/src', 'Dashboard/tests', '.github']:
        base = ROOT / folder
        for path in base.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix in {'.py', '.ts', '.tsx', '.json', '.md', '.yml', '.ps1'}:
                source[path.relative_to(ROOT).as_posix()] = digest(path)
    for name in ['README.md', '.env.example', 'requirements-eod-lock.txt',
                 'data/eod_sync/active.json', 'data/eod_sync/provisional_active.json']:
        if (ROOT / name).is_file():
            source[name] = digest(ROOT / name)
    write('before.json', {'checked_at_utc': datetime.now(timezone.utc).isoformat(),
                         'source_sha256': source, 'raw_size_mtime': raw_metadata()})
    print(json.dumps({'source_files': len(source), 'scope': 'F01_F02_F03_ONLY_F04_EXCLUDED'}))


def ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from ids(test)
        else:
            yield test.id()


def python_tests():
    os.environ.update(VIETPULSE_CLOUD_AUTOSYNC='false', VIETPULSE_NEWS_AUTOCOLLECT='false')
    external_attempts = []
    def guard(event, args):
        if event == 'socket.connect' and isinstance(args[1], tuple):
            host = str(args[1][0])
            try:
                allowed = ipaddress.ip_address(host).is_loopback
            except ValueError:
                allowed = host == 'localhost'
            if not allowed:
                external_attempts.append(host)
                raise PermissionError('Stage F tests forbid external network connections')
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            flags = args[2] if len(args) > 2 else 0
            if isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                path = Path(os.fsdecode(args[0])).resolve()
                if path.is_relative_to(ROOT / 'data'):
                    raise PermissionError('Stage F tests cannot write production data')
    sys.addaudithook(guard)
    # tests is an existing namespace package (no __init__.py); enumerate every
    # test module instead of unittest.discover's regular-package requirement.
    modules = ['tests.' + p.stem for p in sorted((ROOT / 'tests').glob('test_*.py'))]
    suite = unittest.TestLoader().loadTestsFromNames(modules)
    names = list(ids(suite))
    duplicates = [name for name, count in Counter(names).items() if count > 1]
    if duplicates:
        write('python.json', {'status': 'FAIL_DUPLICATE_TEST_IDS', 'duplicates': duplicates})
        return 1
    started = time.monotonic()
    with (OUT / 'python.log').open('w', encoding='utf-8') as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    report = {'status': 'PASS' if result.wasSuccessful() and not result.skipped and not external_attempts else 'FAIL',
              'tests_run': result.testsRun, 'unique_test_ids': len(set(names)),
              'failures': len(result.failures), 'errors': len(result.errors), 'skipped': len(result.skipped),
              'seconds': round(time.monotonic() - started, 2), 'external_network_attempts': external_attempts,
              'modules': dict(Counter(n.rsplit('.', 2)[0] for n in names)),
              'failed_tests': [t.id() for t, _ in result.failures + result.errors], 'test_ids': names}
    write('python.json', report)
    print(json.dumps({k: v for k, v in report.items() if k not in {'test_ids', 'modules'}}), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['snapshot', 'python'])
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    raise SystemExit(snapshot() if args.action == 'snapshot' else python_tests())
