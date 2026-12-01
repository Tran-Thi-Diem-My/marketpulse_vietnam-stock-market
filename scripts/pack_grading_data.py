"""Pack and restore the minimal processed data bundle for offline/grading Dashboard execution.

No SSI API keys, OAuth tokens, .env files, or raw JSON run archives are ever included.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import sqlite3
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NAME = 'grading_bundle_manifest.json'

HISTORICAL_PROCESSED_FILES = [
    'processed/market_eod_dashboard.csv',
    'processed/market_regimes_daily.csv',
    'processed/market_regime_features.csv',
    'processed/market_regime_methodology.json',
    'processed/market_indicators_daily.csv',
    'processed/market_indicator_methodology.json',
    'processed/market_index_returns.csv',
    'processed/market_index_levels_daily.csv',
    'processed/market_stock_daily.csv',
    'processed/market_ohlcv_full.csv',
    'processed/securities_summary_full.csv',
    'processed/stock_universe.csv',
    'processed/dashboard_data_manifest.json',
    'processed/money_flow/stock_foreign_flow_daily.csv',
    'processed/money_flow/industry_icb1_legacy_flow_daily.csv',
    'manifest.json',
]

PROVISIONAL_FILES = [
    'manifest.json',
    'coverage_sidecar.csv',
    'scoped_readiness.csv',
    'quarantine_registry.json',
    'indicator_dependency_map.json',
    'processed/market_indicators_daily.csv',
]

REMEDIATED_FILES = [
    'manifest.json',
    'scoped_readiness.csv',
    'quarantine_registry.json',
    'processed/market_indicators_daily.csv',
    'eligible_universe/full_vs_eligible_comparison.csv',
    'eligible_universe/eligible_universe_summary.json',
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def safe_rel_posix(path: Path, root: Path) -> str:
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    low = rel.lower()
    if '.env' in low or 'secret' in low or 'token' in low or 'credential' in low:
        raise ValueError(f'Refusing to pack potentially sensitive path: {rel}')
    return rel


def validate_zip_relpath(rel: str) -> PurePosixPath:
    p = PurePosixPath(rel.replace('\\', '/'))
    if p.is_absolute() or '..' in p.parts or not p.parts or ':' in p.parts[0]:
        raise ValueError(f'Unsafe archive path: {rel}')
    if p.parts[0] != 'data' and rel != MANIFEST_NAME:
        raise ValueError(f'Grading bundle may only extract under data/: {rel}')
    return p


def read_pointer_release(root: Path, pointer_rel: str) -> Path | None:
    p = root / pointer_rel
    if not p.is_file():
        return None
    obj = json.loads(p.read_text(encoding='utf-8-sig'))
    rel = str(obj.get('release', '')).replace('\\', '/').strip()
    if not rel:
        return None
    target = (root / rel).resolve()
    if target.is_relative_to(root.resolve()) and target.is_dir():
        return target
    return None


def collect_bundle_paths(root: Path) -> tuple[list[Path], dict]:
    """Gather the exact minimal set of processed files needed for React Dashboard & Streamlit."""
    files: set[Path] = set()
    meta: dict = {}

    # 1. EOD Pointers & Status
    for rel in [
        'data/eod_sync/active.json',
        'data/eod_sync/provisional_active.json',
        'data/eod_sync/session_ledger.json',
        'data/eod_sync/status.json',
        'data/eod_sync/cloud_consumer_status.json',
        'data/processed/dashboard_data_manifest.json',
    ]:
        p = root / rel
        if p.is_file():
            files.add(p.resolve())

    # 2. Active Historical Release (minimal dashboard subset)
    hist_dir = read_pointer_release(root, 'data/eod_sync/active.json')
    if hist_dir is None:
        raise FileNotFoundError('Active historical release not found via data/eod_sync/active.json')
    meta['historical_release'] = hist_dir.relative_to(root).as_posix()
    for rel in HISTORICAL_PROCESSED_FILES:
        p = hist_dir / rel
        if p.is_file():
            files.add(p.resolve())
    idx_raw = hist_dir / 'raw/regime_indices'
    if idx_raw.is_dir():
        for p in sorted(idx_raw.rglob('*.json')):
            if p.is_file():
                files.add(p.resolve())

    # 3. Active Provisional Release + verified previous_release (pack full manifest closure so verify_candidate_manifest passes 100%)
    prov_ptr_path = root / 'data/eod_sync/provisional_active.json'
    prov_dirs: list[Path] = []
    prov_dir = read_pointer_release(root, 'data/eod_sync/provisional_active.json')
    if prov_dir is not None:
        meta['provisional_release'] = prov_dir.relative_to(root).as_posix()
        prov_dirs.append(prov_dir)
    if prov_ptr_path.is_file():
        prev_rel = str(json.loads(prov_ptr_path.read_text(encoding='utf-8-sig')).get('previous_release', '')).replace('\\', '/').strip()
        if prev_rel:
            prev_dir = (root / prev_rel).resolve()
            if prev_dir.is_relative_to(root.resolve()) and prev_dir.is_dir() and prev_dir not in prov_dirs:
                meta['previous_provisional_release'] = prev_dir.relative_to(root).as_posix()
                prov_dirs.append(prev_dir)
    for pdir in prov_dirs:
        prov_manifest_path = pdir / 'manifest.json'
        if prov_manifest_path.is_file():
            files.add(prov_manifest_path.resolve())
            prov_manifest = json.loads(prov_manifest_path.read_text(encoding='utf-8-sig'))
            declared = set(prov_manifest.get('output_sha256', {}).keys()) | set(
                prov_manifest.get('quality_artifacts_sha256', {}).keys()
            )
            for rel in sorted(declared | set(PROVISIONAL_FILES)):
                rel_norm = rel.replace('\\', '/')
                p = (pdir / rel_norm).resolve()
                if p.is_relative_to(pdir.resolve()) and p.is_file():
                    files.add(p)

    # 4. Priority 1-6 Remediation & Parallel Eligible Universe
    rem_dir = root / 'data/eod_sync/remediated/priority_release_20261128'
    if rem_dir.is_dir():
        meta['remediated_release'] = rem_dir.relative_to(root).as_posix()
        for rel in REMEDIATED_FILES:
            p = rem_dir / rel
            if p.is_file():
                files.add(p.resolve())
        latest_sum = root / 'data/eod_sync/remediated/latest_summary.json'
        if latest_sum.is_file():
            files.add(latest_sum.resolve())

    # 5. Intraday VN-Index processed ticks & session reports
    for pattern in ('data/intraday/processed/vnindex_*.csv', 'data/intraday/reports/session_*.json'):
        for p in sorted(root.glob(pattern)):
            if p.is_file():
                files.add(p.resolve())

    # 6. News reports (SQLite DB is snapshotted separately via sqlite3.backup)
    for p in sorted((root / 'data/news/reports').glob('*.json')) if (root / 'data/news/reports').is_dir() else []:
        if p.is_file():
            files.add(p.resolve())

    # 7. VN30 Reference Snapshot
    ref_dir = root / 'data/reference'
    if ref_dir.is_dir():
        for p in sorted(ref_dir.rglob('*')):
            if p.is_file():
                files.add(p.resolve())

    return sorted(files, key=lambda p: p.relative_to(root).as_posix()), meta


def pack_bundle(root: Path, output_zip: Path) -> dict:
    root = root.resolve()
    output_zip = output_zip.resolve()
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    paths, meta = collect_bundle_paths(root)

    entries: list[dict] = []
    logical_bytes = 0

    with TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        sqlite_src = root / 'data/news/market_news.sqlite'
        sqlite_snapshot: Path | None = None
        if sqlite_src.is_file():
            sqlite_snapshot = tmp_dir / 'market_news.sqlite'
            src_conn = sqlite3.connect(sqlite_src)
            dst_conn = sqlite3.connect(sqlite_snapshot)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

        with zipfile.ZipFile(output_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for path in paths:
                rel = safe_rel_posix(path, root)
                validate_zip_relpath(rel)
                digest_hex = sha256_file(path)
                size = path.stat().st_size
                logical_bytes += size
                zf.write(path, arcname=rel)
                entries.append({'path': rel, 'bytes': size, 'sha256': digest_hex})

            if sqlite_snapshot is not None:
                rel = 'data/news/market_news.sqlite'
                digest_hex = sha256_file(sqlite_snapshot)
                size = sqlite_snapshot.stat().st_size
                logical_bytes += size
                zf.write(sqlite_snapshot, arcname=rel)
                entries.append({'path': rel, 'bytes': size, 'sha256': digest_hex})

            manifest = {
                'bundle_type': 'MARKETPULSE_GRADING_DATA_BUNDLE',
                'schema_version': 1,
                'created_at_utc': datetime.now(timezone.utc).isoformat(),
                'contains_secrets': False,
                'file_count': len(entries),
                'logical_bytes': logical_bytes,
                **meta,
                'files': entries,
            }
            zf.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')

    zip_bytes = output_zip.stat().st_size
    zip_sha = sha256_file(output_zip)
    return {
        'status': 'PACKED',
        'bundle_path': str(output_zip),
        'bundle_sha256': zip_sha,
        'file_count': len(entries),
        'logical_mb': round(logical_bytes / (1024 * 1024), 2),
        'compressed_mb': round(zip_bytes / (1024 * 1024), 2),
        'compression_ratio_pct': round((1 - zip_bytes / logical_bytes) * 100, 1) if logical_bytes else 0.0,
        **meta,
    }


def restore_bundle(bundle_zip: Path, target_root: Path) -> dict:
    bundle_zip = bundle_zip.resolve()
    target_root = target_root.resolve()
    if not bundle_zip.is_file():
        raise FileNotFoundError(f'Grading data bundle not found: {bundle_zip}')

    with zipfile.ZipFile(bundle_zip, 'r') as zf:
        if MANIFEST_NAME not in zf.namelist():
            raise ValueError(f'Invalid bundle: missing {MANIFEST_NAME}')
        manifest = json.loads(zf.read(MANIFEST_NAME).decode('utf-8'))
        expected_entries = {e['path']: e for e in manifest.get('files', [])}
        if not expected_entries:
            raise ValueError('Invalid bundle: manifest lists no files')

        restored = 0
        for rel, info in expected_entries.items():
            rel_path = validate_zip_relpath(rel)
            dest = (target_root / Path(*rel_path.parts)).resolve()
            if not dest.is_relative_to(target_root):
                raise ValueError(f'Path escape detected: {rel}')
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = zf.read(rel)
            actual_sha = hashlib.sha256(data).hexdigest()
            if actual_sha != info['sha256'] or len(data) != info['bytes']:
                raise ValueError(f'Integrity check failed for {rel}')
            dest.write_bytes(data)
            restored += 1

    return {
        'status': 'RESTORED_AND_VERIFIED',
        'target_root': str(target_root),
        'files_restored': restored,
        'historical_release': manifest.get('historical_release'),
        'provisional_release': manifest.get('provisional_release'),
        'remediated_release': manifest.get('remediated_release'),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)

    p_pack = sub.add_parser('pack', help='Create marketpulse_grading_data.zip from local processed data')
    p_pack.add_argument('--output', type=Path, default=ROOT / 'marketpulse_grading_data.zip')

    p_restore = sub.add_parser('restore', help='Restore and SHA-256 verify grading data bundle into target directory')
    p_restore.add_argument('--bundle', type=Path, default=ROOT / 'marketpulse_grading_data.zip')
    p_restore.add_argument('--target', type=Path, default=ROOT)

    args = parser.parse_args()
    if args.command == 'pack':
        res = pack_bundle(ROOT, args.output)
    else:
        res = restore_bundle(args.bundle, args.target)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
