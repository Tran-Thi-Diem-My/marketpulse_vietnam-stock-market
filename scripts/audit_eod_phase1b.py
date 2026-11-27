"""Phase 1B read-only audit and bounded SSI experiment; never publishes a release."""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from src.eod_sync.client import DailySSI
from src.eod_sync.collect import read_pages
from src.eod_sync.core import KEYS, atomic_json, digest
from src.eod_sync.pipeline import observations, validate_pair
from src.eod_sync.quality_audit import (build_profiles, verified_historical_pairs, audit_universe,
    sample_query_plan, query_dates, net_breadth_missing_bounds)
from src.eod_sync.recovery import verify_manifest
from src.market_indicators import prepare_market_data, calculate_market_indicators
from src.market_regime_classifier import RegimeConfig, prepare_regime_features, classify_market_regimes

OUT = ROOT / 'report/eod_quality_phase1b_20261125'
PHASE1 = ROOT / 'report/eod_recovery_phase1_20261125'
EVIDENCE = ROOT / 'data/eod_sync/evidence/phase1b_20261125'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def csv(path):
    return pd.read_csv(path)


def save(frame, name):
    frame.to_csv(OUT / name, index=False, encoding='utf-8-sig')


def inputs():
    phase1 = read(PHASE1 / 'summary.json')
    active = read(ROOT / 'data/eod_sync/active.json')
    return ROOT / phase1['recovery_run'], ROOT / active['release'], ROOT / phase1['candidate']


def profile():
    run, active, candidate = inputs()
    integrity = verify_manifest(run)
    atomic_json(OUT / 'input_integrity.json', integrity)
    if integrity['status'] != 'PASS':
        raise ValueError('Raw manifest failed; audit refused')
    universe, master, audit, _ = observations(run)
    universe.tradingDate = universe.tradingDate.dt.strftime('%Y-%m-%d')
    master.tradingDate = master.tradingDate.dt.strftime('%Y-%m-%d')
    saved_audit = csv(run / 'stock_day_audit.csv')
    pd.testing.assert_frame_equal(audit[KEYS + ['result']].sort_values(KEYS).reset_index(drop=True),
        saved_audit[KEYS + ['result']].sort_values(KEYS).reset_index(drop=True))
    historical = verified_historical_pairs(csv(active / 'processed/market_ohlcv_full.csv'),
                                          csv(active / 'processed/securities_summary_full.csv'))
    catalog = csv(run / 'raw/catalog.csv')
    old = csv(active / 'processed/stock_universe.csv')
    by_symbol, by_day, by_board, by_session = build_profiles(audit, universe, catalog, old, historical, master)
    save(by_symbol, 'empty_profile_by_symbol.csv')
    save(by_day, 'empty_stock_days.csv')
    save(by_board, 'empty_profile_by_board.csv')
    save(by_session, 'empty_profile_by_session.csv')
    verification = by_day[KEYS + ['resolved_status','proposed_eligibility','masterdata_available',
        'last_valid_pair_before_stock_day','listing_status_at_target','trading_status_at_target']].copy()
    verification['evidence_source'] = 'SSI_NATIVE_RAW_AND_CURRENT_CATALOG_ONLY'
    verification['evidence_reference'] = str(run.relative_to(ROOT)) + '/raw/{ohlcv,summary,catalog,master}'
    verification['checked_at'] = datetime.now(timezone.utc).isoformat()
    verification['reason'] = 'No day-specific official trading-status evidence; empty is not no-trade'
    verification['verification_method'] = 'Verified manifest and replayed observations; historical pair check'
    save(verification, 'eligibility_verification.csv')
    universe_report, changes = audit_universe(universe, catalog, old, historical)
    metadata = {p.name: read(p).get('fetched_at_utc') for p in (run / 'raw/catalog').glob('*_page1.json')}
    universe_report.update(catalog_observed_at_utc=metadata,
        dated_universe_observed_at_utc=sorted(csv(run/'universe_daily.csv').observed_at_utc.unique()),
        historical_validation='Existing OHLC and Summary pair rules rechecked; no rewrite',
        historical_pairs_valid=len(historical), historical_ohlcv_rows=len(csv(active/'processed/market_ohlcv_full.csv')))
    atomic_json(OUT / 'universe_audit.json', universe_report)
    save(changes, 'universe_changes.csv')
    plan = sample_query_plan(by_symbol, audit, old)
    atomic_json(OUT / 'query_sample_plan.json', {'sample':plan,
        'sampling':'Deterministic first symbol per board/cohort, plus new identities and positive controls',
        'rate_rps':2, 'max_attempts_per_request':2, 'max_logical_requests':110,
        'max_symbols':15, 'selection_fixed_before_fetch':True,
        'not_a_random_population_estimate':True})
    atomic_json(OUT / 'profile_summary.json', {'stock_days':len(audit),
        'counts':audit.result.value_counts().to_dict(), 'empty_symbols':len(by_symbol),
        'group_counts':{g:int(by_symbol[g].sum()) for g in ['group_A','group_B','group_C','group_D','group_E']},
        'groups_overlap':True, 'input_run':str(run.relative_to(ROOT)),
        'active':str(active.relative_to(ROOT)), 'candidate':str(candidate.relative_to(ROOT)),
        'replay_matches_stored_audit':True})
    print(json.dumps({'stage':'PROFILED','empty_days':len(by_day),'empty_symbols':len(by_symbol),
                      'sample_symbols':len(plan)}), flush=True)


