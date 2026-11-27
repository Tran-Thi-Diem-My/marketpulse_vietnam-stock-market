"""Finite research sensitivity experiments using only retained real observations."""
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import pandas as pd
from src.eod_sync.core import atomic_json
from src.eod_sync.quality_audit import net_breadth_missing_bounds
from src.market_indicators import calculate_market_indicators
from src.market_regime_classifier import RegimeConfig,prepare_regime_features,classify_market_regimes

OUT=ROOT/'report/eod_policy_phase1c_20261125'


def run():
    inventory=json.loads((OUT/'candidate_inventory.json').read_text())
    baseline=ROOT/inventory['C4B']
    panel=pd.read_csv(baseline/'processed/market_stock_daily.csv')
    panel.tradingDate=pd.to_datetime(panel.tradingDate)
    daily=pd.read_csv(baseline/'processed/market_indicators_daily.csv')
    daily.tradingDate=pd.to_datetime(daily.tradingDate)
    regimes=pd.read_csv(baseline/'processed/market_regimes_daily.csv')
    regimes.tradingDate=pd.to_datetime(regimes.tradingDate)
    cfg=RegimeConfig(**json.loads((ROOT/'configs/market_regime.json').read_text()))
    index=pd.read_csv(baseline/'processed/market_index_returns.csv');index.tradingDate=pd.to_datetime(index.tradingDate)
    coverage=pd.read_csv(baseline/'coverage_sidecar.csv')
    dates=sorted(daily[daily.tradingDate.le('2026-11-17')].tradingDate.unique())[-20:]
    targets=set(pd.read_csv(OUT/'stock_day_resolution.csv').tradingDate)
    sensitivities=[]
    for row in daily[daily.tradingDate.dt.strftime('%Y-%m-%d').isin(targets)].itertuples(index=False):
        day=row.tradingDate.strftime('%Y-%m-%d')
        q=coverage[coverage.board.eq(row.board)&coverage.tradingDate.eq(day)&coverage.indicator.eq('net_breadth_pct')].iloc[0]
        missing=int(q.unresolved_count+q.invalid_count)
        low,high=net_breadth_missing_bounds(row.n_up,row.n_down,row.n_valid,missing)
        feature=regimes[regimes.board.eq(row.board)&regimes.tradingDate.eq(row.tradingDate)].iloc[0]
        thresholds={'zero':0,'neutral_positive':cfg.neutral_breadth_pct,'neutral_negative':-cfg.neutral_breadth_pct,
                    'observed_lagged_q25':feature.breadth_q25,'observed_lagged_q75':feature.breadth_q75}
        for indicator in ('net_breadth_pct','median_return_pct','ew_return_pct','ad_ratio',
                          'avg_absolute_return_pct','up_down_value_ratio','net_breadth_ma5','ad_line',
                          'return_dispersion_pct','market_regime'):
            sensitivities.append({'board':row.board,'tradingDate':day,'indicator':indicator,
                'observed_value':getattr(row,indicator,None) if indicator!='market_regime' else None,
                'research_observed_label':feature.regime if indicator=='market_regime' else None,
                'lower_bound':low if indicator=='net_breadth_pct' else None,
                'upper_bound':high if indicator=='net_breadth_pct' else None,
                'bounds_status':'CONDITIONAL_DIRECTION_IDENTIFICATION_INTERVAL' if indicator=='net_breadth_pct' else 'INDETERMINATE_WITHOUT_RETURN_VALUE_AND_ELIGIBILITY_ASSUMPTIONS',
                'crosses_zero':bool(low<=0<=high) if indicator=='net_breadth_pct' else None,
                'threshold_crossings':json.dumps({k:bool(low<=v<=high) if pd.notna(v) else None for k,v in thresholds.items()}) if indicator=='net_breadth_pct' else None,
                'unresolved_count':missing,'assumptions':'All unresolved eligible and finite returns, conditional ONLY; no fabricated returns/volumes; lagged quantiles themselves unverified',
                'official_market_regime':'INDETERMINATE' if indicator=='market_regime' else None})
    pd.DataFrame(sensitivities).to_csv(OUT/'financial_sensitivity_analysis.csv',index=False,encoding='utf-8-sig')
    historical=coverage[coverage.indicator.eq('net_breadth_pct')&coverage.tradingDate.le('2026-11-17')]
    historical.to_csv(OUT/'historical_coverage_by_board_session.csv',index=False,encoding='utf-8-sig')
    historical.groupby('board')[['observed_coverage','expected_count','valid_count','unresolved_count']].describe().to_csv(OUT/'historical_coverage_distribution.csv',encoding='utf-8-sig')
    catalog=pd.read_csv(baseline/'processed/stock_universe.csv').drop_duplicates('symbol').set_index('symbol')
    sector=catalog.icbCode.to_dict() if 'icbCode' in catalog else {}
    rng_seed=20261125
    experiments=[(mode,fraction,seed) for mode in ('random','low_value','extreme_return','sector')
                 for fraction in (.01,.05,.10,.20) for seed in ((11,29) if mode=='random' else (11,))]
    records=[]
    baseline_eval=daily[daily.tradingDate.isin(dates)].merge(regimes[['board','tradingDate','regime']],on=['board','tradingDate'],validate='one_to_one')
    for number,(mode,fraction,seed) in enumerate(experiments,1):
        remove=[];rng=np.random.default_rng(rng_seed+seed)
        for _,group in panel[panel.tradingDate.isin(dates)].groupby(['board','tradingDate'],sort=True):
            k=min(max(1,round(len(group)*fraction)),max(0,len(group)-2))
            if mode=='random':chosen=rng.choice(group.index.to_numpy(),size=k,replace=False)
            elif mode=='low_value':chosen=group.totalMatchValue.sort_values().index[:k]
            elif mode=='extreme_return':chosen=group.return_pct.abs().sort_values(ascending=False).index[:k]
            else:
                codes=group.symbol.map(sector).fillna('UNKNOWN')
                largest=codes.value_counts().index[0]
                chosen=group[codes.eq(largest)].sort_values('symbol').index[:k]
            remove.extend(chosen)
        reduced=panel.drop(index=remove)
        sim=calculate_market_indicators(reduced)
        labels=classify_market_regimes(prepare_regime_features(sim,reduced,index,cfg),cfg)
        joined=baseline_eval.merge(sim,on=['board','tradingDate'],suffixes=('_baseline','_simulated'),validate='one_to_one')
        joined=joined.merge(labels[['board','tradingDate','regime']],on=['board','tradingDate'],suffixes=('_baseline','_simulated'),validate='one_to_one')
        for row in joined.to_dict('records'):
            record={'scenario':mode,'drop_fraction_target':fraction,'seed':seed,'board':row['board'],
                'tradingDate':str(row['tradingDate'].date()),'baseline_observations':row['n_valid_baseline'],
                'remaining_observations':row['n_valid_simulated'],
                'actual_observation_retention':row['n_valid_simulated']/row['n_valid_baseline'],
                'baseline_research_label':row['regime_baseline'],'simulated_research_label':row['regime_simulated'],
                'research_label_changed':row['regime_baseline']!=row['regime_simulated'],
                'scenario_label':'SIMULATED_MISSINGNESS_REAL_ROWS_REMOVED_NO_PRICE_IMPUTATION'}
            for col in ('net_breadth_pct','median_return_pct','ew_return_pct','ad_ratio','avg_absolute_return_pct',
                        'up_down_value_ratio','net_breadth_ma5','ad_line','return_dispersion_pct'):
                record[col+'_delta']=row[col+'_simulated']-row[col+'_baseline']
            records.append(record)
        atomic_json(OUT/'sensitivity_progress.json',{'completed':number,'total':len(experiments)})
        print(f'SENSITIVITY {number}/{len(experiments)}',flush=True)
    trials=pd.DataFrame(records)
    trials.to_csv(OUT/'threshold_missingness_trials.csv',index=False,encoding='utf-8-sig')
    grouped=trials.groupby(['scenario','drop_fraction_target','board']).agg(
        observations=('tradingDate','size'),min_retention=('actual_observation_retention','min'),
        label_change_rate=('research_label_changed','mean'),max_breadth_error=('net_breadth_pct_delta',lambda x:x.abs().max()),
        max_ew_error=('ew_return_pct_delta',lambda x:x.abs().max())).reset_index()
    grouped.to_csv(OUT/'threshold_sensitivity_summary.csv',index=False,encoding='utf-8-sig')
    atomic_json(OUT/'threshold_analysis.json',{'status':'RESEARCH_COMPLETE_NO_NEW_THRESHOLD_APPROVED',
        'historical_sessions':len(dates),'experiments':len(experiments),'board_session_experiment_rows':len(trials),
        'baseline':'Observed valid-price subset, whole-day quarantine research candidate; not complete verified listed market',
        'new_threshold_selected':False,'regime_config_unchanged':True,
        'simulated_market_regime_label_changes':int(trials.research_label_changed.sum()),
        'limits':['Nonrandom real missingness is not represented by random row deletion.',
                  'Only retained valid observations can be resampled; missing returns remain unidentified.',
                  'Retention levels are experimental settings, not recommended publication thresholds.',
                  'Warm-up, previous MA20/Q windows and cumulative origins supplied from full retained chain.']})


if __name__=='__main__':run()
