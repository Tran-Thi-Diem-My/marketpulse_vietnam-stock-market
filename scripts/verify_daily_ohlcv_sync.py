"""Offline acceptance checks against the stored real SSI run and original history."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_sync.core import atomic_json, digest


def verify(run):
    report = json.loads((run / 'validation.json').read_text(encoding='utf-8'))
    candidate = ROOT / report['candidate']
    checks = {}
    protected = json.loads((ROOT / 'data/eod_sync/protected_source_hashes.json').read_text(encoding='utf-8'))
    checks['original_sources_and_formulas_unchanged'] = all(digest(ROOT / name) == expected for name, expected in protected.items())
    first = json.loads((run / 'first_replay_outputs.json').read_text(encoding='utf-8'))
    checks['replay_csv_sha256_identical'] = first == report['output_sha256']
    checks['candidate_files_match_manifest'] = all(digest(candidate / name) == value for name, value in report['output_sha256'].items())
    prefix_details = {}
    for name in ['market_indicators_daily.csv', 'market_regimes_daily.csv']:
        old = pd.read_csv(ROOT / 'data/processed' / name)
        new = pd.read_csv(candidate / 'processed' / name)
        new = new[new.tradingDate.le(old.tradingDate.max())]
        keys = ['board', 'tradingDate']
        old = old.sort_values(keys).reset_index(drop=True)
        new = new.sort_values(keys).reset_index(drop=True)
        pd.testing.assert_frame_equal(old, new[old.columns], check_dtype=False, rtol=1e-10, atol=1e-10)
        prefix_details[name] = len(old)
    checks['all_legacy_indicators_and_regimes_preserved'] = True
    ohlcv = pd.read_csv(candidate / 'processed/market_ohlcv_full.csv')
    checks['no_duplicate_stock_keys'] = not ohlcv.duplicated(['board', 'symbol', 'tradingDate']).any()
    panel = pd.read_csv(candidate / 'processed/market_stock_daily.csv')
    fpt = panel[panel.board.eq('HOSE') & panel.symbol.eq('FPT') & panel.tradingDate.eq('2026-11-19')].iloc[0]
    summary = json.loads((run / 'raw/summary/FPT_page1.json').read_text(encoding='utf-8'))['response']['data']
    raw = next(row for row in summary if row['tradingDate'].replace('/', '-') == '2026-11-19')
    checks['fpt_matched_value_uses_real_summary'] = float(fpt.totalMatchValue) == float(raw['totalMatchValue'])
    audit = pd.read_csv(run / 'stock_day_audit.csv')
    expected_valid = audit[audit.result.eq('VALID')][['board', 'symbol', 'tradingDate']]
    actual_new = ohlcv[ohlcv.tradingDate.isin(audit.tradingDate.unique())]
    pd.testing.assert_frame_equal(expected_valid.sort_values(list(expected_valid.columns)).reset_index(drop=True),
        actual_new[list(expected_valid.columns)].sort_values(list(expected_valid.columns)).reset_index(drop=True), check_dtype=False)
    checks['no_prices_fabricated_for_absent_stocks'] = True
    daily = pd.read_csv(candidate / 'processed/market_indicators_daily.csv')
    checks['count_invariants_all_history'] = bool((daily.n_up + daily.n_down + daily.n_flat).eq(daily.n_valid).all())
    checks['breadth_range_all_history'] = bool(daily.net_breadth_pct.dropna().between(-100, 100).all())
    indicators = ['net_breadth_pct', 'net_breadth_ma5', 'ad_ratio', 'ad_line', 'median_return_pct',
                  'ew_return_pct', 'avg_absolute_return_pct', 'return_dispersion_pct', 'up_value', 'down_value']
    recent = daily[daily.tradingDate.isin(audit.tradingDate.unique())][['board', 'tradingDate', 'n_total', 'n_valid'] + indicators]
    recent.to_csv(run / 'indicator_snapshots.csv', index=False, encoding='utf-8-sig')
    result = {'verification': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
        'legacy_prefix_rows_compared': prefix_details, 'protected_files': len(protected),
        'stock_rows': len(ohlcv), 'valid_new_stock_days': len(expected_valid),
        'raw_result_counts': {str(k): int(v) for k, v in audit.result.value_counts().items()},
        'candidate': report['candidate'], 'candidate_publication': report['status'], 'reasons': report['reasons'],
        'warning': 'PASS here means offline verification passed. It does not change PARTIAL source completeness or publish the candidate.'}
    atomic_json(run / 'offline_verification.json', result)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, default=ROOT / 'data/eod_sync/runs/2026-11-18_2026-11-19')
    args = parser.parse_args()
    sys.exit(0 if verify(args.run)['verification'] == 'PASS' else 1)