def probe():
    plan = read(OUT / 'query_sample_plan.json')
    batch = EVIDENCE / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    batch.mkdir(parents=True, exist_ok=False)
    load_dotenv(ROOT / '.env')
    log = batch / 'http_events.jsonl'
    client = DailySSI(plan['rate_rps'], log, attempts=plan['max_attempts_per_request'])
    requested = []
    for item in plan['sample']:
        for kind, endpoint in [('ohlcv','/api/v3/data/ohlc'),('summary','/api/v3/data/securitiesSummary')]:
            requested.append((item, kind, endpoint, 'range', item['range_from'], item['range_to']))
            for day in item['single_days']:
                requested.append((item, kind, endpoint, 'single', day, day))
        # Check documented date-only vs the collector's existing timestamps for OHLC.
        if 'CONTROL_OR_BNW' in item['groups']:
            requested.append((item, 'ohlcv', '/api/v3/data/ohlc', 'range_legacy_timestamp', item['range_from'], item['range_to']))
            requested.append((item, 'ohlcv', '/api/v3/data/ohlc', 'single_legacy_timestamp', item['single_days'][-1], item['single_days'][-1]))
    requested += [({'symbol':'BNW','board':'UPCOM','groups':['BNW_EXACT_DAY']}, kind, endpoint,
                   'bnw_exact', '2026-04-14', '2026-04-14') for kind, endpoint in
                  [('ohlcv','/api/v3/data/ohlc'),('summary','/api/v3/data/securitiesSummary')]]
    if len(requested) > plan['max_logical_requests']:
        raise ValueError('Experiment exceeds predeclared request budget')
    results = []
    for number, (item, kind, endpoint, shape, start, end) in enumerate(requested, 1):
        query = {'symbol':item['symbol'], 'from':start.replace('-','/'), 'to':end.replace('-','/')}
        if kind == 'ohlcv':
            query['timeFrame'] = '1d'
            if 'legacy_timestamp' in shape:
                query.update({'from':query['from']+' 00:00:00', 'to':query['to']+' 23:59:59'})
        folder = batch / f'{number:03d}_{item["symbol"]}_{kind}_{shape}'
        before_bytes = log.stat().st_size if log.exists() else 0
        started = time.perf_counter()
        error = None
        rows = []
        try:
            rows = client.pages(endpoint, query, folder, item['symbol'])
            dates = query_dates(rows, item['symbol'])
            if any(not start <= day <= end for day in dates):
                raise ValueError('Response outside requested dates')
        except Exception as exc:
            error = type(exc).__name__
            dates = []
        elapsed = time.perf_counter() - started
        events = []
        if log.exists():
            with log.open('rb') as stream:
                stream.seek(before_bytes)
                events = [json.loads(line) for line in stream.read().splitlines()]
        paths = sorted(folder.glob('*.json'))
        results.append({'number':number,'board':item['board'],'symbol':item['symbol'],'groups':item['groups'],
            'kind':kind,'shape':shape,'query':query,'endpoint':endpoint,'from':start,'to':end,
            'rows':len(rows),'observed_dates':dates,'elapsed_seconds':elapsed,'error_type':error,
            'http_events':events,'source_paths':[str(p.relative_to(ROOT)) for p in paths],
            'source_sha256':{str(p.relative_to(ROOT)):digest(p) for p in paths},
            'checked_at_utc':datetime.now(timezone.utc).isoformat()})
        atomic_json(OUT / 'query_progress.json', {'completed':number,'total':len(requested),
                                                 'errors':sum(x['error_type'] is not None for x in results)})
        if number % 10 == 0 or number == len(requested):
            print(f'PROBE {number}/{len(requested)}', flush=True)
    atomic_json(OUT / 'query_strategy_comparison.json', {'sample_plan':plan,
        'evidence_batch':str(batch.relative_to(ROOT)), 'logical_requests':len(results),
        'http_calls':sum(len(r['http_events']) for r in results),
        'elapsed_seconds_sum':sum(r['elapsed_seconds'] for r in results),
        'failed_logical_requests':sum(r['error_type'] is not None for r in results),
        'results':results,'publication_attempted':False,
        'bound':'No unbounded retries, no scale-up; raw saved only in a new ignored evidence folder'})
    compare_queries()


