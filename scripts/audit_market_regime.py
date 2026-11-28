"""Read-only audit of stored UNCLASSIFIED regimes and the ALL benchmark gap.

Writes diagnostic files under report/ only. Counterfactuals never replace official data.
"""
import json
from datetime import datetime
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_active import processed_dir
from src.eod_sync.core import atomic_json, digest
from src.market_regime_classifier import RegimeConfig, classify_one

EIGHT = ['net_breadth_pct', 'net_breadth_ma5', 'ad_ratio', 'ad_line', 'median_return_pct',
         'ew_return_pct', 'avg_absolute_return_pct', 'up_down_value_ratio']
PRIMARY = ['coverage_pct', 'n_valid', 'net_breadth_pct', 'median_return_pct', 'ew_return_pct',
           'index_return_pct', 'breadth_q25', 'breadth_q75', 'return_dispersion_pct',
           'dispersion_q25', 'dispersion_q75', 'avg_absolute_return_pct', 'aar_q25', 'liquidity_ratio_20']


def audit(root: Path = ROOT) -> dict:
    processed = processed_dir(root)
    protected = [processed / name for name in ['market_regimes_daily.csv', 'market_regime_features.csv',
                 'market_indicators_daily.csv', 'market_index_returns.csv']]
    protected += [root / 'src/market_regime_classifier.py', root / 'configs/market_regime.json']
    hashes = {str(p.relative_to(root)): digest(p) for p in protected}
    data = pd.read_csv(processed / 'market_regimes_daily.csv')
    cfg = RegimeConfig(**json.loads((root / 'configs/market_regime.json').read_text(encoding='utf-8')))
    records = data.to_dict('records')
    recalculated = [classify_one(row, cfg) for row in records]
    assert all(new['regime'] == old['regime'] and new['classification_reason'] == old['classification_reason']
               for new, old in zip(recalculated, records)), 'Stored labels do not match current classifier'
    unknown = data[data.regime.eq('UNCLASSIFIED')].copy()
    unknown['eight_complete_finite'] = np.isfinite(unknown[EIGHT]).all(axis=1)
    unknown['missing_eight'] = unknown.apply(lambda row: ';'.join(k for k in EIGHT if not np.isfinite(row[k])), axis=1)
    unknown['missing_primary_inputs'] = unknown.apply(lambda row: ';'.join(k for k in PRIMARY if not np.isfinite(row[k])), axis=1)
    hose = data[data.board.eq('HOSE')].set_index('tradingDate')
    counterfactual = []
    for row in data[data.board.eq('ALL')].to_dict('records'):
        trial = dict(row)
        trial['index_return_pct'] = hose.index_return_pct.get(row['tradingDate'], np.nan)
        result = classify_one(trial, cfg)
        counterfactual.append({'tradingDate': row['tradingDate'], 'stored_regime': row['regime'],
            'stored_reason': row['classification_reason'], 'vnindex_return_pct': trial['index_return_pct'],
            'diagnostic_regime': result['regime'], 'diagnostic_reason': result['classification_reason'],
            'contradicting_signals': result['contradicting_signals']})
    latest = data.sort_values('tradingDate').groupby('board', sort=True).tail(1)
    latest_fields = ['board', 'tradingDate', 'regime', 'classification_reason', 'coverage_pct', 'n_valid'] + EIGHT
    latest_fields += ['index_return_pct', 'return_dispersion_pct', 'breadth_q25', 'breadth_q75',
        'dispersion_q25', 'dispersion_q75', 'aar_q25', 'liquidity_ratio_20']
    latest_fields += [name for name in data.columns if name.startswith('candidate_')]
    destination = root / 'report' / ('market_regime_audit_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
    destination.mkdir(parents=True, exist_ok=True)
    unknown.to_csv(destination / 'unclassified_sessions.csv', index=False, encoding='utf-8-sig')
    latest[latest_fields].to_csv(destination / 'latest_confirmed_states.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(counterfactual).to_csv(destination / 'all_vnindex_diagnostic.csv', index=False, encoding='utf-8-sig')
    reasons = unknown.groupby(['board', 'classification_reason']).size().rename('count').reset_index()
    result = {'source': str(processed.relative_to(root)), 'audit_report_dir': str(destination.relative_to(root)), 'end_date': data.tradingDate.max(),
        'scope_sessions': len(data), 'stored_labels_reproduced': len(recalculated), 'unclassified': len(unknown),
        'complete_eight': int(unknown.eight_complete_finite.sum()),
        'complete_nine': int((unknown.eight_complete_finite & np.isfinite(unknown.return_dispersion_pct)).sum()),
        'missing_eight_by_field': {k: int((~np.isfinite(unknown[k])).sum()) for k in EIGHT},
        'reasons': reasons.to_dict('records'),
        'no_rule_match_complete_eight': int((unknown.classification_reason.eq('NO_RULE_MATCH') & unknown.eight_complete_finite).sum()),
        'data_quality_rows': unknown[unknown.classification_reason.eq('DATA_QUALITY')][['board', 'tradingDate', 'coverage_pct', 'n_valid']].to_dict('records'),
        'missing_index_by_board': {str(board): int(group.index_return_pct.isna().sum()) for board, group in data.groupby('board')},
        'all_diagnostic_changed_labels': sum(row['stored_regime'] != row['diagnostic_regime'] for row in counterfactual),
        'all_diagnostic_remaining_unclassified': sum(row['diagnostic_regime'] == 'UNCLASSIFIED' for row in counterfactual),
        'latest_all_diagnostic': counterfactual[-1],
        'protected_sha256': hashes, 'source_files_unchanged': all(digest(root / name) == value for name, value in hashes.items()),
        'note': 'Diagnostic ALL VN-Index classification is not published. Rules, original CSVs and active pointer are not changed.'}
    atomic_json(destination / 'summary.json', result)
    assert result['source_files_unchanged']
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return result


if __name__ == '__main__':
    audit()
