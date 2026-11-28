"""Four-priority historical review and versioned ALL benchmark migration.

No rule thresholds are fitted or published by this script. --publish commits only
an already validated derived-data generation, retaining every original source.
"""
import argparse
from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import uuid

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_active import active_base
from src.eod_sync.core import atomic_json, digest, exclusive_lock
from src.market_regime_classifier import RegimeConfig, prepare_regime_features, classify_market_regimes, REGIMES
from src.dashboard_data import make_eod_view

POLICY = 'ALL_VNINDEX_HOSE_REFERENCE_V1'
REPORT = ROOT / 'report/market_regime_review_20261119'
KEYS = ['board', 'tradingDate']


def read(folder, name):
    return pd.read_csv(folder / name, parse_dates=['tradingDate'])


def counts(frame, label):
    result = frame.groupby(['board', 'regime']).size().rename('sessions').reset_index()
    result['pct'] = result.sessions / result.board.map(frame.groupby('board').size()) * 100
    result['version'] = label
    return result


def temporal(frame):
    rows = []
    for board, group in frame.groupby('board'):
        labels = group.sort_values('tradingDate').regime.reset_index(drop=True)
        runs = labels.groupby(labels.ne(labels.shift()).cumsum()).size()
        rows.append({'board': board, 'switches': int(labels.iloc[1:].ne(labels.shift().iloc[1:]).sum()),
            'adjacent_pairs': len(labels) - 1, 'median_run_sessions': float(runs.median()),
            'p95_run_sessions': float(runs.quantile(.95)), 'max_run_sessions': int(runs.max())})
    return rows


def rule_diagnostics(old_no_match, new):
    primary = ['index_return_pct','breadth_q25','breadth_q75','return_dispersion_pct',
               'dispersion_q25','dispersion_q75','aar_q25','liquidity_ratio_20']
    result = {'original_no_match_median_zero':int(old_no_match.median_return_pct.eq(0).sum()),
        'original_no_match_index_positive':int(old_no_match.index_return_pct.gt(0).sum()),
        'original_no_match_all_primary_inputs_finite':int(np.isfinite(old_no_match[primary]).all(axis=1).sum()),
        'original_no_match_flat_share_quantiles':(old_no_match.n_flat/old_no_match.n_valid*100).quantile([.25,.5,.75]).to_dict(),
        'multiple_primary_matches':int(new.matched_rules.fillna('').str.contains(';').sum()),
        'classified_with_contradictions':new[new.regime.ne('UNCLASSIFIED') & new.contradicting_signals.ne('')].groupby('regime').size().to_dict(),
        'classified_counts':new[new.regime.ne('UNCLASSIFIED')].groupby('regime').size().to_dict(),
        'priority_change_resolves_zero_match_cases':False}
    atomic_json(REPORT/'rule_quality_details.json',result)
    return result


