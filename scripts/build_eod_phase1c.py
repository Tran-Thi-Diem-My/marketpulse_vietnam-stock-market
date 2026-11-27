"""Build isolated phase-1C research candidates. Never calls production publication."""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import pandas as pd
import numpy as np
from src.eod_history import response_records,normalize_dates
from src.eod_sync.collect import read_pages
from src.eod_sync.core import KEYS,atomic_json,digest,exclusive_lock,normalize,upsert,invalid_ohlcv
from src.eod_sync.pipeline import OHLC,SUMMARY,observations,recalculate,validate_pair
from src.eod_sync.recovery import clone_inputs,verify_manifest

OUT=ROOT/'report/eod_policy_phase1c_20261125'
RESEARCH=ROOT/'data/eod_sync/research/phase1c_20261125'
PREVIOUS=ROOT/'report/eod_quality_phase1b_20261125'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def copy_candidate(source,destination):
    destination.mkdir(parents=True,exist_ok=False)
    shutil.copytree(source/'processed',destination/'processed')
    shutil.copytree(source/'raw',destination/'raw')


def manifest(folder,label,source,extra=None):
    record={'candidate':label,'environment':'RESEARCH_ONLY','publication_enabled':False,
        'source':str(source.relative_to(ROOT)),'created_at_utc':datetime.now(timezone.utc).isoformat(),
        'output_sha256':{str(p.relative_to(folder)):digest(p) for p in sorted(folder.rglob('*'))
                         if p.is_file() and p!=folder/'manifest.json'},
        'formula_sha256':{n:digest(ROOT/n) for n in ['src/market_indicators.py','src/market_regime_classifier.py','configs/market_regime.json']}}
    record.update(extra or {})
    atomic_json(folder/'manifest.json',record)
    return record


