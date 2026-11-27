"""Plan/run versioned Drive Desktop backups and restore into a new directory."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.drive_backup import inventory
from src.drive_archive_backup import backup_archive, restore_archive
from src.eod_sync.core import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'restore'])
    parser.add_argument('--config', type=Path, default=ROOT / 'configs/google_drive_backup.json')
    parser.add_argument('--local-test-store', type=Path, help='Explicit local rehearsal; does not upload to Google')
    parser.add_argument('--backup-id')
    parser.add_argument('--resume-local-archive', type=Path, help='Explicitly verify and finish a closed partial staging ZIP')
    parser.add_argument('--source-hash-index', type=Path, help='Previously measured source SHA256/size/mtime index, only for resume')
    parser.add_argument('--destination', type=Path, help='New restore directory')
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8'))
    status = ROOT / '.tmp/google_drive_backup' / ('rehearsal_status.json' if args.local_test_store else 'status.json')
    if args.action == 'plan':
        result = inventory(ROOT)
        result.update(provider='google_drive_desktop', primary_backup=True,
                      connection='NOT_CONFIGURED' if not config.get('drive_root') else 'PATH_CONFIGURED_CLOUD_UNVERIFIED',
                      remote_upload_performed=False)
        atomic_json(ROOT / '.tmp/google_drive_backup/plan.json', result)
        print(json.dumps({k: v for k, v in result.items() if k != 'files'}))
        return
    if args.local_test_store:
        target = args.local_test_store.resolve()
        if not target.is_relative_to(ROOT / '.tmp'):
            raise ValueError('Local rehearsal must stay under project .tmp')
    else:
        if not config.get('drive_root'):
            atomic_json(status, {'status': 'BLOCKED_DRIVE_CONNECTION_REQUIRED', 'cloud_verified': False})
            raise SystemExit('Set drive_root to the signed-in Google Drive Desktop folder first.')
        drive = Path(config['drive_root'])
        if not drive.is_absolute() or not drive.is_dir():
            atomic_json(status, {'status': 'BLOCKED_DRIVE_NOT_MOUNTED', 'cloud_verified': False})
            raise ValueError('Configured Google Drive folder is not mounted')
        if config['backup_folder'] != 'MarketPulseVietnam_Backup':
            raise ValueError('Use the dedicated project backup folder')
        target = drive / config['backup_folder']
    try:
        if args.action == 'run':
            atomic_json(status, {'status': 'BACKUP_RUNNING', 'cloud_verified': False,
                                 'local_rehearsal': bool(args.local_test_store)})
            def progress(value):
                print(json.dumps(value), flush=True)
                atomic_json(status, dict(value, status='BACKUP_RUNNING', cloud_verified=False,
                                         local_rehearsal=bool(args.local_test_store)))
            index = json.loads(args.source_hash_index.read_text(encoding='utf-8')) if args.source_hash_index else None
            result = backup_archive(ROOT, target, progress, resume_archive=args.resume_local_archive, source_hash_index=index)
            result['local_rehearsal'] = bool(args.local_test_store)
        else:
            if not args.backup_id or not args.destination:
                parser.error('restore requires --backup-id and --destination')
            result = restore_archive(target, args.backup_id, args.destination)
        atomic_json(status, result)
        print(json.dumps(result), flush=True)
    except Exception as exc:
        atomic_json(status, {'status': 'BACKUP_OR_RESTORE_FAILED', 'error_type': type(exc).__name__,
                             'cloud_verified': False})
        raise


if __name__ == '__main__':
    main()