def native_probe_rows(item):
    if item['error_type']:
        return None
    rows = []
    for name in item['source_paths']:
        from src.eod_history import response_records
        path=(ROOT/name).resolve()
        if not path.is_relative_to(ROOT.resolve()):
            raise ValueError('Unsafe probe evidence path')
        if digest(path)!=item['source_sha256'][name]:
            raise ValueError('Probe raw checksum mismatch')
        envelope=read(path)
        if 'query' in item and (envelope.get('endpoint')!=item['endpoint'] or
            any(envelope.get('params',{}).get(k)!=v for k,v in item['query'].items())):
            raise ValueError('Probe checkpoint query mismatch')
        rows.extend(response_records(envelope['response']))
    return rows


def confirm_timestamp_queries():
    """Adaptive format confirmation within the SAME predeclared 110-call budget."""
    experiment = read(OUT/'query_strategy_comparison.json')
    results = experiment['results']
    failed = [r for r in results if r['kind']=='ohlcv' and r['error_type'] and
              'legacy_timestamp' not in r['shape'] and
              any(e.get('http_status')==400 for e in r['http_events'])]
    todo = [r for r in failed if not any(x['symbol']==r['symbol'] and x['kind']=='ohlcv' and
              x['from']==r['from'] and x['to']==r['to'] and 'legacy_timestamp' in x['shape']
              for x in results)]
    if len(results)+len(todo)>experiment['sample_plan']['max_logical_requests']:
        raise ValueError('Timestamp confirmation exceeds original experiment budget')
    batch = ROOT/experiment['evidence_batch']
    log = batch/'timestamp_confirmation_http_events.jsonl'
    load_dotenv(ROOT/'.env')
    client = DailySSI(2,log,attempts=2)
    for old in todo:
        number=len(results)+1
        shape=old['shape']+'_legacy_timestamp'
        query=dict(old['query'],**{'from':old['query']['from']+' 00:00:00',
                                  'to':old['query']['to']+' 23:59:59'})
        folder=batch/f'{number:03d}_{old["symbol"]}_ohlcv_{shape}'
        offset=log.stat().st_size if log.exists() else 0
        started=time.perf_counter();error=None;rows=[];dates=[]
        try:
            rows=client.pages(old['endpoint'],query,folder,old['symbol'])
            dates=query_dates(rows,old['symbol'])
            if any(not old['from']<=d<=old['to'] for d in dates):
                raise ValueError('Response outside requested dates')
        except Exception as exc:
            error=type(exc).__name__
        events=[]
        if log.exists():
            with log.open('rb') as stream:
                stream.seek(offset);events=[json.loads(line) for line in stream.read().splitlines()]
        paths=sorted(folder.glob('*.json'))
        results.append(dict(old,number=number,shape=shape,query=query,rows=len(rows),
            observed_dates=dates,elapsed_seconds=time.perf_counter()-started,error_type=error,
            http_events=events,source_paths=[str(p.relative_to(ROOT)) for p in paths],
            source_sha256={str(p.relative_to(ROOT)):digest(p) for p in paths},
            checked_at_utc=datetime.now(timezone.utc).isoformat(),
            rationale='Date-only HTTP 400; confirm with production collector timestamp format'))
    experiment.update(results=results,logical_requests=len(results),
        http_calls=sum(len(r['http_events']) for r in results),
        elapsed_seconds_sum=sum(r['elapsed_seconds'] for r in results),
        failed_logical_requests=sum(r['error_type'] is not None for r in results),
        adaptive_confirmation={'requests':len(todo),'original_budget':110,
                               'date_only_failures_preserved':len(failed)})
    atomic_json(OUT/'query_strategy_comparison.json',experiment)
    compare_queries()


