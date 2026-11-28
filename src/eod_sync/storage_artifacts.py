"""Immutable file bundles, clean restore and two-channel CAS activation."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
import time
import shutil
from uuid import uuid4

import io
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from src.eod_sync.core import normalize_manifest_dict,normalize_posix_ref,resolve_manifest_path
from src.eod_sync.object_storage import (ObjectValue,StorageConflict,StorageIntegrityError,
    check_condition,json_bytes,put_immutable,sha256)

NAMESPACES={'bootstrap','checkpoints','ledgers','quality','status','logs','historical/releases','provisional/releases'}
LEASE_KEY='status/publisher_lease.json'


def acquire_publisher_lease(store,holder_id: str,*,ttl_seconds: int=1800,now: datetime|None=None) -> dict:
    """Distributed publisher lease using CAS (if_absent / if_match) to prevent concurrent Windows + Cloud publishing (TASK-D04)."""
    if not holder_id or not isinstance(holder_id,str):
        raise ValueError('holder_id must be a non-empty string')
    now_utc=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    expires_at=datetime.fromtimestamp(now_utc.timestamp()+max(60,int(ttl_seconds)),tz=timezone.utc)
    try:
        current=store.get(LEASE_KEY)
        payload=json.loads(current.body)
        cur_holder=payload.get('holder_id')
        cur_exp=datetime.fromisoformat(str(payload.get('expires_at_utc')))
        if not payload.get('released',False) and cur_holder!=holder_id and now_utc<cur_exp:
            raise StorageConflict(f'Active publisher lease owned by {cur_holder} until {cur_exp.isoformat()}')
        expected_etag=current.etag
        if_absent=False
    except FileNotFoundError:
        expected_etag=None
        if_absent=True
    lease_doc={
        'schema_version':1,
        'holder_id':holder_id,
        'acquired_at_utc':now_utc.isoformat(),
        'expires_at_utc':expires_at.isoformat(),
        'released':False,
    }
    res=store.put(LEASE_KEY,json_bytes(lease_doc),if_absent=if_absent,if_match=expected_etag)
    return {'lease':lease_doc,'etag':res.etag}


def release_publisher_lease(store,holder_id: str,expected_etag: str,*,now: datetime|None=None) -> dict:
    """Release an owned distributed publisher lease via CAS."""
    now_utc=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    current=store.get(LEASE_KEY)
    if current.etag!=expected_etag:
        raise StorageConflict('Publisher lease ETag changed before release')
    payload=json.loads(current.body)
    if payload.get('holder_id')!=holder_id:
        raise StorageConflict('Cannot release publisher lease owned by another holder')
    released_doc=dict(payload,released=True,released_at_utc=now_utc.isoformat())
    res=store.put(LEASE_KEY,json_bytes(released_doc),if_match=expected_etag)
    return {'lease':released_doc,'etag':res.etag}


def channel_name(channel):
    if channel not in ('historical','provisional'):raise ValueError('Unknown publication channel')
    return channel


def blob_key(sha):
    if not re.fullmatch('[0-9a-f]{64}',sha):raise StorageIntegrityError('Invalid SHA256')
    return f'objects/sha256/{sha[:2]}/{sha}'


def validate_files(files):
    normalized=normalize_manifest_dict(files)
    names=list(normalized)
    folded=set()
    for name,sha in normalized.items():
        if name.casefold() in folded:raise StorageIntegrityError('Cross-platform file name collision')
        folded.add(name.casefold());blob_key(sha)
        if any(p.casefold() in {'.env','.aws','.git','.codex'} or p.casefold().startswith('.env.') for p in name.split('/')):
            raise StorageIntegrityError('Secret/configuration directory forbidden in bundle')
    for name in names:
        parts=name.split('/')
        if any('/'.join(parts[:i]).casefold() in folded for i in range(1,len(parts))):
            raise StorageIntegrityError('File/directory collision in bundle')
    return normalized


def upload_bundle(store,namespace,bundle_id,root,files,provenance=None,progress=None,*,pack_archive: bool=False):
    if namespace not in NAMESPACES:raise ValueError('Unsupported artifact namespace')
    if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,150}',bundle_id):raise ValueError('Unsafe bundle id')
    root=Path(root).resolve();files=validate_files(files)
    entries=[];sent=set()
    if pack_archive:
        buf=io.BytesIO()
        unique_blobs: dict[str,bytes]={}
        for name,expected in files.items():
            source=resolve_manifest_path(root,name,root)
            body=source.read_bytes()
            if sha256(body)!=expected:raise StorageIntegrityError('Source changed since migration plan')
            key=blob_key(expected)
            if expected not in unique_blobs:
                unique_blobs[expected]=body
            entries.append({'path':name,'sha256':expected,'bytes':len(body),'object_key':key})
            if progress and (len(entries)%250==0 or len(entries)==len(files)):
                progress({'phase':'PACK_OBJECTS','completed':len(entries),'total':len(files)})
        with ZipFile(buf,'w',compression=ZIP_DEFLATED,compresslevel=1,allowZip64=True) as zf:
            for digest_hex,blob_bytes in sorted(unique_blobs.items()):
                zinfo=ZipInfo(filename=blob_key(digest_hex),date_time=(1980,1,1,0,0,0))
                zinfo.compress_type=ZIP_DEFLATED
                zf.writestr(zinfo,blob_bytes,compress_type=ZIP_DEFLATED,compresslevel=1)
        pack_bytes=buf.getvalue()
        pack_sha=sha256(pack_bytes)
        pack_key=blob_key(pack_sha)
        if progress:
            progress({'phase':'UPLOAD_ARCHIVE_PACK','pack_bytes':len(pack_bytes),'unique_blobs':len(unique_blobs)})
        put_immutable(store,pack_key,pack_bytes)
        manifest={'schema_version':1,'namespace':namespace,'bundle_id':bundle_id,
            'archive_pack':{'object_key':pack_key,'sha256':pack_sha,'bytes':len(pack_bytes),'unique_blobs':len(unique_blobs)},
            'files':entries,'file_count':len(entries),'logical_bytes':sum(e['bytes'] for e in entries),
            'provenance':provenance or {}}
    else:
        for name,expected in files.items():
            source=resolve_manifest_path(root,name,root)
            body=source.read_bytes()
            if sha256(body)!=expected:raise StorageIntegrityError('Source changed since migration plan')
            key=blob_key(expected)
            if key not in sent:
                put_immutable(store,key,body);sent.add(key)
            entries.append({'path':name,'sha256':expected,'bytes':len(body),'object_key':key})
            if progress and (len(entries)%250==0 or len(entries)==len(files)):
                progress({'phase':'UPLOAD_OBJECTS','completed':len(entries),'total':len(files)})
        manifest={'schema_version':1,'namespace':namespace,'bundle_id':bundle_id,
            'files':entries,'file_count':len(entries),'logical_bytes':sum(e['bytes'] for e in entries),
            'provenance':provenance or {}}
    body=json_bytes(manifest);key=f'{namespace}/{bundle_id}/storage-manifest.json'
    put_immutable(store,key,body)
    ref={'key':key,'sha256':sha256(body)}
    verify_bundle(store,ref)
    return ref


def read_bundle(store,ref):
    body=store.get(normalize_posix_ref(ref['key'])).body
    if sha256(body)!=ref['sha256']:raise StorageIntegrityError('Bundle manifest checksum mismatch')
    manifest=json.loads(body)
    if manifest.get('schema_version')!=1 or manifest.get('namespace') not in NAMESPACES:
        raise StorageIntegrityError('Unsupported storage manifest schema')
    files=manifest['files']
    normalized=validate_files({e['path']:e['sha256'] for e in files})
    if len(files)!=len(normalized) or len(files)!=manifest['file_count']:
        raise StorageIntegrityError('Duplicate/missing bundle file entry')
    for entry in files:
        if entry['object_key']!=blob_key(entry['sha256']) or not isinstance(entry['bytes'],int) or entry['bytes']<0:
            raise StorageIntegrityError('Invalid content-addressed file reference')
    if sum(e['bytes'] for e in files)!=manifest['logical_bytes']:raise StorageIntegrityError('Manifest size mismatch')
    expected_key=f"{manifest['namespace']}/{manifest['bundle_id']}/storage-manifest.json"
    if normalize_posix_ref(ref['key'])!=expected_key:raise StorageIntegrityError('Manifest identity/key mismatch')
    return manifest


def _load_archive_pack(store,pack_info: dict) -> dict[str,bytes]:
    body=store.get(pack_info['object_key']).body
    if len(body)!=pack_info['bytes'] or sha256(body)!=pack_info['sha256']:
        raise StorageIntegrityError('Archive pack checksum or size mismatch')
    blobs: dict[str,bytes]={}
    with ZipFile(io.BytesIO(body),'r') as zf:
        for name in zf.namelist():
            data=zf.read(name)
            blobs[name]=data
    return blobs


def checked_blob(store,entry,pack_blobs: dict[str,bytes]|None=None):
    if pack_blobs is not None and entry['object_key'] in pack_blobs:
        body=pack_blobs[entry['object_key']]
    else:
        body=store.get(entry['object_key']).body
    if len(body)!=entry['bytes'] or sha256(body)!=entry['sha256']:
        raise StorageIntegrityError('Artifact payload checksum/size mismatch')
    return body


def verify_bundle(store,ref):
    manifest=read_bundle(store,ref);checked={}
    pack_blobs=_load_archive_pack(store,manifest['archive_pack']) if manifest.get('archive_pack') else None
    for entry in manifest['files']:
        if entry['object_key'] not in checked:
            body=checked_blob(store,entry,pack_blobs);checked[entry['object_key']]=len(body)
        elif checked[entry['object_key']]!=entry['bytes']:
            raise StorageIntegrityError('Inconsistent size for identical content hash')
    return manifest


def restore_bundle(store,ref,destination,progress=None):
    """A new runtime root appears only after ALL files validate. Never overlays user data."""
    destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Restore requires a new, isolated runtime directory')
    manifest=read_bundle(store,ref)
    pack_blobs=_load_archive_pack(store,manifest['archive_pack']) if manifest.get('archive_pack') else None
    destination.parent.mkdir(parents=True,exist_ok=True)
    # Keep staging names independent of destination name: repeating a long
    # runtime name can exceed legacy Windows MAX_PATH for valid release files.
    stage=destination.parent/('.restore-'+uuid4().hex[:12])
    stage.mkdir(exist_ok=False)
    restored={};downloaded_bytes=manifest['archive_pack']['bytes'] if manifest.get('archive_pack') else 0;count=0
    for entry in manifest['files']:
        path=resolve_manifest_path(stage,entry['path'],stage)
        if entry['sha256'] in restored:
            body=restored[entry['sha256']].read_bytes()
            if len(body)!=entry['bytes'] or sha256(body)!=entry['sha256']:
                raise StorageIntegrityError('Staged duplicate source checksum mismatch')
        else:
            body=checked_blob(store,entry,pack_blobs)
            if pack_blobs is None:
                downloaded_bytes+=len(body)
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as stream:
            stream.write(body);stream.flush();os.fsync(stream.fileno())
        # Independent physical files: hard links could let later checkpoint writes
        # mutate another restored path, so only verified bytes are reused locally.
        restored.setdefault(entry['sha256'],path)
        count+=1
        if progress and (count%250==0 or count==manifest['file_count']):
            progress({'phase':'RESTORE_FILES','completed':count,'total':manifest['file_count']})
    # Failures preserve an isolated hidden staging directory for audit, never an active partial release.
    if destination.exists():raise FileExistsError('Destination appeared during restore')
    # Windows scanners/indexers can transiently hold a directory handle after
    # thousands of verified file writes. Retry only PermissionError, never
    # overlay a destination that appeared, and keep the staging data on failure.
    for attempt in range(6):
        try:
            os.rename(stage,destination)
            break
        except PermissionError:
            if destination.exists():raise FileExistsError('Destination appeared during restore')
            if attempt==5:raise
            time.sleep(.2*(2**attempt))
    return {'files_restored':manifest['file_count'],'bytes_restored':manifest['logical_bytes'],
        'destination':str(destination),'manifest_sha256':ref['sha256'],'status':'PASS',
        'unique_objects_downloaded':len(restored),'object_bytes_downloaded':downloaded_bytes}


def validate_producer_release(store,ref,channel,legacy_historical=False):
    channel=channel_name(channel);bundle=verify_bundle(store,ref)
    if bundle['namespace']!=channel+'/releases':raise StorageIntegrityError('Channel/bundle namespace mismatch')
    entries={e['path']:e for e in bundle['files']}
    if 'manifest.json' not in entries:raise StorageIntegrityError('Producer release manifest missing')
    pack_blobs=_load_archive_pack(store,bundle['archive_pack']) if bundle.get('archive_pack') else None
    producer=json.loads(checked_blob(store,entries['manifest.json'],pack_blobs))
    validate_producer_contract(bundle,producer,channel,legacy_historical)
    return bundle,producer


def validate_producer_contract(bundle,producer,channel,legacy_historical=False):
    """Shared writer/consumer policy check; the caller verifies artifact bytes."""
    channel=channel_name(channel)
    if bundle['namespace']!=channel+'/releases':raise StorageIntegrityError('Channel/bundle namespace mismatch')
    entries={e['path']:e for e in bundle['files']}
    if producer.get('environment')=='RESEARCH_ONLY' or producer.get('role')=='RESEARCH_ONLY':
        raise StorageIntegrityError('Research candidate is not a publication release')
    if channel=='provisional':
        if producer.get('channel')!='PROVISIONAL' or producer.get('publication_status')!='PROVISIONAL':
            raise StorageIntegrityError('Invalid Provisional producer contract')
        if producer.get('release_id')!=bundle['bundle_id']:
            raise StorageIntegrityError('Producer/transport release identity mismatch')
        quality=producer.get('quality_artifacts_sha256',{})
        mandatory={'coverage_sidecar.csv','scoped_readiness.csv','quarantine_registry.json',
                   'indicator_dependency_map.json','stock_day_resolution.csv','provisional_analytics.csv'}
        if (not mandatory.issubset(quality) or not isinstance(producer.get('ready_scope_indicator_count'),int)
                or producer['ready_scope_indicator_count']<=0 or not producer.get('provisional_sessions')):
            raise StorageIntegrityError('Provisional readiness/quality provenance contract incomplete')
    else:
        if producer.get('channel')=='PROVISIONAL' or producer.get('publication_status')=='PROVISIONAL':
            raise StorageIntegrityError('Provisional may not seed the Historical channel')
        permitted={'PASS','UP_TO_DATE'}
        if legacy_historical:permitted.add('VALIDATED_DERIVED_UPDATE')
        if producer.get('status') not in permitted or producer.get('reasons'):
            raise StorageIntegrityError('Historical producer did not pass its publication policy')
    required=dict(producer.get('output_sha256',{}))
    required.update(producer.get('quality_artifacts_sha256',{}))
    if not required:raise StorageIntegrityError('Producer checksum manifest is empty')
    for name,expected in normalize_manifest_dict(required).items():
        if name not in entries or entries[name]['sha256']!=expected:
            raise StorageIntegrityError('Producer manifest dependency absent or conflicting')


def complete_missing_bundle_files(store,ref,destination):
    """Complete a fresh isolated bootstrap from its channel bundle; never overwrite."""
    destination=Path(destination).resolve();bundle=read_bundle(store,ref);missing=[]
    for entry in bundle['files']:
        path=resolve_manifest_path(destination,entry['path'],destination)
        if path.exists():
            if not path.is_file() or path.stat().st_size!=entry['bytes'] or sha256(path.read_bytes())!=entry['sha256']:
                raise StorageIntegrityError('Existing bootstrap file differs from channel bundle')
        else:missing.append(entry)
    pack=_load_archive_pack(store,bundle['archive_pack']) if missing and bundle.get('archive_pack') else None
    for entry in missing:
        body=checked_blob(store,entry,pack)
        path=resolve_manifest_path(destination,entry['path'],destination)
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as out:
            out.write(body);out.flush();os.fsync(out.fileno())
    return [e['path'] for e in missing]


def ensure_provenance_files(root,release_dir):
    """Restore exact referenced bytes from verified producer outputs, not new prices."""
    from src.eod_sync.core import digest,posix_relpath
    root,release_dir=Path(root).resolve(),Path(release_dir).resolve()
    registry_path=release_dir/'quarantine_registry.json'
    if not registry_path.is_file():return {}
    producer=json.loads((release_dir/'manifest.json').read_bytes())
    registry=json.loads(registry_path.read_bytes())
    sources={expected:resolve_manifest_path(release_dir,name,release_dir)
             for name,expected in normalize_manifest_dict(producer.get('output_sha256',{})).items()}
    restored={}
    prefixes=('data/eod_sync/candidates/','data/eod_sync/research/','data/eod_sync/runs/',
              'data/eod_sync/evidence/','data/eod_sync/releases/','data/eod_sync/provisional/releases/',
              'data/eod_runs/','data/raw/','data/processed/','data/reference/')
    for event in registry.get('events',[])+registry.get('whole_stock_day_events',[]):
        ref,expected=event.get('evidence_reference'),event.get('source_sha256')
        if not ref or not expected:continue
        ref=normalize_posix_ref(ref);validate_files({ref:expected})
        if not ref.startswith(prefixes):raise StorageIntegrityError('Unsafe provenance destination')
        path=resolve_manifest_path(root,ref,root)
        if path.is_file():
            if digest(path)!=expected:raise StorageIntegrityError('Existing provenance checksum mismatch')
        else:
            source=sources.get(expected)
            if source is None or not source.is_file() or digest(source)!=expected:
                raise StorageIntegrityError('Referenced provenance is missing and has no identical producer output')
            path.parent.mkdir(parents=True,exist_ok=True)
            with source.open('rb') as src,path.open('xb') as out:
                shutil.copyfileobj(src,out,1024*1024);out.flush();os.fsync(out.fileno())
            if digest(path)!=expected:raise StorageIntegrityError('Provenance copy checksum mismatch')
        restored[posix_relpath(path,root)]=expected
    return restored


def current_channel(store,channel):
    channel=channel_name(channel)
    try:value=store.get(channel+'/manifests/active.json')
    except FileNotFoundError:return None
    pointer=json.loads(value.body)
    if pointer.get('channel')!=channel:raise StorageIntegrityError('Active channel identity mismatch')
    return value


def commit_channel(store,channel,ref,*,expected_etag,legacy_historical=False):
    """ETag supplied BEFORE publication. No unconditional overwrite or silent CAS retry."""
    channel=channel_name(channel)
    bundle,producer=validate_producer_release(store,ref,channel,legacy_historical)
    current=current_channel(store,channel)
    check_condition(current,expected_etag is None,expected_etag)
    previous=json.loads(current.body) if current else None
    revision=uuid4().hex
    pointer={'schema_version':1,'channel':channel,'revision_id':revision,
        'release_id':producer.get('release_id',bundle['bundle_id']),
        'storage_bundle':ref,'producer_manifest_sha256':next(e['sha256'] for e in bundle['files'] if e['path']=='manifest.json'),
        'committed_at':datetime.now(timezone.utc).isoformat(),
        'previous_revision_id':previous['revision_id'] if previous else None,
        'previous_revision_sha256':sha256(current.body) if current else None,
        'legacy_historical_migration':bool(legacy_historical)}
    body=json_bytes(pointer)
    put_immutable(store,f'{channel}/manifests/revisions/{revision}.json',body)
    reconciled=False
    try:result=store.put(channel+'/manifests/active.json',body,if_absent=expected_etag is None,if_match=expected_etag)
    except Exception:
        # A network response can be lost AFTER an atomic commit. Re-read the exact
        # revision before declaring failure; never retry without the original CAS.
        observed=current_channel(store,channel)
        if observed is None or observed.body!=body:raise
        result=observed;reconciled=True
    return {'pointer':pointer,'etag':result.etag,'version_id':result.version_id,'response_loss_reconciled':reconciled}


def rollback_channel(store,channel,revision_id,*,expected_etag):
    channel=channel_name(channel)
    if not re.fullmatch('[0-9a-f]{32}',revision_id):raise ValueError('Invalid rollback revision id')
    current=current_channel(store,channel)
    check_condition(current,False,expected_etag)
    revision=json.loads(current.body);visited=set()
    while revision['revision_id']!=revision_id:
        identity=revision.get('previous_revision_id')
        if not identity or identity in visited:raise StorageIntegrityError('Rollback target is not a committed ancestor')
        visited.add(identity)
        payload=store.get(f'{channel}/manifests/revisions/{identity}.json').body
        if sha256(payload)!=revision['previous_revision_sha256']:raise StorageIntegrityError('Rollback history checksum mismatch')
        revision=json.loads(payload)
        if revision['channel']!=channel or revision['revision_id']!=identity:
            raise StorageIntegrityError('Rollback revision identity mismatch')
    return commit_channel(store,channel,revision['storage_bundle'],expected_etag=expected_etag,
        legacy_historical=revision.get('legacy_historical_migration',False))
