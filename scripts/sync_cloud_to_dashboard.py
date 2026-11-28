"""Cloud-to-Dashboard Consumer (TASK-E01 & TASK-E02).

Polls Historical and Provisional active manifests from ObjectStore (GoogleDriveObjectStore / S3ObjectStore / LocalObjectStore),
detects new release IDs, downloads and checksum-verifies release outputs into an isolated staging folder,
and atomically switches active.json / provisional_active.json while preserving the previous valid release and cache on failure.
"""
import argparse
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import shutil
import sys
from uuid import uuid4

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.eod_sync.core import (
    VN,
    atomic_json,
    build_session_ledger,
    digest,
    exclusive_lock,
    posix_relpath,
    resolve_manifest_path,
)
from src.eod_sync.object_storage import configured_store, sha256
from src.eod_sync.scoped_quality import verify_candidate_manifest
from src.eod_sync.storage_artifacts import (current_channel, restore_bundle, read_bundle,
    validate_producer_contract, complete_missing_bundle_files, ensure_provenance_files)


def default_cloud_config(root: Path) -> dict | None:
    load_dotenv(root / '.env')
    approved_path = root / '.tmp/eod_storage_approved_gdrive.json'
    if approved_path.is_file():
        return json.loads(approved_path.read_text(encoding='utf-8'))
    if os.getenv('GDRIVE_FOLDER_ID') and (os.getenv('GDRIVE_REFRESH_TOKEN') or os.getenv('GDRIVE_SERVICE_ACCOUNT_JSON')):
        return {
            'backend': 'google_drive_api',
            'prefix': 'marketpulse',
            'account_configuration_approved': True,
            'remote_writes_enabled': False,
            'ssi_storage_authorized': False,
        }
    return None


def local_release_id(root: Path, channel: str) -> str | None:
    if channel == 'historical':
        p = root / 'data/eod_sync/active.json'
        if not p.is_file():
            return None
        info = json.loads(p.read_text(encoding='utf-8'))
        rel = str(info.get('release', '')).replace('\\', '/')
        return info.get('release_id') or (rel.split('/')[-1] if rel else None)
    p = root / 'data/eod_sync/provisional_active.json'
    if not p.is_file():
        return None
    info = json.loads(p.read_text(encoding='utf-8'))
    rel = str(info.get('release', '')).replace('\\', '/')
    return info.get('release_id') or (rel.split('/')[-1] if rel else None)


