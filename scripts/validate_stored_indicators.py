"""Recompute all saved historical indicators without publishing or changing inputs."""
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_active import processed_dir
from src.market_indicators import calculate_market_indicators


def main():
    folder = processed_dir(ROOT)
    out = ROOT / 'report/stock50_preparation_20261120'
    stocks = pd.read_csv(folder / 'market_stock_daily.csv', parse_dates=['tradingDate'])
    saved = pd.read_csv(folder / 'market_indicators_daily.csv', parse_dates=['tradingDate'])
    actual = calculate_market_indicators(stocks)
    order = ['board', 'tradingDate']
    actual = actual.sort_values(order).reset_index(drop=True)
    saved = saved.sort_values(order).reset_index(drop=True)
    pd.testing.assert_frame_equal(actual[order], saved[order])
    eight = ['net_breadth_pct', 'ad_ratio', 'ew_return_pct', 'median_return_pct',
             'avg_absolute_return_pct', 'up_down_value_ratio', 'net_breadth_ma5', 'ad_line']
    fields = eight + ['return_dispersion_pct']
    checks = {}
    for field in fields:
        equal = np.isclose(actual[field], saved[field], equal_nan=True, rtol=1e-10, atol=1e-10)
        checks[field] = {'rows': len(saved), 'mismatches': int((~equal).sum()),
                         'missing_saved': int(saved[field].isna().sum())}
    metadata = json.loads((folder / 'market_regime_methodology.json').read_text(encoding='utf-8'))
    config = metadata['config']
    features = pd.read_csv(folder / 'market_regime_features.csv', parse_dates=['tradingDate'])
    quantile_checks = 0
    for board, group in features.groupby('board'):
        group = group.sort_values('tradingDate').reset_index(drop=True)
        for i, row in group.iterrows():
            past = group.iloc[max(0, i-config['history_window']):i]
            eligible = past[past.coverage_pct.ge(config['min_coverage_pct']) & past.n_valid.ge(config['min_valid_stocks'])]
            for field, prefix in [('net_breadth_pct','breadth'), ('avg_absolute_return_pct','aar'), ('return_dispersion_pct','dispersion')]:
                values = eligible[field].dropna()
                for suffix, q in [('q25',config['low_quantile']), ('q75',config['high_quantile'])]:
                    expected = values.quantile(q) if len(values) >= config['min_history'] else np.nan
                    if not np.isclose(row[prefix+'_'+suffix], expected, equal_nan=True):
                        raise AssertionError('Historical quantile mismatch')
                    quantile_checks += 1
    result = {'status': 'PASS' if all(c['mismatches'] == 0 for c in checks.values()) else 'FAIL',
              'data_dir': str(folder.relative_to(ROOT)), 'rows': len(saved),
              'latest_confirmed_date': str(saved.tradingDate.max().date()),
              'stock_rows': len(stocks), 'eight_indicators': eight, 'additional_indicator': 'return_dispersion_pct',
              'checks': checks, 'notes': ['Full stored panel recomputation using unchanged production formulas.',
                                        'Not a claim that realtime 20/50 stocks supply market-wide indicators.',
                                        'MA5 initial missing values are retained; no filling.'],
              'independent_q25_q75_checks': quantile_checks,
              'source_hashes': {name: hashlib.file_digest((folder/name).open('rb'), 'sha256').hexdigest()
                                for name in ('market_stock_daily.csv', 'market_indicators_daily.csv')}}
    (out / 'historical_indicators.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