def compare_queries():
    experiment = read(OUT / 'query_strategy_comparison.json')
    run, _, _ = inputs()
    original = csv(run/'stock_day_audit.csv').set_index(KEYS)
    results = experiment['results']
    pairs = []
    for item in experiment['sample_plan']['sample']:
        for day in item['single_days']:
            row = {'board':item['board'],'symbol':item['symbol'],'tradingDate':day,
                   'cohorts':'|'.join(item['groups'])}
            all_kinds = {}
            for shape in ('range','single'):
                record = {}
                for kind in ('ohlcv','summary'):
                    matches = [r for r in results if r['symbol']==item['symbol'] and r['kind']==kind
                               and r['shape']==shape and (shape=='range' or r['from']==day)]
                    if kind=='ohlcv' and matches and matches[0]['error_type']:
                        confirmed=[r for r in results if r['symbol']==item['symbol'] and r['kind']==kind
                            and r['shape']==shape+'_legacy_timestamp' and (shape=='range' or r['from']==day)]
                        if confirmed:
                            matches=confirmed
                    fetched = native_probe_rows(matches[0]) if matches else None
                    record[kind] = None if fetched is None else [r for r in fetched if str(r['tradingDate']).replace('/','-')[:10]==day]
                    row[shape+'_'+kind+'_rows'] = None if record[kind] is None else len(record[kind])
                row[shape+'_pair_result'] = validate_pair(record['ohlcv'],record['summary'])
                all_kinds[shape] = record
            row['baseline_result'] = original.loc[(item['board'],item['symbol'],day),'result']
            row['new_valid_vs_stored'] = row['baseline_result'] != 'VALID' and row['single_pair_result']=='VALID'
            row['single_valid_missing_from_fresh_range'] = row['range_pair_result'] != 'VALID' and row['single_pair_result']=='VALID'
            row['query_shape_and_fetch_time_confounded'] = True
            pairs.append(row)
    frame = pd.DataFrame(pairs)
    save(frame, 'query_stock_day_results.csv')
    empty = frame[frame.baseline_result.eq('EMPTY_UNRESOLVED')]
    experiment['comparison'] = {'sampled_stock_days':len(frame), 'sampled_original_empty':len(empty),
        'new_valid_pairs_vs_stored':int(frame.new_valid_vs_stored.sum()),
        'single_valid_missing_from_fresh_range':int(frame.single_valid_missing_from_fresh_range.sum()),
        'empty_recovery_rate_pct':empty.new_valid_vs_stored.mean()*100 if len(empty) else None,
        'limits':['Small deterministic sample, not a population recovery estimate.',
                  'Range precedes single: query shape and publication time are not causally separated.',
                  'No new rows merged into production or phase-1 candidate.']}
    atomic_json(OUT/'query_strategy_comparison.json', experiment)
    print(json.dumps(experiment['comparison']), flush=True)


