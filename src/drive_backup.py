"""Versioned backup to a Drive Desktop folder; cloud sync is a separate state.

This is a backup, not a replacement for the EOD publication/CAS store. It never
deletes source files or old backups, and never considers local I/O a cloud receipt.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from src.eod_sync.core import exclusive_lock, normalize_posix_ref, resolve_manifest_path
from src.eod_sync.object_storage import json_bytes, sha256, StorageIntegrityError
from src.eod_sync.storage_artifacts import blob_key, validate_files

ROOTS = ('data', 'src', 'scripts', 'configs', 'docs', 'tests', 'Dashboard', 'infra', 'report')
ROOT_FILES = ('README.md', '.gitignore', 'requirements.txt', 'requirements-eod-lock.txt',
              'requirements-storage-lock.txt', 'pyproject.toml', 'app.py', 'config.py',
              'requirements-dashboard.txt', 'requirements-news.txt', 'requirements-websocket.txt')
EXCLUDED_DIRS = {'.git', '.venv', 'venv', '.tmp', '__pycache__', 'node_modules',
                 'dist', 'build', '.pytest_cache', 'playwright-report', 'test-results',
                 '.aws', '.codex', '.agents'}
POINTERS = ('data/eod_sync/active.json', 'data/eod_sync/provisional_active.json')


def excluded(name):
    value = name.casefold()
    return (value in EXCLUDED_DIRS or value in {'token.json', 'tokens.json', 'service_account.json'}
        or value.startswith('.env') or value.endswith(
        ('.pyc', '.pyo', '.lock', '.tmp', '.part', '.pem', '.key'))
        or any(word in value for word in ('credential', 'secret', 'oauth_token', 'access_token', 'refresh_token')))


def linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)


def inventory(root):
    root = Path(root).resolve()
    paths = []
    for name in ROOTS:
        folder = root / name
        if not folder.exists():
            continue
        if linked(folder):
            raise ValueError('Backup root may not be a link or junction')
        for parent, dirs, files in os.walk(folder, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not excluded(d) and not linked(Path(parent) / d))
            for name in sorted(files):
                path = Path(parent) / name
                if not excluded(name) and not linked(path):
                    paths.append(path)
    paths += [root / n for n in ROOT_FILES if (root / n).is_file() and not linked(root / n)]
    # os.walk is rooted here and every traversed link/junction is excluded above.
    # Avoid resolving the same Windows ancestors tens of thousands of times.
    entries = []
    for path in paths:
        stat = path.stat()
        entries.append({'path': normalize_posix_ref(path.relative_to(root).as_posix()),
                        'bytes': stat.st_size, 'mtime_ns': stat.st_mtime_ns})
    return {'files': entries, 'file_count': len(entries), 'logical_bytes': sum(e['bytes'] for e in entries)}


def hash_file(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


def write_new(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


def capture(root, destination, entry, verified=None):
    source = resolve_manifest_path(root, entry['path'], root)
    if linked(source):
        raise ValueError('Linked source refused')
    before = signature(source)
    if before[0] != entry['bytes']:
        raise StorageIntegrityError('Source changed since inventory')
    expected = hash_file(source)
    if signature(source) != before:
        raise StorageIntegrityError('Source changed while hashing')
    if verified is not None and expected in verified:
        if verified[expected] != before[0]:
            raise StorageIntegrityError('Identical hash with inconsistent size')
        return {'path': entry['path'], 'bytes': before[0], 'sha256': expected}, True
    target = resolve_manifest_path(destination, blob_key(expected), destination)
    if target.exists():
        if hash_file(target) != expected:
            raise StorageIntegrityError('Existing backup blob is corrupt')
        if verified is not None:
            verified[expected] = before[0]
        return {'path': entry['path'], 'bytes': before[0], 'sha256': expected}, True
    partial = destination / 'pending' / (uuid4().hex + '.part')
    partial.parent.mkdir(parents=True, exist_ok=True)
    checksum = hashlib.sha256()
    copied = 0
    with source.open('rb') as src, partial.open('xb') as out:
        while block := src.read(8 * 1024**2):
            checksum.update(block)
            out.write(block)
            copied += len(block)
        out.flush()
        os.fsync(out.fileno())
    if signature(source) != before or copied != before[0]:
        raise StorageIntegrityError('Source changed during backup; no complete snapshot')
    if checksum.hexdigest() != expected or hash_file(partial) != expected:
        raise StorageIntegrityError('Backup write verification failed')
    reused = target.exists()
    if reused:
        if hash_file(target) != expected:
            raise StorageIntegrityError('Existing backup blob is corrupt')
        partial.unlink()  # Only this operation's verified redundant staging file.
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(partial, target)
    if verified is not None:
        verified[expected] = copied
    return {'path': entry['path'], 'bytes': copied, 'sha256': expected}, reused


def pointer_bytes(root):
    return {n: (root / n).read_bytes() if (root / n).exists() else None for n in POINTERS}


def backup(root, destination, progress=None):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    # Do not recursively back up a store placed under any selected source root.
    if destination == root or root.is_relative_to(destination) or any(
            destination.is_relative_to(root / n) for n in ROOTS):
        raise ValueError('Backup destination overlaps selected source data')
    destination.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(destination / '.backup.lock'):
        observed = pointer_bytes(root)
        plan = inventory(root)
        if not plan['file_count']:
            raise ValueError('Empty backup selection refused')
        entries, reused, verified = [], 0, {}
        for index, entry in enumerate(plan['files'], 1):
            value, existing = capture(root, destination, entry, verified)
            entries.append(value)
            reused += existing
            if progress and (index % 500 == 0 or index == plan['file_count']):
                progress({'completed': index, 'total': plan['file_count']})
        if pointer_bytes(root) != observed:
            raise StorageIntegrityError('Active release changed during backup; retry after publication')
        captured = {e['path']: e['sha256'] for e in entries}
        if any(payload is not None and captured.get(name) != sha256(payload) for name, payload in observed.items()):
            raise StorageIntegrityError('Captured active pointer differs from observed release')
        identifier = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid4().hex[:10]
        manifest = {'schema_version': 1, 'backup_id': identifier, 'files': entries,
                    'file_count': len(entries), 'logical_bytes': sum(e['bytes'] for e in entries),
                    'consistency': 'PER_FILE_STABLE_COPY_WITH_UNCHANGED_PUBLICATION_POINTERS',
                    'global_point_in_time_snapshot': False,
                    'cloud_verification': 'NOT_VERIFIED_BY_GOOGLE_API',
                    'created_at_utc': datetime.now(timezone.utc).isoformat()}
        validate_files(captured)
        body = json_bytes(manifest)
        folder = destination / 'snapshots' / identifier
        write_new(folder / 'manifest.json', body)
        write_new(folder / 'COMPLETE.json', json_bytes({'manifest_sha256': sha256(body), 'backup_id': identifier}))
        return {'status': 'LOCAL_BACKUP_VERIFIED_DRIVE_SYNC_PENDING', 'backup_id': identifier,
                'manifest': str(folder / 'manifest.json'), 'file_count': len(entries),
                'logical_bytes': manifest['logical_bytes'], 'reused_blobs': reused,
                'source_deleted': False, 'old_backups_deleted': False, 'cloud_verified': False}


def restore(store, identifier, destination):
    if not identifier or any(c not in '0123456789TZ_abcdef' for c in identifier):
        raise ValueError('Invalid backup id')
    store, destination = Path(store).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError('Restore requires an empty new destination')
    if destination.is_relative_to(store) or store.is_relative_to(destination):
        raise ValueError('Restore cannot overlap the backup store')
    folder = store / 'snapshots' / identifier
    complete = json.loads((folder / 'COMPLETE.json').read_bytes())
    body = (folder / 'manifest.json').read_bytes()
    if sha256(body) != complete['manifest_sha256'] or complete['backup_id'] != identifier:
        raise StorageIntegrityError('Manifest checksum mismatch')
    manifest = json.loads(body)
    if manifest.get('schema_version') != 1 or manifest.get('backup_id') != identifier:
        raise StorageIntegrityError('Manifest identity mismatch')
    entries = manifest['files']
    normalized = validate_files({e['path']: e['sha256'] for e in entries})
    if len(normalized) != len(entries) or len(entries) != manifest['file_count']:
        raise StorageIntegrityError('Duplicate or missing file entries')
    if sum(e['bytes'] for e in entries) != manifest['logical_bytes']:
        raise StorageIntegrityError('Manifest size mismatch')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = destination.parent / ('.drv-' + uuid4().hex[:8])
    stage.mkdir()
    for entry in entries:
        source = resolve_manifest_path(store, blob_key(entry['sha256']), store)
        output = resolve_manifest_path(stage, entry['path'], stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        checksum = hashlib.sha256()
        with source.open('rb') as src, output.open('xb') as out:
            while block := src.read(8 * 1024**2):
                checksum.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if checksum.hexdigest() != entry['sha256'] or output.stat().st_size != entry['bytes']:
            raise StorageIntegrityError('Restore blob corrupt, missing or not synced')
    if destination.exists():
        raise FileExistsError('Restore destination appeared')
    os.rename(stage, destination)
    return {'status': 'RESTORE_VERIFIED', 'files_restored': len(entries), 'destination': str(destination)}