def sync_channel_from_store(root: Path, store, channel: str, *, repair_missing=False) -> dict:
    """Download, verify checksums, and atomically switch one channel ('historical' or 'provisional') if cloud has a new release ID."""
    remote_obj = current_channel(store, channel)
    if remote_obj is None:
        return {
            'channel': channel,
            'action': 'NO_REMOTE_MANIFEST',
            'local_release_id': local_release_id(root, channel),
            'remote_release_id': None,
            'updated': False,
        }
    remote_pointer = json.loads(remote_obj.body)
    remote_rel_id = remote_pointer.get('release_id')
    bundle_ref = remote_pointer.get('storage_bundle')
    if not remote_rel_id or not isinstance(bundle_ref, dict):
        raise ValueError(f'Invalid remote {channel} manifest pointer structure')
    if not isinstance(remote_rel_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,150}', remote_rel_id):
        raise ValueError('Unsafe remote release ID')
    expected_manifest_sha = remote_pointer.get('producer_manifest_sha256')
    if not isinstance(expected_manifest_sha, str) or not re.fullmatch(r'[0-9a-f]{64}', expected_manifest_sha):
        raise ValueError('Remote pointer is missing producer SHA256 binding')
    # Fetch metadata, not payloads, when a cached release is unchanged. The same
    # transport identity and producer policy applies to both writer and consumer.
    bundle_manifest = read_bundle(store, bundle_ref)
    if bundle_manifest['namespace'] != channel + '/releases' or bundle_manifest['bundle_id'] != remote_rel_id:
        raise ValueError('Remote release identity/channel binding mismatch')
    manifest_entry = next((e for e in bundle_manifest['files'] if e['path'] == 'manifest.json'), None)
    if manifest_entry is None or manifest_entry['sha256'] != expected_manifest_sha:
        raise ValueError('Producer checksum differs from transport manifest')

    current_local_id = local_release_id(root, channel)
    target_parent = (
        root / 'data/eod_sync/releases'
        if channel == 'historical'
        else root / 'data/eod_sync/provisional/releases'
    )
    target_dir = resolve_manifest_path(target_parent, remote_rel_id, target_parent)
    already_current = current_local_id == remote_rel_id and target_dir.is_dir()

    # New release detected or missing local directory: restore into an isolated staging directory first
    target_parent.mkdir(parents=True, exist_ok=True)
    if not target_dir.exists():
        restore_bundle(store, bundle_ref, target_dir)
    else:
        if repair_missing:
            complete_missing_bundle_files(store, bundle_ref, target_dir)
        # Directory exists from a previous run/download: verify every file checksum against storage bundle
        for entry in bundle_manifest['files']:
            f_path = resolve_manifest_path(target_dir, entry['path'], target_dir)
            if not f_path.is_file() or digest(f_path) != entry['sha256']:
                raise ValueError(f'Existing local directory for {remote_rel_id} failed checksum verification')

    producer_manifest_path = target_dir / 'manifest.json'
    if not producer_manifest_path.is_file():
        raise ValueError(f'Restored {channel} release {remote_rel_id} missing manifest.json')
    actual_manifest_sha = digest(producer_manifest_path)
    if actual_manifest_sha != expected_manifest_sha:
        raise ValueError(f'Producer manifest SHA-256 mismatch for {remote_rel_id}')

    producer = json.loads(producer_manifest_path.read_text(encoding='utf-8'))
    validate_producer_contract(bundle_manifest, producer, channel,
                               legacy_historical=remote_pointer.get('legacy_historical_migration') is True)
    if channel == 'provisional':
        verify_candidate_manifest(target_dir)
    provenance = ensure_provenance_files(root, target_dir)
    if already_current:
        return {'channel': channel, 'action': 'UP_TO_DATE', 'local_release_id': current_local_id,
                'remote_release_id': remote_rel_id, 'revision_id': remote_pointer.get('revision_id'),
                'provenance_files_verified': len(provenance), 'updated': False}
    rel_posix = posix_relpath(target_dir, root)

    if channel == 'historical':
        # Verify all output_sha256 entries
        for rel_file, exp_sha in producer.get('output_sha256', {}).items():
            f_path = resolve_manifest_path(target_dir, rel_file, target_dir)
            if not f_path.is_file() or digest(f_path) != exp_sha:
                raise ValueError(f'Historical output checksum mismatch on {rel_file}')
        latest_date = (
            producer.get('latest_synced_trading_date')
            or producer.get('latest_available_trading_date')
        )
        new_active = {
            'release': rel_posix,
            'release_id': remote_rel_id,
            'latest_synced_trading_date': latest_date,
            'committed_at': remote_pointer.get('committed_at') or datetime.now(timezone.utc).isoformat(),
            'synced_from_cloud_at': datetime.now(timezone.utc).isoformat(),
            'cloud_revision_id': remote_pointer.get('revision_id'),
        }
        atomic_json(root / 'data/eod_sync/active.json', new_active)
    else:
        verify_candidate_manifest(target_dir)
        prev_ptr_path = root / 'data/eod_sync/provisional_active.json'
        prev_ptr = json.loads(prev_ptr_path.read_text(encoding='utf-8')) if prev_ptr_path.is_file() else None
        history_path = root / 'data/eod_sync/provisional/history.json'
        history_data = json.loads(history_path.read_text(encoding='utf-8')) if history_path.is_file() else {'releases': []}
        if prev_ptr and prev_ptr.get('release') and prev_ptr.get('release') != rel_posix:
            history_data['releases'] = [r for r in history_data.get('releases', []) if r.get('release') != prev_ptr['release']]
            history_data['releases'].append(prev_ptr)
            atomic_json(history_path, history_data)

        new_prov_active = {
            'channel': 'PROVISIONAL',
            'release_id': remote_rel_id,
            'release': rel_posix,
            'source_candidate': producer.get('source_candidate'),
            'input_run': producer.get('input_run'),
            'policy_version': producer.get('policy_version', 'EOD_QUALITY_1C_V1'),
            'publication_status': 'PROVISIONAL',
            'confirmed_historical_through': producer.get('confirmed_historical_through'),
            'latest_provisional_trading_date': producer.get('latest_provisional_trading_date'),
            'provisional_sessions': producer.get('provisional_sessions', []),
            'published_at': producer.get('published_at') or remote_pointer.get('committed_at'),
            'manifest_sha256': actual_manifest_sha,
            'previous_release': prev_ptr.get('release') if prev_ptr else None,
            'synced_from_cloud_at': datetime.now(timezone.utc).isoformat(),
            'cloud_revision_id': remote_pointer.get('revision_id'),
        }
        atomic_json(root / 'data/eod_sync/provisional/active.json', new_prov_active)
        atomic_json(root / 'data/eod_sync/provisional_active.json', new_prov_active)

    return {
        'channel': channel,
        'action': 'SWITCHED_TO_NEW_RELEASE',
        'previous_release_id': current_local_id,
        'local_release_id': remote_rel_id,
        'remote_release_id': remote_rel_id,
        'revision_id': remote_pointer.get('revision_id'),
        'manifest_sha256': actual_manifest_sha,
        'updated': True,
    }