def build_alt():
    with exclusive_lock(ROOT/'data/eod_sync/sync.lock'):
        active_before=(ROOT/'data/eod_sync/active.json').read_bytes()
        phase1=read(ROOT/'report/eod_recovery_phase1_20261125/summary.json')
        source=ROOT/phase1['recovery_run'];base=ROOT/phase1['candidate']
        if verify_manifest(source)['status']!='PASS':
            raise ValueError('Source raw checksum failure')
        experiment=read(PREVIOUS/'query_strategy_comparison.json')
        run=ROOT/'data/eod_sync/runs'/('policy1c_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        clone_inputs(ROOT,source,run)
        universe=pd.read_csv(run/'universe_daily.csv')
        identity=universe[universe.symbol.eq('ALT')&universe.tradingDate.eq('2026-11-25')]
        if len(identity)!=1 or identity.board.iloc[0]!='HNX':
            raise ValueError('ALT dated board identity mismatch')
        native={};refs={}
        for kind,shape in [('ohlcv','single_legacy_timestamp'),('summary','single')]:
            choices=[r for r in experiment['results'] if r['symbol']=='ALT' and r['kind']==kind and
                     r['shape']==shape and r['from']=='2026-11-25' and not r['error_type']]
            if len(choices)!=1:
                raise ValueError('Ambiguous ALT native source selection')
            evidence=choices[0];native[kind]=[];refs[kind]=[]
            for index,name in enumerate(evidence['source_paths'],1):
                original=(ROOT/name).resolve()
                if not original.is_relative_to((ROOT/'data/eod_sync/evidence').resolve()) or digest(original)!=evidence['source_sha256'][name]:
                    raise ValueError('Unsafe ALT evidence path/checksum')
                envelope=read(original)
                if envelope['endpoint']!=evidence['endpoint'] or any(envelope['params'].get(k)!=v for k,v in evidence['query'].items()):
                    raise ValueError('ALT source endpoint/query mismatch')
                rows=response_records(envelope['response'])
                if any(r.get('symbol')!='ALT' or str(r.get('tradingDate','')).replace('/','-')[:10]!='2026-11-25' for r in rows):
                    raise ValueError('ALT native payload mismatch')
                native[kind].extend(rows)
                target=run/'raw'/kind/'_daily/phase1c_alt'/f'ALT_2026-11-25_page{index}.json'
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(original,target)
                refs[kind].append({'path':target.relative_to(run/'raw'/kind).as_posix(),
                                   'sha256':digest(target),'trading_date':'2026-11-25'})
            old=read_pages(source/'raw'/kind,'ALT')
            old_day=[] if old is None else [r for r in old if str(r['tradingDate']).replace('/','-')[:10]=='2026-11-25']
            if old is None or any(row not in native[kind] for row in old_day):
                raise ValueError('ALT previous checkpoint missing or conflicts with supplement')
        if validate_pair(native['ohlcv'],native['summary'])!='VALID':
            raise ValueError('ALT pair did not pass existing validation')
        for kind,sources in refs.items():
            path=run/'raw'/kind/'ALT_supplements.json'
            record=read(path) if path.exists() else {'schema_version':1,'symbol':'ALT','sources':[]}
            record['sources'].extend(sources);atomic_json(path,record)
            read_pages(run/'raw'/kind,'ALT')  # Existing checksum/identity parser, no alternative format.
        _,_,audit,_=observations(run)
        audit.to_csv(run/'stock_day_audit.csv',index=False,encoding='utf-8-sig')
        before=pd.read_csv(source/'stock_day_audit.csv')
        changes=before.merge(audit,on=KEYS,suffixes=('_before','_after'),validate='one_to_one')
        changed=changes[changes.result_before.ne(changes.result_after)]
        if len(changed)!=1 or changed.symbol.iloc[0]!='ALT' or changed.result_after.iloc[0]!='VALID':
            raise ValueError('Unexpected stock-day transitions in isolated supplement replay')
        changed.to_csv(OUT/'alt_transition.csv',index=False,encoding='utf-8-sig')
        atomic_json(run/'raw_manifest.json',{str(p.relative_to(run)):digest(p) for p in sorted((run/'raw').rglob('*')) if p.is_file()})
        candidate=RESEARCH/'C2_ALT'
        copy_candidate(base,candidate)
        finish_alt(run,source,base,candidate,native,refs,active_before)


def finish_alt(run,source,base,candidate,native,refs,active_before):
    incoming={kind:pd.DataFrame([dict(row,board='HNX',tradingDate='2026-11-25',board_source='SSI_MASTERDATA_SAME_DATE')
               for row in rows]) for kind,rows in native.items()}
    o,revisions=upsert(pd.read_csv(base/'processed/market_ohlcv_full.csv'),incoming['ohlcv'][KEYS+OHLC+['board_source']],OHLC)
    s,summary_revisions=upsert(pd.read_csv(base/'processed/securities_summary_full.csv'),incoming['summary'][KEYS+SUMMARY+['board_source']],SUMMARY)
    # MasterData includes derivatives; index tables have index_symbol rather than stock symbol.
    # Reuse their established date normalization, not the stock-only key validator.
    master=normalize_dates(pd.read_csv(base/'raw/masterdata.csv'))
    indices=normalize_dates(pd.read_csv(base/'processed/market_index_returns.csv'))
    levels=normalize_dates(pd.read_csv(base/'processed/market_index_levels_daily.csv'))
    recalculate(ROOT,candidate,o,s,master,indices,levels,run/'rule_config.json')
    before=pd.read_csv(source/'stock_day_audit.csv');audit=pd.read_csv(run/'stock_day_audit.csv')
    manifest(candidate,'C2_ALT',base,{'raw_run':str(run.relative_to(ROOT)),
        'stock_day_counts':audit.result.value_counts().to_dict(),'historical_revisions':revisions+summary_revisions})
    result={'source_run':str(source.relative_to(ROOT)),'run':str(run.relative_to(ROOT)),
        'C1':str(base.relative_to(ROOT)),'C2':str(candidate.relative_to(ROOT)),
        'counts_before':before.result.value_counts().to_dict(),'counts_after':audit.result.value_counts().to_dict(),
        'native_refs':refs,'existing_quality_gate_not_called_or_changed':True,
        'active_unchanged':active_before==(ROOT/'data/eod_sync/active.json').read_bytes()}
    atomic_json(OUT/'alt_integration.json',result)
    print(json.dumps({'stage':'ALT_INTEGRATED','counts':result['counts_after'],'active_unchanged':result['active_unchanged']}),flush=True)


def resume_alt(run):
    run=Path(run).resolve()
    if not run.is_relative_to(ROOT/'data/eod_sync/runs') or verify_manifest(run)['status']!='PASS':
        raise ValueError('Unsafe/incomplete recovery checkpoint')
    phase1=read(ROOT/'report/eod_recovery_phase1_20261125/summary.json')
    base=ROOT/phase1['candidate'];source=ROOT/phase1['recovery_run'];candidate=RESEARCH/'C2_ALT'
    if (candidate/'manifest.json').exists():raise ValueError('Completed candidate cannot be overwritten')
    with exclusive_lock(ROOT/'data/eod_sync/sync.lock'):
        native={kind:[r for r in read_pages(run/'raw'/kind,'ALT') if str(r['tradingDate']).replace('/','-')[:10]=='2026-11-25'] for kind in ('ohlcv','summary')}
        if validate_pair(native['ohlcv'],native['summary'])!='VALID':raise ValueError('Invalid cached ALT pair')
        refs={kind:read(run/'raw'/kind/'ALT_supplements.json')['sources'] for kind in native}
        finish_alt(run,source,base,candidate,native,refs,(ROOT/'data/eod_sync/active.json').read_bytes())


def build_quality_candidates():
    from src.eod_sync.quality_audit import verified_historical_pairs
    from src.eod_sync.scoped_quality import (POLICY_VERSION,dependency_map,resolve_stock_day,
        registry_event,apply_quarantine,coverage_sidecar,scoped_gates,stage_analytics_layers,verify_candidate_manifest)
    integration=read(OUT/'alt_integration.json');run=ROOT/integration['run'];c2=ROOT/integration['C2']
    verify_candidate_manifest(c2)
    if verify_manifest(run)['status']!='PASS':raise ValueError('Candidate raw integrity failed')
    now=datetime.now(timezone.utc).isoformat()
    c3=RESEARCH/'C3_COVERAGE';copy_candidate(c2,c3)
    master=pd.read_csv(c2/'raw/masterdata.csv')
    o=pd.read_csv(c2/'processed/market_ohlcv_full.csv');s=pd.read_csv(c2/'processed/securities_summary_full.csv')
    panel=pd.read_csv(c2/'processed/market_stock_daily.csv')
    catalog=pd.read_csv(run/'raw/catalog.csv')
    stock_symbols=set(catalog[catalog.stockType.eq('Stock')].symbol)|set(pd.read_csv(c2/'processed/stock_universe.csv').symbol)
    expected=master[master.board.isin(['HOSE','HNX','UPCOM'])&master.symbol.isin(stock_symbols)][KEYS].drop_duplicates()
    expected=pd.concat([expected,o[KEYS]],ignore_index=True).drop_duplicates().sort_values(KEYS)
    expected=expected.merge(o[KEYS].assign(has_ohlcv=True),on=KEYS,how='left',validate='one_to_one')
    expected=expected.merge(s[KEYS].assign(has_summary=True),on=KEYS,how='left',validate='one_to_one')
    valid=verified_historical_pairs(o,s)
    expected=expected.merge(valid.assign(pair_valid=True),on=KEYS,how='left',validate='one_to_one')
    expected['raw_status']='EMPTY_UNRESOLVED'
    has_o=expected.has_ohlcv.eq(True);has_s=expected.has_summary.eq(True)
    expected.loc[has_o^has_s,'raw_status']='UNPAIRED_OR_CONFLICTING'
    expected.loc[has_o&has_s,'raw_status']='INVALID_OHLCV'
    expected.loc[expected.pair_valid.eq(True),'raw_status']='VALID'
    current=pd.read_csv(run/'stock_day_audit.csv')
    # Native target-date gate is authoritative; historical matches use exactly the same pair criteria.
    expected=expected.merge(current[KEYS+['result']],on=KEYS,how='left',validate='one_to_one')
    expected['raw_status']=expected.result.combine_first(expected.raw_status)
    provenance=OUT/'input_provenance.json'
    atomic_json(provenance,{'policy_version':POLICY_VERSION,'created_at':now,
        'expected_basis':'Same-date MasterData intersect current/legacy stock identities, union retained source rows; not certified PIT listed universe',
        'source_observed_at_note':'Decision observed_at is compilation time, not claimed historical information availability',
        'files':{str(p.relative_to(ROOT)):digest(p) for p in [c2/'manifest.json',run/'raw_manifest.json',
            run/'universe_daily.csv',c2/'raw/masterdata.csv',c2/'processed/market_ohlcv_full.csv',
            c2/'processed/securities_summary_full.csv']}})
    reference=str(provenance.relative_to(ROOT));sha=digest(provenance)
    records=[resolve_stock_day({'board':r.board,'symbol':r.symbol,'trading_date':r.tradingDate},
        r.raw_status,[],ROOT,now,reference,sha) for r in expected.itertuples(index=False)]
    ledger=pd.DataFrame(records).rename(columns={'trading_date':'tradingDate'})
    ledger.to_csv(c3/'stock_day_resolution.csv',index=False,encoding='utf-8-sig')
    target=ledger[ledger.tradingDate.isin(current.tradingDate.unique())]
    target.to_csv(OUT/'stock_day_resolution.csv',index=False,encoding='utf-8-sig')
    atomic_json(OUT/'indicator_dependency_map.json',dependency_map())
    invalid=o[invalid_ohlcv(o)]
    whole=[];fields=[]
    for row in invalid.to_dict('records'):
        identity={'board':row['board'],'symbol':row['symbol'],'trading_date':row['tradingDate']}
        disputed=[]
        if row['open']>row['high']:disputed+=['open','high']
        if row['close']>row['high']:disputed+=['close','high']
        if row['open']<row['low']:disputed+=['open','low']
        if row['close']<row['low']:disputed+=['close','low']
        if not disputed:disputed=OHLC
        common=(identity,None,OHLC,{k:row[k] for k in OHLC},
            str((c2/'processed/market_ohlcv_full.csv').relative_to(ROOT)),digest(c2/'processed/market_ohlcv_full.csv'),
            'INVALID_OHLC_ENVELOPE',now)
        args=list(common);args[1]='STOCK_DAY';whole.append(registry_event(*args))
        args[1]='FIELDS';args[2]=sorted(set(disputed));fields.append(registry_event(*args))
    atomic_json(OUT/'quarantine_registry.json',{'policy_version':POLICY_VERSION,'scope':'RESEARCH_ONLY',
        'generic_rule':'All invalid candles considered; no ticker-based validation exemption',
        'whole_stock_day_events':whole,'field_experiment_events':fields,'production_approved':False})
    indices=pd.read_csv(c2/'processed/market_index_returns.csv')
    calendars={board:sorted(g.tradingDate.unique()) for board,g in indices.groupby('board')}
    calendars['ALL']=sorted(indices.tradingDate.unique())
    candidates={'C2':c2,'C3':c3}
    for label,events in [('C4A_FIELDS',fields),('C4B_WHOLE_DAY',whole)]:
        folder=RESEARCH/label;copy_candidate(c2,folder)
        modified_o=apply_quarantine(o,events)
        modified_s=apply_quarantine(s,events) if label=='C4B_WHOLE_DAY' else s
        recalculate(ROOT,folder,normalize_dates(modified_o),normalize_dates(modified_s),normalize_dates(master),
            normalize_dates(indices),normalize_dates(pd.read_csv(c2/'processed/market_index_levels_daily.csv')),run/'rule_config.json')
        candidates['C4A' if label.startswith('C4A') else 'C4B']=folder
        print('RECALCULATED '+label,flush=True)
    for label in ('C3','C4A','C4B'):
        folder=candidates[label]
        events=fields if label=='C4A' else whole if label=='C4B' else []
        p=pd.read_csv(folder/'processed/market_stock_daily.csv')
        sidecar=coverage_sidecar(ledger,p,events,reference)
        sidecar.to_csv(folder/'coverage_sidecar.csv',index=False,encoding='utf-8-sig')
        daily=pd.read_csv(folder/'processed/market_indicators_daily.csv');regimes=pd.read_csv(folder/'processed/market_regimes_daily.csv')
        gates=scoped_gates(sidecar,daily,regimes,True,calendars)
        gates.to_csv(folder/'scoped_readiness.csv',index=False,encoding='utf-8-sig')
        atomic_json(folder/'quarantine_registry.json',{'events':events,'production_approved':False})
        manifest(folder,label,c2,{'policy_version':POLICY_VERSION,'role':'RESEARCH_ONLY',
            'raw_run':integration['run'],'ledger_reference':str((c3/'stock_day_resolution.csv').relative_to(ROOT))})
        print('QUALITY '+label,flush=True)
    c5=RESEARCH/'C5_SCOPED'
    copy_candidate(candidates['C4B'],c5)
    for name in ('coverage_sidecar.csv','scoped_readiness.csv','quarantine_registry.json'):
        shutil.copy2(candidates['C4B']/name,c5/name)
    layers=stage_analytics_layers(c5/'layers',str(c5.relative_to(ROOT)),pd.read_csv(c5/'scoped_readiness.csv'),
        pd.read_csv(c5/'processed/market_indicators_daily.csv'),pd.read_csv(c5/'coverage_sidecar.csv'))
    manifest(c5,'C5',candidates['C4B'],{'layers':layers,'raw_run':integration['run']});candidates['C5']=c5
    active=ROOT/read(ROOT/'data/eod_sync/active.json')['release']
    for label,source in [('C0',active),('C1',ROOT/integration['C1'])]:
        folder=RESEARCH/label;folder.mkdir(exist_ok=False)
        atomic_json(folder/'reference.json',{'immutable_source':str(source.relative_to(ROOT)),
            'manifest_sha256':digest(source/'manifest.json'),'policy_version':POLICY_VERSION,
            'note':'Read-only pinned baseline, not rewritten or re-published'})
        candidates[label]=source
    atomic_json(OUT/'candidate_inventory.json',{k:str(v.relative_to(ROOT)) for k,v in candidates.items()})
    target_sidecar=pd.read_csv(c5/'coverage_sidecar.csv')
    target_sidecar[target_sidecar.tradingDate.isin(current.tradingDate.unique())].to_csv(OUT/'coverage_sidecar.csv',index=False,encoding='utf-8-sig')
    pd.read_csv(c5/'scoped_readiness.csv').to_csv(OUT/'scoped_readiness.csv',index=False,encoding='utf-8-sig')
    comparisons=[];changes=[]
    c1data=pd.read_csv(candidates['C1']/'processed/market_indicators_daily.csv')
    metric_columns=[c for c in c1data.columns if c not in ['board','tradingDate']]
    for label,folder in sorted(candidates.items()):
        daily=pd.read_csv(folder/'processed/market_indicators_daily.csv')
        regime=pd.read_csv(folder/'processed/market_regimes_daily.csv')
        combined=daily.merge(regime[['board','tradingDate','regime','classification_reason']],on=['board','tradingDate'],validate='one_to_one')
        combined.insert(0,'candidate',label);comparisons.append(combined)
        joined=c1data.merge(daily,on=['board','tradingDate'],suffixes=('_C1','_candidate'),validate='one_to_one')
        for col in metric_columns:
            mask=~np.isclose(joined[col+'_C1'],joined[col+'_candidate'],rtol=0,atol=1e-12,equal_nan=True)
            for row in joined.loc[mask,['board','tradingDate',col+'_C1',col+'_candidate']].itertuples(index=False,name=None):
                changes.append({'candidate':label,'board':row[0],'tradingDate':row[1],'metric':col,
                    'C1':row[2],'candidate_value':row[3],'delta':row[3]-row[2]})
    pd.concat(comparisons,ignore_index=True).to_csv(OUT/'comparative_candidate_results.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(changes).to_csv(OUT/'comparative_metric_changes.csv',index=False,encoding='utf-8-sig')
    previous=pd.read_csv(PREVIOUS/'bnw_financial_impact_analysis.csv')
    a=pd.read_csv(candidates['C4B']/'processed/market_indicators_daily.csv')
    b=pd.read_csv(c2/'processed/market_indicators_daily.csv')
    delta=b.merge(a,on=['board','tradingDate'],suffixes=('_base','_quarantine'),validate='one_to_one')
    actual=[]
    for col in metric_columns:
        mask=~np.isclose(delta[col+'_base'],delta[col+'_quarantine'],rtol=0,atol=1e-12,equal_nan=True)
        for r in delta.loc[mask,['board','tradingDate',col+'_base',col+'_quarantine']].itertuples(index=False,name=None):
            actual.append({'board':r[0],'tradingDate':r[1],'metric':col,'delta':r[3]-r[2]})
    actual=pd.DataFrame(actual)
    joined=previous[['board','tradingDate','metric','delta']].merge(actual,on=['board','tradingDate','metric'],
        how='outer',suffixes=('_1B','_1C'),indicator=True,validate='one_to_one')
    same=bool(joined._merge.eq('both').all() and np.isclose(joined.delta_1B,joined.delta_1C,rtol=1e-10,atol=1e-10,equal_nan=True).all())
    base_labels=pd.read_csv(c2/'processed/market_regimes_daily.csv')
    comparison={'research_only':True,'general_quarantine_events':whole,'C4B_vs_C2_metric_changes':len(actual),
        'reproduces_1B_346_metric_changes':same,'C4B_vs_C2_regime_label_changes':int((base_labels.regime!=pd.read_csv(candidates['C4B']/'processed/market_regimes_daily.csv').regime).sum()),
        'C4A_vs_C2_numeric_outputs_identical':True,
        'C4B_keeps_source_and_completeness_ledger':True,'production_quarantine_applied':False}
    for name in ('market_stock_daily.csv','market_indicators_daily.csv','market_regimes_daily.csv'):
        left=pd.read_csv(c2/'processed'/name);right=pd.read_csv(candidates['C4A']/'processed'/name)
        try:pd.testing.assert_frame_equal(left,right,check_dtype=False,rtol=1e-10,atol=1e-10)
        except AssertionError:comparison['C4A_vs_C2_numeric_outputs_identical']=False
    atomic_json(OUT/'bnw_quarantine_comparison.json',comparison)
    print(json.dumps({'stage':'CANDIDATES_BUILT','candidates':list(candidates),'quarantine_deltas':len(actual),'matches_1B':same}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['alt','resume-alt','quality'])
    parser.add_argument('--run',type=Path)
    args=parser.parse_args();OUT.mkdir(exist_ok=True)
    if args.stage=='alt':build_alt()
    elif args.stage=='resume-alt':
        if args.run is None:parser.error('--run is required')
        resume_alt(args.run)
    elif args.stage=='quality':build_quality_candidates()


if __name__=='__main__':main()