def review(base, stage):
    REPORT.mkdir(parents=True, exist_ok=True)
    source, output = base / 'processed', stage / 'processed'
    config = json.loads((ROOT / 'configs/market_regime.json').read_text(encoding='utf-8'))
    cfg = RegimeConfig(**config)
    daily, stocks, indices = (read(source, name) for name in ['market_indicators_daily.csv', 'market_stock_daily.csv', 'market_index_returns.csv'])
    old = read(source, 'market_regimes_daily.csv').sort_values(KEYS).reset_index(drop=True)
    features = prepare_regime_features(daily, stocks, indices, cfg)
    new = classify_market_regimes(features, cfg)
    # Only the ALL benchmark may affect features/rules. Three real boards must be identical.
    shared = [c for c in old if c in new]
    a = old[old.board.ne('ALL')][shared].reset_index(drop=True)
    b = new[new.board.ne('ALL')][shared].replace('', np.nan).reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b, check_dtype=False, rtol=1e-10, atol=1e-10)
    for col in daily.columns:
        if col in features:
            left = daily.sort_values(KEYS)[col].reset_index(drop=True)
            right = features.sort_values(KEYS)[col].reset_index(drop=True)
            # Existing features normalize infinite optional ratios to NaN.
            if pd.api.types.is_numeric_dtype(left):
                left = left.replace([np.inf, -np.inf], np.nan)
            pd.testing.assert_series_equal(left, right, check_dtype=False, check_names=False)
    levels = read(source, 'market_index_levels_daily.csv')
    view = make_eod_view(daily, new, levels, cfg.min_history)
    for name, frame in [('market_regime_features.csv', features), ('market_regimes_daily.csv', new),
                        ('market_eod_dashboard.csv', view),
                        ('market_regime_summary.csv', new.groupby(['board', 'regime', 'classification_reason']).size().rename('sessions').reset_index())]:
        frame.to_csv(output / name, index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    metadata = json.loads((source / 'market_regime_methodology.json').read_text(encoding='utf-8'))
    metadata.update(ALL_benchmark='Same-date VNINDEX return: HOSE reference, not a three-board composite',
                    ALL_indicator_scope='HOSE+HNX+UPCOM', benchmark_policy=POLICY,
                    index_rows_available=int(new.index_return_pct.notna().sum()))
    atomic_json(output / 'market_regime_methodology.json', metadata)

    # Priority 2: original 175 no-match cases; do not mix in newly evaluable ALL cases.
    original_no_match = old[old.classification_reason.eq('NO_RULE_MATCH')].copy()
    diagnostics = rule_diagnostics(original_no_match,new)
    patterns = original_no_match[KEYS + ['net_breadth_pct', 'median_return_pct', 'ew_return_pct', 'index_return_pct',
                    'breadth_q25', 'breadth_q75', 'return_dispersion_pct', 'dispersion_q25', 'dispersion_q75',
                    'avg_absolute_return_pct', 'aar_q25', 'liquidity_ratio_20']].copy()
    patterns['breadth_sign'] = np.select([patterns.net_breadth_pct.lt(-5), patterns.net_breadth_pct.gt(5)], ['NEGATIVE', 'POSITIVE'], 'NEUTRAL')
    patterns['median_sign'] = np.select([patterns.median_return_pct.lt(0), patterns.median_return_pct.gt(0)], ['NEGATIVE', 'POSITIVE'], 'ZERO')
    patterns['ew_sign'] = np.select([patterns.ew_return_pct.lt(0), patterns.ew_return_pct.gt(0)], ['NEGATIVE', 'POSITIVE'], 'ZERO')
    patterns['sell_fails_breadth_q25'] = ~patterns.net_breadth_pct.lt(patterns.breadth_q25)
    patterns['sell_fails_median_negative'] = ~patterns.median_return_pct.lt(0)
    patterns['sell_fails_ew_negative'] = ~patterns.ew_return_pct.lt(0)
    patterns['quiet_fails_liquidity'] = ~patterns.liquidity_ratio_20.lt(cfg.low_liquidity_ratio)
    patterns.to_csv(REPORT / 'original_175_no_rule_match.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    patterns.groupby(['breadth_sign', 'median_sign', 'ew_sign']).size().rename('sessions').reset_index().to_csv(REPORT / 'no_match_indicator_combinations.csv', index=False, encoding='utf-8-sig')

    # Priority 3: independent preceding-observation calculations for every board/date.
    rolling_checks = 0
    for board, group in features.groupby('board'):
        group = group.sort_values('tradingDate').reset_index(drop=True)
        for i, row in group.iterrows():
            past = group.iloc[max(0, i - cfg.history_window):i]
            eligible = past[past.coverage_pct.ge(cfg.min_coverage_pct) & past.n_valid.ge(cfg.min_valid_stocks)]
            for col, prefix in [('net_breadth_pct','breadth'), ('return_dispersion_pct','dispersion'), ('avg_absolute_return_pct','aar')]:
                values = eligible[col].to_numpy(dtype=float)
                values = values[np.isfinite(values)]
                for q, suffix in [(cfg.low_quantile,'q25'), (cfg.high_quantile,'q75')]:
                    expected = np.quantile(values, q) if len(values) >= cfg.min_history else np.nan
                    assert np.isclose(row[f'{prefix}_{suffix}'], expected, equal_nan=True)
                    rolling_checks += 1
            prior20 = group.total_trading_value.iloc[max(0, i-20):i].to_numpy(dtype=float)
            expected = float(np.mean(prior20)) if len(prior20) == 20 and np.isfinite(prior20).all() else np.nan
            assert np.isclose(row.liquidity_ma20_previous, expected, equal_nan=True)
            rolling_checks += 1
    warmup = features[KEYS + ['coverage_pct','breadth_history_count','dispersion_history_count','aar_history_count']].copy()
    check_cols = ['net_breadth_ma5','liquidity_ma20_previous','breadth_q25','breadth_q75','dispersion_q25','dispersion_q75','aar_q25','aar_q75']
    warmup['missing_features'] = features.apply(lambda r: ';'.join(c for c in check_cols if pd.isna(r[c])), axis=1)
    warmup[warmup.missing_features.ne('')].to_csv(REPORT / 'missing_history_windows.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')

    # Fixed history and local perturbations: diagnostics, never a target to maximize coverage.
    sensitivity = []
    trials = [('breadth_neutral_4', replace(cfg, neutral_breadth_pct=4)), ('breadth_neutral_6', replace(cfg, neutral_breadth_pct=6)),
              ('liquidity_075', replace(cfg, low_liquidity_ratio=.75)), ('liquidity_085', replace(cfg, low_liquidity_ratio=.85)),
              ('ew_neutral_008', replace(cfg, neutral_ew_return_pct=.08)), ('ew_neutral_012', replace(cfg, neutral_ew_return_pct=.12))]
    for name, trial_cfg in trials:
        trial = classify_market_regimes(features, trial_cfg)
        sensitivity.append({'trial': name, 'agreement_pct': float(trial.regime.eq(new.regime).mean()*100),
            'unclassified': int(trial.regime.eq('UNCLASSIFIED').sum()), 'changed_labels': int(trial.regime.ne(new.regime).sum())})
    for window in [15,30]:
        trial_cfg = replace(cfg, history_window=window, min_history=window)
        trial = classify_market_regimes(prepare_regime_features(daily, stocks, indices, trial_cfg), trial_cfg)
        sensitivity.append({'trial': f'quantile_history_{window}', 'agreement_pct': float(trial.regime.eq(new.regime).mean()*100),
            'unclassified': int(trial.regime.eq('UNCLASSIFIED').sum()), 'changed_labels': int(trial.regime.ne(new.regime).sum())})
    for low, high in [(.20,.80),(.30,.70)]:
        trial_cfg=replace(cfg,low_quantile=low,high_quantile=high)
        trial=classify_market_regimes(prepare_regime_features(daily,stocks,indices,trial_cfg),trial_cfg)
        sensitivity.append({'trial':f'quantiles_{low}_{high}','agreement_pct':float(trial.regime.eq(new.regime).mean()*100),
            'unclassified':int(trial.regime.eq('UNCLASSIFIED').sum()),'changed_labels':int(trial.regime.ne(new.regime).sum())})
    pd.DataFrame(sensitivity).to_csv(REPORT / 'sensitivity_diagnostics.csv', index=False, encoding='utf-8-sig')
    for pos in [19,20,len(daily.tradingDate.unique())//2,len(daily.tradingDate.unique())-2]:
        cutoff = sorted(daily.tradingDate.unique())[pos]
        prefix = classify_market_regimes(prepare_regime_features(daily[daily.tradingDate.le(cutoff)], stocks[stocks.tradingDate.le(cutoff)], indices[indices.tradingDate.le(cutoff)], cfg), cfg)
        pd.testing.assert_frame_equal(prefix, new[new.tradingDate.le(cutoff)].reset_index(drop=True))

    # Priority 4: distribution, turnover and contradictory confirmations.
    pd.concat([counts(old,'before'),counts(new,'after')]).to_csv(REPORT / 'distribution_before_after.csv', index=False, encoding='utf-8-sig')
    old.merge(new[KEYS + ['regime','classification_reason']], on=KEYS, suffixes=('_before','_after')).to_csv(REPORT / 'session_comparison.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    new[new.contradicting_signals.ne('') & new.regime.ne('UNCLASSIFIED')][KEYS + ['regime','contradicting_signals','supporting_signals']].to_csv(REPORT / 'contradictory_confirmations.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    summary = {'benchmark_policy': POLICY, 'latest_confirmed_date': str(new.tradingDate.max().date()),
        'before_unclassified': int(old.regime.eq('UNCLASSIFIED').sum()), 'after_unclassified': int(new.regime.eq('UNCLASSIFIED').sum()),
        'changed_labels': int(old.regime.ne(new.regime).sum()), 'other_boards_unchanged': True,
        'all_index_rows': int(new[new.board.eq('ALL')].index_return_pct.notna().sum()),
        'original_no_rule_match': len(original_no_match), 'rule_quality': diagnostics,
        'original_no_rule_match_still_unchanged': bool(new.merge(original_no_match[KEYS],on=KEYS).classification_reason.eq('NO_RULE_MATCH').all()),
        'original_no_match_patterns': patterns.groupby(['breadth_sign','median_sign','ew_sign']).size().rename('sessions').reset_index().to_dict('records'),
        'no_match_blockers': {k:int(patterns[k].sum()) for k in patterns if k.startswith(('sell_fails','quiet_fails'))},
        'independent_rolling_checks': rolling_checks, 'causal_prefixes_checked': 4,
        'missing_history_counts': {c:int(features[c].isna().sum()) for c in check_cols},
        'sensitivity': sensitivity, 'temporal_before': temporal(old), 'temporal_after': temporal(new),
        'distribution_after': counts(new,'after').to_dict('records'),
        'latest_states': new[new.tradingDate.eq(new.tradingDate.max())][KEYS + ['regime','classification_reason','contradicting_signals']].to_dict('records'),
        'thresholds_and_priority_changed': False, 'config': config,
        'limitations': ['No external ground-truth labels or out-of-sample predictive validation.',
            'Quiet primary conditions do not require neutral direction; contradictory signals remain visible.',
            'Legacy universe coverage and invalid historical BNW candle are not fixed by a benchmark-only migration.']}
    atomic_json(REPORT / 'summary.json', summary)
    return summary


def stage_build(base, preview=False):
    name = 'all_vnindex_' + ('preview_' if preview else 'confirmed_') + uuid.uuid4().hex[:10]
    stage = ROOT / 'data/eod_sync/candidates' / name
    source_hashes = {str(p.relative_to(base)): digest(p) for p in (base/'processed').rglob('*') if p.is_file()}
    shutil.copytree(base / 'processed', stage / 'processed')
    (stage/'raw').mkdir()
    shutil.copy2(base/'raw/masterdata.csv',stage/'raw/masterdata.csv')
    shutil.copytree(base/'raw/regime_indices', stage/'raw/regime_indices')
    if preview:
        source = stage/'processed'
        cfg=RegimeConfig(**json.loads((ROOT/'configs/market_regime.json').read_text(encoding='utf-8')))
        daily,stock,indices,levels=(read(source,n) for n in ['market_indicators_daily.csv','market_stock_daily.csv','market_index_returns.csv','market_index_levels_daily.csv'])
        features=prepare_regime_features(daily,stock,indices,cfg)
        result=classify_market_regimes(features,cfg)
        for n,f in [('market_regime_features.csv',features),('market_regimes_daily.csv',result),('market_eod_dashboard.csv',make_eod_view(daily,result,levels,cfg.min_history))]:
            f.to_csv(source/n,index=False,encoding='utf-8-sig',date_format='%Y-%m-%d')
        result.groupby(['board','regime','classification_reason']).size().rename('sessions').reset_index().to_csv(source/'market_regime_summary.csv',index=False,encoding='utf-8-sig')
        metadata=json.loads((source/'market_regime_methodology.json').read_text(encoding='utf-8'))
        metadata.update(ALL_benchmark='Same-date VNINDEX return: HOSE reference, not a three-board composite',
                        ALL_indicator_scope='HOSE+HNX+UPCOM',benchmark_policy=POLICY,index_rows_available=int(features.index_return_pct.notna().sum()))
        atomic_json(source/'market_regime_methodology.json',metadata)
        manifest=json.loads((base/'manifest.json').read_text(encoding='utf-8'))
        manifest.update(candidate=str(stage.relative_to(ROOT)), benchmark_policy=POLICY, derived_from=str(base.relative_to(ROOT)))
    else:
        summary=review(base,stage)
        manifest={'status':'VALIDATED_DERIVED_UPDATE','benchmark_policy':POLICY,'baseline':str(base.relative_to(ROOT)),
            'latest_synced_trading_date':summary['latest_confirmed_date'], 'review':str(REPORT.relative_to(ROOT))}
    assert all(digest(base/n)==h for n,h in source_hashes.items())
    changed={'processed/market_regime_features.csv','processed/market_regimes_daily.csv','processed/market_eod_dashboard.csv','processed/market_regime_summary.csv','processed/market_regime_methodology.json'}
    assert all(digest(stage/n)==h for n,h in source_hashes.items() if n.replace('\\','/') not in changed)
    manifest.update(output_sha256={str(p.relative_to(stage)):digest(p) for p in (stage/'processed').rglob('*') if p.is_file()},
        source_sha256=source_hashes, config_sha256=digest(ROOT/'configs/market_regime.json'),
        classifier_sha256=digest(ROOT/'src/market_regime_classifier.py'))
    atomic_json(stage/'manifest.json',manifest)
    print(json.dumps({'stage':str(stage.relative_to(ROOT)), 'preview':preview}))
    return stage


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish',type=Path)
    parser.add_argument('--preview-source',type=Path)
    args=parser.parse_args()
    with exclusive_lock(ROOT/'data/eod_sync/sync.lock'):
        if args.publish:
            stage=args.publish.resolve()
            assert stage.is_relative_to((ROOT/'data/eod_sync/candidates').resolve())
            manifest=json.loads((stage/'manifest.json').read_text(encoding='utf-8'))
            assert manifest['status']=='VALIDATED_DERIVED_UPDATE'
            validation=json.loads((REPORT/'historical_validation.json').read_text(encoding='utf-8'))
            assert validation['no_future_leakage'] and validation['priority_and_quality_checks']=='passed'
            assert Path(validation['validated_data_dir']).resolve()==(stage/'processed').resolve()
            assert validation['regimes_sha256']==digest(stage/'processed/market_regimes_daily.csv')
            assert validation['features_sha256']==digest(stage/'processed/market_regime_features.csv')
            assert active_base(ROOT)==(ROOT/manifest['baseline']).resolve()
            assert digest(ROOT/'configs/market_regime.json')==manifest['config_sha256']
            assert all(digest(stage/n)==h for n,h in manifest['output_sha256'].items())
            assert all(digest(active_base(ROOT)/n)==h for n,h in manifest['source_sha256'].items())
            release=ROOT/'data/eod_sync/releases'/stage.name
            release.parent.mkdir(parents=True,exist_ok=True)
            pointer=ROOT/'data/eod_sync/active.json'
            atomic_json(stage/'previous_active.json',json.loads(pointer.read_text(encoding='utf-8')) if pointer.exists() else {'legacy_base':'data'})
            stage.replace(release)
            atomic_json(pointer,{'release':str(release.relative_to(ROOT)), 'latest_synced_trading_date':manifest['latest_synced_trading_date'],
                                 'committed_at':datetime.now(timezone.utc).isoformat(), 'benchmark_policy':POLICY})
            print(json.dumps({'release':str(release.relative_to(ROOT))}))
        elif args.preview_source:
            base=args.preview_source.resolve()
            assert base.is_relative_to((ROOT/'data/eod_sync/candidates').resolve())
            stage_build(base,True)
        else:
            stage_build(active_base(ROOT))


if __name__=='__main__': main()