def sync_cloud_to_dashboard(root: Path | str, store=None, config: dict | None = None, *, repair_missing=False) -> dict:
    """Synchronize both Historical and Provisional channels from Cloud ObjectStore to local Dashboard runtime (TASK-E01)."""
    root = Path(root).resolve()
    status_file = root / 'data/eod_sync/cloud_consumer_status.json'
    now_iso = datetime.now(timezone.utc).isoformat()
    prev_hist_id = local_release_id(root, 'historical')
    prev_prov_id = local_release_id(root, 'provisional')

    try:
        with exclusive_lock(root / 'data/eod_sync/cloud_consumer.lock'):
            if store is None:
                cfg = config or default_cloud_config(root)
                if not cfg:
                    payload = {
                        'status': 'UNCONFIGURED',
                        'connected': False,
                        'checked_at': now_iso,
                        'historical_release_id': prev_hist_id,
                        'provisional_release_id': prev_prov_id,
                        'error_message': 'Chưa cấu hình kết nối Cloud Object Storage; Dashboard đang dùng dữ liệu local.',
                        'hosting_note': 'EOD pipeline chạy tự động trên GitHub Actions độc lập với laptop; Dashboard local chạy trên laptop và tự động đồng bộ release mới từ Cloud khi mở máy.',
                    }
                    atomic_json(status_file, payload)
                    return payload
                store = configured_store(cfg)

            results, errors = {}, {}
            for channel in ('historical', 'provisional'):
                try:
                    options = {'repair_missing': True} if repair_missing else {}
                    results[channel] = sync_channel_from_store(root, store, channel, **options)
                except Exception as exc:
                    errors[channel] = type(exc).__name__
                    results[channel] = {'channel': channel, 'action': 'ERROR_RETAINED_LOCAL',
                                        'local_release_id': local_release_id(root, channel),
                                        'updated': False, 'error_type': type(exc).__name__}
            hist_res, prov_res = results['historical'], results['provisional']

            if hist_res['updated'] or prov_res['updated']:
                cal_path = root / 'configs/hose_collection_calendar.json'
                if cal_path.is_file():
                    try:
                        cal = json.loads(cal_path.read_text(encoding='utf-8'))
                        build_session_ledger(root, cal, now=datetime.now(VN), persist=True)
                    except Exception:
                        pass

            switched = bool(hist_res['updated'] or prov_res['updated'])
            previous_status = json.loads(status_file.read_text(encoding='utf-8')) if status_file.is_file() else {}
            payload = {
                'status': ('PARTIAL_SYNC_RETAINED_LOCAL' if switched else 'CLOUD_ERROR_RETAINED_LOCAL') if errors else ('SYNCED' if switched else 'UP_TO_DATE'),
                'connected': not bool(errors),
                'checked_at': now_iso,
                'last_successful_sync_at': previous_status.get('last_successful_sync_at') if errors else now_iso,
                'historical': hist_res,
                'provisional': prov_res,
                'historical_release_id': hist_res['local_release_id'],
                'provisional_release_id': prov_res['local_release_id'],
                'any_release_switched': switched,
                'channel_errors': errors,
                'error_message': ('Không thể xác minh/đồng bộ kênh ' + ', '.join(f'{ch} ({kind})' for ch, kind in errors.items()) + '; Dashboard dùng bản cache hợp lệ gần nhất nếu có.') if errors else None,
                'hosting_note': 'EOD pipeline chạy tự động trên GitHub Actions độc lập với laptop; Dashboard local chạy trên laptop và tự động đồng bộ release mới từ Cloud khi mở máy.',
            }
            atomic_json(status_file, payload)
            return payload
    except BlockingIOError:
        existing = json.loads(status_file.read_text(encoding='utf-8')) if status_file.is_file() else {}
        return {
            **existing,
            'status': 'SYNC_IN_PROGRESS',
            'checked_at': now_iso,
        }
    except Exception as exc:
        prev_state = json.loads(status_file.read_text(encoding='utf-8')) if status_file.is_file() else {}
        payload = {
            'status': 'CLOUD_ERROR_RETAINED_LOCAL',
            'connected': False,
            'checked_at': now_iso,
            'last_successful_sync_at': prev_state.get('last_successful_sync_at'),
            'historical_release_id': local_release_id(root, 'historical'),
            'provisional_release_id': local_release_id(root, 'provisional'),
            'any_release_switched': False,
            'error_type': type(exc).__name__,
            'error_message': f'Không thể đồng bộ từ Cloud ({type(exc).__name__}); Dashboard đang giữ nguyên bản phát hành hợp lệ gần nhất.',
            'hosting_note': 'EOD pipeline chạy tự động trên GitHub Actions độc lập với laptop; Dashboard local chạy trên laptop và tự động đồng bộ release mới từ Cloud khi mở máy.',
        }
        atomic_json(status_file, payload)
        return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='Optional storage config JSON path')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text(encoding='utf-8')) if args.config and args.config.is_file() else None
    res = sync_cloud_to_dashboard(args.root, config=cfg)
    print(json.dumps(res, ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
