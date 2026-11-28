"""Read-only F02 checks against saved real data and optional existing cloud bootstrap."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import traceback
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_sync.core import atomic_json, digest, resolve_manifest_path, normalize_posix_ref
from src.eod_active import provisional_base, active_base
from src.eod_sync.object_storage import configured_store
from src.eod_sync.storage_artifacts import current_channel, read_bundle, restore_bundle, validate_producer_contract
from src.eod_sync.scoped_quality import verify_candidate_manifest
from scripts.sync_cloud_to_dashboard import default_cloud_config, sync_cloud_to_dashboard

OUT = ROOT / 'report/eod_stageF_acceptance_20261127'


def local_evidence(root):
    import numpy as np
    import pandas as pd
    hist, prov = active_base(root), provisional_base(root)
    manifest = verify_candidate_manifest(prov)
    producer = json.loads((prov / 'manifest.json').read_text(encoding='utf-8'))
    for folder in (hist, prov):
        meta = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        for name, expected in meta.get('output_sha256', {}).items():
            if digest(resolve_manifest_path(folder, name, folder)) != expected:
                raise ValueError('Saved producer output checksum mismatch')
    daily = pd.read_csv(prov / 'processed/market_indicators_daily.csv')
    if not np.allclose(daily.n_up + daily.n_down + daily.n_flat, daily.n_valid, equal_nan=True):
        raise ValueError('Stored A+D+U count invariant failed')
    expected = 100 * (daily.n_up - daily.n_down) / daily.n_valid.replace(0, float('nan'))
    if not np.allclose(expected, daily.net_breadth_pct, equal_nan=True, rtol=1e-10, atol=1e-10):
        raise ValueError('Saved net breadth differs from recomputation')
    gates = pd.read_csv(prov / 'scoped_readiness.csv')
    mr = gates[gates.indicator.eq('market_regime')]
    if not mr.loc[mr.publication_status.eq('BLOCKED'), 'official_regime_label'].isna().all():
        raise ValueError('Blocked official Regime has a label')
    registry = json.loads((prov / 'quarantine_registry.json').read_text(encoding='utf-8'))
    refs = []
    for event in registry.get('events', []) + registry.get('whole_stock_day_events', []):
        name, expected = event.get('evidence_reference'), event.get('source_sha256')
        if name and expected:
            path = resolve_manifest_path(root, name, root)
            refs.append({'path': name, 'exists': path.is_file(),
                         'sha256_matches': path.is_file() and digest(path) == expected})
    return {'status': 'PASS' if all(r['sha256_matches'] for r in refs) else 'PARTIAL_MISSING_PROVENANCE',
            'historical_release': hist.name, 'provisional_release': prov.name,
            'historical_through': producer.get('confirmed_historical_through'),
            'provisional_dates': producer['provisional_sessions'], 'indicator_rows_checked': len(daily),
            'net_breadth_recompute': 'PASS', 'A_D_U_invariant': 'PASS',
            'blocked_official_regime_labels': 'PASS', 'quality_artifact_checksums': 'PASS',
            'gates': gates.publication_status.value_counts().to_dict(),
            'target_gates': gates[gates.tradingDate.isin(producer['provisional_sessions'])].publication_status.value_counts().to_dict(),
            'quarantine_source_references': refs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cloud-readonly', action='store_true')
    parser.add_argument('--cloud-only', action='store_true', help='Fresh runner: verify cloud without requiring a local dataset')
    parser.add_argument('--reuse-runtime', type=Path, help='Recheck an existing isolated cold restore, then hydrate missing channel artifacts')
    args = parser.parse_args()
    if args.cloud_only and not args.cloud_readonly:
        parser.error('--cloud-only requires --cloud-readonly')
    OUT.mkdir(parents=True, exist_ok=True)
    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(),
              'local': {'status': 'NOT_REQUESTED_FRESH_RUNNER'} if args.cloud_only else local_evidence(ROOT),
              'live_ssi_requests': 0, 'cloud_data_writes': 0, 'production_pointer_updates': 0}
    atomic_json(OUT / 'real_data_evidence.json', report)
    if args.cloud_readonly:
        config = default_cloud_config(ROOT)
        if not config:
            raise RuntimeError('Existing approved cloud connection unavailable')
        config = dict(config, remote_writes_enabled=False, ssi_storage_authorized=False)
        store = configured_store(config)
        if getattr(store, 'allow_remote_write', False):
            raise PermissionError('Stage F cloud probe must be read-only')
        heads = {}
        for channel in ('historical', 'provisional'):
            value = current_channel(store, channel)
            pointer = json.loads(value.body)
            bundle = read_bundle(store, pointer['storage_bundle'])
            heads[channel] = {'pointer': pointer, 'bundle_files': bundle['file_count']}
        pointer = json.loads(store.get('bootstrap/active.json').body)
        runtime = args.reuse_runtime.resolve() if args.reuse_runtime else ROOT / '.tmp' / ('f' + uuid4().hex[:7])
        if not runtime.is_relative_to(ROOT / '.tmp'):
            raise ValueError('Cloud verification runtime must remain isolated under .tmp')
        print('READ_ONLY_CLOUD_BOOTSTRAP_RESTORE', flush=True)
        def progress(value):
            atomic_json(OUT / 'cloud_read_progress.json', value)
        if args.reuse_runtime:
            bundle = read_bundle(store, pointer['bootstrap_bundle'])
            parents = {}
            for entry in bundle['files']:
                parent = Path(normalize_posix_ref(entry['path'])).parent.as_posix()
                if parent not in parents:
                    parents[parent] = runtime if parent == '.' else resolve_manifest_path(runtime,parent,runtime)
            def checked(entry):
                name = Path(normalize_posix_ref(entry['path']))
                path = parents[name.parent.as_posix()] / name.name
                return path.is_file() and path.stat().st_size == entry['bytes'] and digest(path) == entry['sha256']
            with ThreadPoolExecutor(max_workers=4) as pool:
                if not all(pool.map(checked,bundle['files'])):
                    raise ValueError('Reused cold restore differs from cloud bootstrap')
            restored = {'status':'PASS_RECHECKED_COLD_RESTORE','files_restored':bundle['file_count'],
                        'bytes_restored':bundle['logical_bytes'],'destination':str(runtime),
                        'manifest_sha256':pointer['bootstrap_bundle']['sha256']}
        else:
            restored = restore_bundle(store, pointer['bootstrap_bundle'], runtime, progress)
        before_missing = {}
        for channel, folder in [('historical',active_base(runtime)),('provisional',provisional_base(runtime))]:
            producer = json.loads((folder/'manifest.json').read_bytes())
            before_missing[channel] = [name for name in producer.get('output_sha256',{})
                                       if not resolve_manifest_path(folder,name,folder).is_file()]
        progress({'phase':'HYDRATE_CHANNEL_ARTIFACTS','missing_before':before_missing})
        hydration = sync_cloud_to_dashboard(runtime,store=store,repair_missing=True)
        if hydration.get('channel_errors'):
            atomic_json(OUT/'cloud_hydration_error.json',hydration)
            raise ValueError('Read-only channel hydration failed')
        report['cloud'] = {'heads': heads, 'bootstrap_ref': pointer['bootstrap_bundle'],
                           'restore': restored, 'missing_before_hydration':before_missing,
                           'hydration':hydration,'real_restored_data': local_evidence(runtime),
                           'backend': config['backend'], 'allow_remote_write': False}
    atomic_json(OUT / 'real_data_evidence.json', report)
    print(json.dumps({'local': report['local']['status'],
                      'cloud': report.get('cloud', {}).get('real_restored_data', {}).get('status'),
                      'live_ssi_requests': 0, 'cloud_data_writes': 0}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        atomic_json(OUT / 'real_data_error.json', {'error_type': type(exc).__name__, 'status': 'FAIL',
                    'frames': [{'file': Path(f.filename).name, 'function': f.name, 'line': f.lineno}
                               for f in traceback.extract_tb(exc.__traceback__)]})
        raise SystemExit(type(exc).__name__)