def bnw():
    run, active, candidate = inputs()
    base = candidate/'processed'
    ohlcv = csv(base/'market_ohlcv_full.csv')
    summary = csv(base/'securities_summary_full.csv')
    master = csv(candidate/'raw/masterdata.csv')
    mask = ohlcv.symbol.eq('BNW') & ohlcv.board.eq('UPCOM') & ohlcv.tradingDate.eq('2026-04-14')
    if mask.sum() != 1:
        raise ValueError('BNW exact-day identity not unique')
    o = ohlcv[mask].iloc[0].to_dict()
    s = summary[summary.symbol.eq('BNW') & summary.board.eq('UPCOM') & summary.tradingDate.eq('2026-04-14')].iloc[0].to_dict()
    m = master[master.symbol.eq('BNW') & master.board.eq('UPCOM') & master.tradingDate.eq('2026-04-14')].iloc[0].to_dict()
    baseline_panel = csv(base/'market_stock_daily.csv')
    baseline_daily = csv(base/'market_indicators_daily.csv')
    baseline_regime = csv(base/'market_regimes_daily.csv')
    index = csv(base/'market_index_returns.csv')
    index.tradingDate = pd.to_datetime(index.tradingDate)
    cfg = RegimeConfig(**read(run/'rule_config.json'))
    # Whole-day removal is a research sensitivity scenario, not approved quarantine.
    reduced_o = ohlcv.loc[~mask].copy()
    summary_mask = summary.symbol.eq('BNW') & summary.board.eq('UPCOM') & summary.tradingDate.eq('2026-04-14')
    with redirect_stdout(io.StringIO()):
        reduced_panel = prepare_market_data(reduced_o, summary.loc[~summary_mask].copy(), master)
        fields_withheld = ohlcv.copy()
        fields_withheld.loc[mask,['open','high']] = np.nan
        field_panel = prepare_market_data(fields_withheld, summary, master)
    baseline_panel.tradingDate = pd.to_datetime(baseline_panel.tradingDate)
    baseline_panel = baseline_panel.sort_values(KEYS).reset_index(drop=True)
    field_panel = field_panel.sort_values(KEYS).reset_index(drop=True)
    pd.testing.assert_frame_equal(baseline_panel, field_panel, check_dtype=False, check_exact=False, rtol=1e-10, atol=1e-10)
    daily = calculate_market_indicators(reduced_panel)
    regimes = classify_market_regimes(prepare_regime_features(daily, reduced_panel, index, cfg), cfg)
    research = OUT/'bnw_research_only'
    research.mkdir(exist_ok=True)
    daily.to_csv(research/'whole_day_omission_indicators.csv',index=False,encoding='utf-8-sig')
    regimes.to_csv(research/'whole_day_omission_regimes.csv',index=False,encoding='utf-8-sig')
    for frame in (baseline_daily, baseline_regime):
        frame.tradingDate = pd.to_datetime(frame.tradingDate)
    diffs = []
    keys = ['board','tradingDate']
    joined = baseline_daily.merge(daily,on=keys,suffixes=('_baseline','_research'),validate='one_to_one')
    for col in baseline_daily.columns.difference(keys):
        a, b = joined[col+'_baseline'], joined[col+'_research']
        changed = ~np.isclose(a,b,rtol=0,atol=1e-12,equal_nan=True)
        for row in joined.loc[changed,keys+[col+'_baseline',col+'_research']].itertuples(index=False,name=None):
            board, day, old, new = row
            diffs.append({'board':board,'tradingDate':str(day.date()),'metric':col,
                'baseline':old,'research_whole_day_omission':new,'delta':new-old,
                'scenario':'RESEARCH_ONLY_NOT_APPROVED_QUARANTINE'})
    save(pd.DataFrame(diffs), 'bnw_financial_impact_analysis.csv')
    labels = baseline_regime[keys+['regime','classification_reason']].merge(
        regimes[keys+['regime','classification_reason']],on=keys,suffixes=('_baseline','_research'),validate='one_to_one')
    label_changes = labels[labels.regime_baseline.ne(labels.regime_research) |
                          labels.classification_reason_baseline.ne(labels.classification_reason_research)]
    label_changes = label_changes.assign(tradingDate=label_changes.tradingDate.dt.strftime('%Y-%m-%d'))
    save(label_changes, 'bnw_regime_changes.csv')
    plot_sources = []
    for folder in ('Dashboard','src'):
        for path in (ROOT/folder).rglob('*'):
            if any(part in ('node_modules','dist','__pycache__') for part in path.parts) or path.suffix not in ('.py','.ts','.tsx'):
                continue
            for line_no, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
                if any(word in line for word in ('Candlestick','candlestick','market_ohlcv_full','priceChangePercentage','net_breadth_ma5')):
                    plot_sources.append({'file':str(path.relative_to(ROOT)),'line':line_no,'text':line.strip()[:180]})
    atomic_json(OUT/'bnw_dependency_references.json',plot_sources)
    bounds = []
    audit = csv(run/'stock_day_audit.csv')
    for row in baseline_daily[baseline_daily.tradingDate.dt.strftime('%Y-%m-%d').isin(audit.tradingDate.unique())].itertuples(index=False):
        day = row.tradingDate.strftime('%Y-%m-%d')
        members = audit[audit.tradingDate.eq(day)]
        if row.board!='ALL':
            members = members[members.board.eq(row.board)]
        missing = int(members.result.ne('VALID').sum())
        low, high = net_breadth_missing_bounds(row.n_up,row.n_down,row.n_valid,missing)
        bounds.append({'board':row.board,'tradingDate':day,'observed_n':row.n_valid,'unresolved_n':missing,
            'observed_net_breadth_pct':row.net_breadth_pct,'direction_only_lower_bound_pct':low,
            'direction_only_upper_bound_pct':high,'unknown_returns_or_volume_generated':False,
            'interpretation':'Identification bounds if every unresolved day were eligible with finite return; no eligibility claim'})
    save(pd.DataFrame(bounds),'missing_breadth_sensitivity.csv')
    impact = {'scenario_status':'RESEARCH_ONLY_NOT_FOR_PUBLICATION','production_data_modified':False,
        'stock_day':{'board':'UPCOM','symbol':'BNW','tradingDate':'2026-04-14'},
        'ohlcv':o,'summary':s,'master':m,'open_above_high':o['open']>o['high'],
        'cross_endpoint_checks':{'close_matches':bool(np.isclose(o['close'],s['close'],rtol=1e-9)),
            'volume_matches':o['volume']==s['totalMatch'],
            'trading_values_match':bool(np.isclose(o['value'],s['totalMatchValue'],rtol=1e-9)),
            'summary_change_over_reference_pct':s['priceChange']/m['refPrice']*100,
            'ssi_return_pct':s['priceChangePercentage'],
            'close_over_reference_diagnostic_pct':(o['close']/m['refPrice']-1)*100,
            'independent_vendor_confirmation':False,
            'note':'Same-provider cross-endpoint/file consistency is not independent exchange verification.'},
        'field_withholding_experiment':{'fields':['open','high'],'panel_identical':True,
            'reason':'Current indicator panel consumes close/summary/reference, not open/high.',
            'ohlc_gate_still_invalid':True,'field_level_quarantine_approved':False},
        'whole_day_omission_sensitivity':{'metric_differences':len(diffs),
            'affected_board_dates':len({(r['board'],r['tradingDate']) for r in diffs}),
            'regime_label_changes':int(label_changes.regime_baseline.ne(label_changes.regime_research).sum()),
            'classification_reason_changes':int(label_changes.classification_reason_baseline.ne(label_changes.classification_reason_research).sum()),
            'changed_metrics':sorted({r['metric'] for r in diffs}),
            'direction_of_removed_observation':baseline_panel[baseline_panel.symbol.eq('BNW') & baseline_panel.tradingDate.eq('2026-04-14')].direction.iloc[0]},
        'recommendation':'A preferred: corrected/confirmed adjusted data. B whole-day quarantine is a research proposal pending approval; C not justified by same-provider agreement alone; D uniform basis migration requires separate approval.',
        'candle_usage':'Open/high cannot support a valid candlestick. Official candle remains blocked; no guessed repair.',
        'formula_sha256':{n:digest(ROOT/n) for n in ['src/market_indicators.py','src/market_regime_classifier.py','configs/market_regime.json']}}
    atomic_json(OUT/'bnw_impact_analysis.json',impact)
    atomic_json(research/'manifest.json',{'status':'RESEARCH_ONLY_NOT_FOR_PUBLICATION',
        'baseline_candidate':str(candidate.relative_to(ROOT)), 'raw_run':str(run.relative_to(ROOT)),
        'scenario':'Omit BNW UPCOM 2026-04-14 from copied analytical inputs; not approved quarantine',
        'output_sha256':{str(p.relative_to(ROOT)):digest(p) for p in research.glob('*.csv')}})
    print(json.dumps({'stage':'BNW_ANALYZED','metric_differences':len(diffs),
                      'label_changes':impact['whole_day_omission_sensitivity']['regime_label_changes']}),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['profile','probe','compare','timestamp-confirm','bnw'])
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    {'profile':profile,'probe':probe,'compare':compare_queries,
     'timestamp-confirm':confirm_timestamp_queries,'bnw':bnw}[args.stage]()


if __name__=='__main__':
    main()
