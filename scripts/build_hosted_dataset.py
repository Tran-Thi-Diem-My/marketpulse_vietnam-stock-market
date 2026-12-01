"""Package only dashboard inputs; never package .env, collectors or SSI credentials."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build(root, destination):
    root, destination = Path(root).resolve(), Path(destination)
    paths = set()
    overrides = {}
    required = {'market_eod_dashboard.csv', 'market_stock_daily.csv', 'securities_summary_full.csv',
                'stock_universe.csv', 'market_regime_methodology.json', 'market_regimes_daily.csv',
                'market_index_returns.csv', 'market_ohlcv_full.csv', 'market_indicators_daily.csv',
                'dashboard_data_manifest.json'}

    def add(pattern):
        paths.update(p for p in root.glob(pattern) if p.is_file())

    for name in ('hose_collection_calendar.json', 'market_news.json'):
        add(f'configs/{name}')
    for name in ('active.json', 'provisional_active.json', 'status.json', 'session_ledger.json'):
        add(f'data/eod_sync/{name}')
    add('data/reference/vn30/*.json')
    add('data/intraday/processed/vnindex_*.csv')
    add('data/news/reports/latest.json')
    # Preserve release manifests and all their hashed outputs, without raw API envelopes.
    releases = set()
    for pointer in ('active.json', 'provisional_active.json'):
        file = root / 'data/eod_sync' / pointer
        if file.exists():
            info = json.loads(file.read_text(encoding='utf-8'))
            release = (root / info['release'].replace('\\', '/')).resolve()
            if not release.is_relative_to(root / 'data/eod_sync'):
                raise ValueError('Release escapes dataset root')
            releases.add(release)
    # Previous provisional releases are used to resolve historical session selection.
    releases.update(p.parent for p in (root / 'data/eod_sync/provisional/releases').glob('*/manifest.json'))
    for release in releases:
        manifest = release / 'manifest.json'
        paths.add(manifest)
        info = json.loads(manifest.read_text(encoding='utf-8'))
        hosted = {**info, 'source_manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest(),
                  'hosting_format': 'DASHBOARD_INPUT_SUBSET_V1'}
        for section in ('output_sha256', 'quality_artifacts_sha256'):
            hosted[section] = {}
            for relative, expected in info.get(section, {}).items():
                file = (release / relative.replace('\\', '/')).resolve()
                if not file.is_relative_to(release) or not file.is_file():
                    raise ValueError('Invalid release output')
                if hashlib.sha256(file.read_bytes()).hexdigest() != expected:
                    raise ValueError(f'Release integrity failure: {file.name}')
                is_provisional = info.get('channel') == 'PROVISIONAL'
                needed = (file.name in {'market_indicators_daily.csv', 'coverage_sidecar.csv', 'scoped_readiness.csv'}
                          if is_provisional else file.name in required)
                if needed:
                    paths.add(file)
                    hosted[section][relative] = expected
        overrides[manifest] = json.dumps(hosted, ensure_ascii=False).encode('utf-8')
        # Only the index response records are needed; never include request headers.
        for file in (release / 'raw/regime_indices').glob('*.json'):
            raw = json.loads(file.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                paths.add(file)
                overrides[file] = json.dumps({'response': raw.get('response', raw)}, ensure_ascii=False).encode('utf-8')
        if info.get('channel') != 'PROVISIONAL':
            for name in ('stock_foreign_flow_daily.csv', 'industry_icb1_legacy_flow_daily.csv'):
                add(release.relative_to(root).as_posix() + '/processed/money_flow/' + name)
    for pattern in ('manifest.json', 'eligible_universe/full_vs_eligible_comparison.csv',
                    'scoped_readiness.csv', 'processed/market_indicators_daily.csv'):
        add('data/eod_sync/remediated/priority_release_20261128/' + pattern)
    # Include the latest preview candidate and its audit; it stays explicitly unconfirmed.
    candidates = sorted((root / 'data/eod_sync/candidates').glob('*/manifest.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    if candidates:
        manifest = candidates[0]
        info = json.loads(manifest.read_text(encoding='utf-8'))
        paths.add(manifest)
        for name in required:
            file = manifest.parent / 'processed' / name
            if file.is_file():
                paths.add(file)
        run = (root / info.get('input_run', '').replace('\\', '/')).resolve()
        if run.is_relative_to(root / 'data/eod_sync/runs') and (run / 'stock_day_audit.csv').is_file():
            paths.add(run / 'stock_day_audit.csv')
    # Legacy fallback is needed only if there is no confirmed release pointer.
    if not (root / 'data/eod_sync/active.json').exists():
        add('data/processed/*.csv')
        add('data/processed/*.json')
        add('data/processed/money_flow/*.csv')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for file in sorted(paths):
            if file in overrides:
                archive.writestr(file.relative_to(root).as_posix(), overrides[file])
            else:
                archive.write(file, file.relative_to(root).as_posix())
        news = root / 'data/news/market_news.sqlite'
        if news.exists():
            copy = destination.parent / 'news-backup.sqlite'
            source, target = sqlite3.connect(f'file:{news.as_posix()}?mode=ro', uri=True), sqlite3.connect(copy)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            archive.write(copy, 'data/news/market_news.sqlite')
    return {'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(), 'bytes': destination.stat().st_size, 'files': len(paths)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='.tmp/hosted/dataset.zip')
    args = parser.parse_args()
    print(json.dumps(build(ROOT, args.output)))
