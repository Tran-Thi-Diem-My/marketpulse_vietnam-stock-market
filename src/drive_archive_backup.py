"""Versioned ZIP64 backups: few large transfers suit Drive Desktop better than tiny blobs."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED
from concurrent.futures import ThreadPoolExecutor
from threading import local as thread_local, Lock

from src.drive_backup import inventory, hash_file, signature, pointer_bytes, write_new, linked, ROOTS
from src.eod_sync.core import exclusive_lock, resolve_manifest_path
from src.eod_sync.object_storage import json_bytes, sha256, StorageIntegrityError
from src.eod_sync.storage_artifacts import validate_files


def archive_manifest(archive):
    value = json.loads(archive.read('_backup_manifest.json'))
    entries = value['files']
    normalized = validate_files({e['path']: e['sha256'] for e in entries})
    names = [i.filename for i in archive.infolist()]
    if (value.get('schema_version') != 1 or len(entries) != len(normalized)
            or len(names) != len(set(names)) or set(names) != set(normalized) | {'_backup_manifest.json'}):
        raise StorageIntegrityError('Invalid archive manifest/file closure')
    return value


def verify_archive(path):
    with ZipFile(path) as archive:
        manifest = archive_manifest(archive)
        for entry in manifest['files']:
            with archive.open(entry['path']) as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != entry['sha256']:
                    raise StorageIntegrityError('Archive entry checksum mismatch')
            if archive.getinfo(entry['path']).file_size != entry['bytes']:
                raise StorageIntegrityError('Archive entry size mismatch')
    return manifest


def verify_partial(root, path, infos, planned, index, progress):
    """Independent read handles allow bounded parallel verification, never writes."""
    parents = {}
    for info in infos:
        parent = Path(info.filename).parent.as_posix()
        if parent not in parents:
            parents[parent] = root if parent == '.' else resolve_manifest_path(root, parent, root)
    state, handles, guard = thread_local(), [], Lock()
    def verify(info):
        if not hasattr(state, 'archive'):
            state.archive = ZipFile(path, 'r')
            with guard:
                handles.append(state.archive)
        with state.archive.open(info) as stream:
            expected = hashlib.file_digest(stream, 'sha256').hexdigest()
        current = planned.get(info.filename)
        if current is None:
            raise StorageIntegrityError('Partial source no longer exists in selection')
        known = index.get(info.filename)
        cached = bool(known and known['bytes'] == current['bytes'] == info.file_size
                      and known['mtime_ns'] == current['mtime_ns'])
        if cached:
            source_hash = known['sha256']
        else:
            relative = Path(info.filename)
            source = parents[relative.parent.as_posix()] / relative.name
            if linked(source):
                raise ValueError('Linked partial source refused')
            before = signature(source)
            source_hash = hash_file(source)
            if signature(source) != before:
                raise StorageIntegrityError('Partial source changed while verifying')
        if source_hash != expected:
            raise StorageIntegrityError('Partial entry does not match source SHA256')
        return {'path': info.filename, 'bytes': info.file_size, 'sha256': expected}, cached
    entries, cached_count = [], 0
    try:
        with ThreadPoolExecutor(max_workers=min(4, len(infos))) as pool:
            for start in range(0, len(infos), 128):
                for offset, (entry, cached) in enumerate(pool.map(verify, infos[start:start + 128]), 1):
                    number = start + offset
                    entries.append(entry)
                    cached_count += cached
                    if progress and (number % 500 == 0 or number == len(infos)):
                        progress({'phase': 'VERIFY_PARTIAL_ARCHIVE', 'completed': number, 'total': len(infos),
                                  'source_hash_cache_hits': cached_count, 'verification_workers': min(4, len(infos))})
    finally:
        for handle in handles:
            handle.close()
    return entries, cached_count


def backup_archive(root, destination, progress=None, *, resume_archive=None, source_hash_index=None):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if destination == root or root.is_relative_to(destination) or any(
            destination.is_relative_to(root / name) for name in ROOTS):
        raise ValueError('Archive store overlaps selected source data')
    destination.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(root / '.tmp/google_drive_backup/archive.lock'):
        pointers = pointer_bytes(root)
        plan = inventory(root)
        if not plan['file_count']:
            raise ValueError('Empty backup refused')
        identifier = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid4().hex[:10]
        staging = root / '.tmp/google_drive_backup/archives'
        staging.mkdir(parents=True, exist_ok=True)
        local = staging / (identifier + '.zip')
        entries, parents, captured_paths = [], {}, set()
        planned = {e['path']: e for e in plan['files']}
        cached_source_checks = 0
        if resume_archive is not None:
            local = Path(resume_archive).resolve()
            if local.parent != staging.resolve() or local.suffix != '.zip':
                raise ValueError('Resume requires a ZIP from this project staging directory')
            identifier = local.stem
            if any(c not in '0123456789TZ_abcdef' for c in identifier):
                raise ValueError('Invalid staged backup id')
            with ZipFile(local, 'r') as preflight:
                if not preflight.infolist() or '_backup_manifest.json' in preflight.namelist():
                    raise StorageIntegrityError('Expected a valid partial ZIP without manifest')
        with ZipFile(local, 'a' if resume_archive else 'x', compression=ZIP_DEFLATED, compresslevel=1, allowZip64=True) as archive:
            if resume_archive:
                infos = archive.infolist()
                if not infos or '_backup_manifest.json' in archive.namelist():
                    raise StorageIntegrityError('Resume requires a closed partial ZIP without completed manifest')
                for info in infos:
                    if info.filename in captured_paths or info.is_dir():
                        raise StorageIntegrityError('Duplicate or directory in partial ZIP')
                    captured_paths.add(info.filename)
                entries, cached_source_checks = verify_partial(root, local, infos, planned, source_hash_index or {}, progress)
                validate_files({e['path']: e['sha256'] for e in entries})
                # An exception during a copy could leave the last member unstable.
                # CRC validates ZIP bytes; compare that last member with stable current
                # source too. Never repair arbitrary bytes or suppress checksum errors.
                last = entries[-1]
                source = resolve_manifest_path(root, last['path'], root)
                before = signature(source)
                if hash_file(source) != last['sha256'] or signature(source) != before:
                    raise StorageIntegrityError('Last partial entry no longer matches a stable source')
            resumed_count = len(entries)
            for index, entry in enumerate(plan['files'], 1):
                if entry['path'] in captured_paths:
                    continue
                relative = Path(entry['path'])
                parent = relative.parent.as_posix()
                if parent not in parents:
                    parents[parent] = root if parent == '.' else resolve_manifest_path(root, parent, root)
                source = parents[parent] / relative.name
                if linked(source):
                    raise ValueError('Linked backup source refused')
                before = signature(source)
                checksum = hashlib.sha256()
                with source.open('rb') as src, archive.open(entry['path'], 'w', force_zip64=True) as out:
                    while chunk := src.read(8 * 1024**2):
                        checksum.update(chunk)
                        out.write(chunk)
                if signature(source) != before:
                    raise StorageIntegrityError('Source changed during archive creation')
                entries.append({'path': entry['path'], 'bytes': before[0], 'sha256': checksum.hexdigest()})
                if progress and (index % 500 == 0 or index == plan['file_count']):
                    progress({'phase': 'CREATE_ARCHIVE', 'completed': index, 'total': plan['file_count']})
            captured = {e['path']: e['sha256'] for e in entries}
            validate_files(captured)
            if pointer_bytes(root) != pointers or any(
                    b is not None and captured.get(n) != sha256(b) for n, b in pointers.items()):
                raise StorageIntegrityError('Publication pointer changed during backup')
            manifest = {'schema_version': 1, 'backup_id': identifier, 'files': entries,
                        'logical_bytes': sum(e['bytes'] for e in entries),
                        'resumed_verified_entries': resumed_count,
                        'resume_source_hashes_from_unchanged_metadata': cached_source_checks,
                        'global_point_in_time_snapshot': False,
                        'consistency': 'PER_FILE_STABLE_WITH_UNCHANGED_PUBLICATION_POINTERS'}
            archive.writestr('_backup_manifest.json', json_bytes(manifest))
        with local.open('rb+') as stream:
            os.fsync(stream.fileno())
        if progress:
            progress({'phase': 'VERIFY_LOCAL_ARCHIVE', 'files': len(entries)})
        verify_archive(local)
        expected = hash_file(local)
        archives = destination / 'archives'
        archives.mkdir(exist_ok=True)
        partial = archives / (identifier + '.zip.part')
        if progress:
            progress({'phase': 'COPY_TO_DRIVE', 'archive_bytes': local.stat().st_size})
        with local.open('rb') as src, partial.open('xb') as out:
            shutil.copyfileobj(src, out, 8 * 1024**2)
            out.flush()
            os.fsync(out.fileno())
        if hash_file(partial) != expected:
            raise StorageIntegrityError('Drive archive checksum mismatch')
        final = archives / (identifier + '.zip')
        os.rename(partial, final)
        receipt = {'schema_version': 1, 'backup_id': identifier, 'archive_sha256': expected,
                   'archive_bytes': final.stat().st_size, 'manifest_sha256': sha256(json_bytes(manifest)),
                   'file_count': len(entries), 'logical_bytes': manifest['logical_bytes'],
                   'status': 'LOCAL_BACKUP_VERIFIED_DRIVE_SYNC_PENDING', 'cloud_verified': False,
                   'archive': str(final), 'source_deleted': False, 'old_backups_deleted': False}
        write_new(archives / (identifier + '.complete.json'), json_bytes(receipt))
        return receipt


def restore_archive(store, identifier, destination):
    if not identifier or any(c not in '0123456789TZ_abcdef' for c in identifier):
        raise ValueError('Invalid backup id')
    store, destination = Path(store).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError('Restore requires a new destination')
    if destination.is_relative_to(store) or store.is_relative_to(destination):
        raise ValueError('Restore cannot overlap backup store')
    folder = store / 'archives'
    receipt = json.loads((folder / (identifier + '.complete.json')).read_bytes())
    path = folder / (identifier + '.zip')
    if receipt['backup_id'] != identifier or hash_file(path) != receipt['archive_sha256']:
        raise StorageIntegrityError('Archive receipt checksum mismatch')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = destination.parent / ('.drv-' + uuid4().hex[:8])
    stage.mkdir()
    with ZipFile(path) as archive:
        manifest = archive_manifest(archive)
        if manifest['backup_id'] != identifier or sha256(json_bytes(manifest)) != receipt['manifest_sha256']:
            raise StorageIntegrityError('Manifest receipt mismatch')
        for entry in manifest['files']:
            target = resolve_manifest_path(stage, entry['path'], stage)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry['path']) as src, target.open('xb') as out:
                shutil.copyfileobj(src, out, 8 * 1024**2)
                out.flush()
                os.fsync(out.fileno())
            if hash_file(target) != entry['sha256'] or target.stat().st_size != entry['bytes']:
                raise StorageIntegrityError('Restored file checksum mismatch')
    if destination.exists():
        raise FileExistsError('Destination appeared during restore')
    os.rename(stage, destination)
    return {'status': 'RESTORE_VERIFIED', 'files_restored': len(manifest['files']), 'destination': str(destination)}
