"""Evidence-first manual recovery of an immutable EOD run; no financial-rule changes."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
from concurrent.futures import ThreadPoolExecutor,as_completed
from uuid import uuid4

import pandas as pd

from src.eod_history import response_records
from src.eod_sync.collect import read_pages
from src.eod_sync.core import atomic_json, invalid_ohlcv, posix_relpath, resolve_manifest_path
from src.eod_sync.pipeline import observations


def verify_manifest(run):
    run=Path(run).resolve()
    manifest=json.loads((run/'raw_manifest.json').read_text(encoding='utf-8'))
    mismatches=[]
    for name,expected in manifest.items():
        try:
            path=resolve_manifest_path(run,name,run)
        except ValueError as exc:
            raise ValueError('Checkpoint manifest escaped its run') from exc
        actual=None
        if path.is_file():
            with path.open('rb') as stream:
                actual=hashlib.file_digest(stream,'sha256').hexdigest()
        if actual!=expected:
            mismatches.append(name.replace('\\','/'))
    return {'entries':len(manifest),'mismatches':mismatches,'status':'PASS' if not mismatches else 'FAIL'}


def diagnose(root,run,out):
    root,run,out=Path(root),Path(run),Path(out)
    out.mkdir(parents=True,exist_ok=True)
    integrity=verify_manifest(run)
    atomic_json(out/'checkpoint_integrity.json',integrity)
    if integrity['status']!='PASS':
        raise ValueError('Original raw/checkpoint integrity failed; recovery refused')
    universe,master,audit,output=observations(run)
    cache={}
    issues=[]
    for row in audit[~audit.result.isin(['VALID','EXPLICIT_NO_TRADE'])].itertuples(index=False):
        values={}
        for kind in ('ohlcv','summary'):
            key=(kind,row.symbol)
            if key not in cache:
                cache[key]=read_pages(run/'raw'/kind,row.symbol)
            records=cache[key]
            values[kind]=None if records is None else [r for r in records if str(r.get('tradingDate','')).replace('/','-')[:10]==row.tradingDate]
        issues.append({'trading_date':row.tradingDate,'board':row.board,'symbol':row.symbol,
            'field':'OHLCV/SecuritiesSummary daily pair','observed_values':json.dumps(values,ensure_ascii=False),
            'source':str(run.relative_to(root))+'/raw/{ohlcv,summary}/'+row.symbol+'_page*.json',
            'violated_rule':row.result,'cause':'Missing daily pair; source publication/no-trade not resolved' if row.result=='EMPTY_UNRESOLVED' else 'One endpoint absent or conflicting copies; source publication skew needs recheck',
            'action':'Retain UNKNOWN/unresolved; recheck source, never fill prices or zero volume',
            'validation_after':'UNRESOLVED'})
    invalid_path=run/'invalid_history.csv'
    if invalid_path.exists():
        for row in pd.read_csv(invalid_path).to_dict('records'):
            issues.append({'trading_date':str(row['tradingDate'])[:10],'board':row['board'],'symbol':row['symbol'],
                'field':'open/high/low/close/volume/value','observed_values':json.dumps(row,ensure_ascii=False),
                'source':'active release processed/market_ohlcv_full.csv; original historical raw retained',
                'violated_rule':'INVALID_RETAINED_HISTORY_REQUIRES_REFRESH','cause':'OHLC envelope invalid; verify SSI before any revision',
                'action':'Re-fetch exact symbol/day from SSI, retain original and new evidence','validation_after':'UNRESOLVED'})
    pd.DataFrame(issues).to_csv(out/'diagnosis_before.csv',index=False,encoding='utf-8-sig')
    grouped=audit.groupby(['tradingDate','board','result']).size().rename('stock_days').reset_index()
    grouped.to_csv(out/'stock_day_counts_before.csv',index=False,encoding='utf-8-sig')
    latest=max(audit.tradingDate)
    prior=set(audit[audit.tradingDate.lt(latest)&audit.result.eq('VALID')].symbol)
    retry=set(audit[audit.tradingDate.eq(latest)&~audit.result.isin(['VALID','EXPLICIT_NO_TRADE'])&audit.symbol.isin(prior)].symbol)
    retry |= set(audit[audit.result.eq('UNPAIRED_OR_CONFLICTING')].symbol)
    # Check persistent empty behavior on one real observed identity from each board.
    persistent=audit[audit.result.eq('EMPTY_UNRESOLVED')].groupby('board').head(1)
    retry |= set(persistent.symbol)
    summary={'run':str(run.relative_to(root)),'manifest':integrity,'expected_stock_days':len(audit),
             'counts':audit.result.value_counts().to_dict(),'latest_observed_day':latest,
             'retry_symbols':sorted(retry),'retry_count':len(retry),
             'retry_policy':'Latest unresolved symbols with prior real traded rows, all unpaired symbols, one persistent-empty sample per board',
             'known_never_observed_empty_not_assumed_no_trade':True}
    atomic_json(out/'diagnosis_before.json',summary)
    return summary


def clone_inputs(root,source,destination):
    root,source,destination=Path(root).resolve(),Path(source).resolve(),Path(destination).resolve()
    allowed=root/'data/eod_sync/runs'
    if not source.is_relative_to(allowed) or not destination.is_relative_to(allowed) or source==destination:
        raise ValueError('Recovery must use a separate run under data/eod_sync/runs')
    destination.mkdir(exist_ok=False)
    shutil.copytree(source/'raw',destination/'raw')
    for name in ('universe_daily.csv','universe_audit.json','plan.json','rule_config.json','collection.json'):
        shutil.copy2(source/name,destination/name)
    # Keep the old manifest as evidence, not as the validation manifest of refreshed inputs.
    shutil.copy2(source/'raw_manifest.json',destination/'source_raw_manifest.json')
    atomic_json(destination/'recovery_provenance.json',{'source_run':str(source.relative_to(root)),
        'created_at_utc':datetime.now(timezone.utc).isoformat(),'policy':'Original run immutable; native response replacements only if all previous rows retained identically.'})


def retains_every_old_row(old_rows,new_rows):
    if old_rows is None:
        return True
    key=lambda row:json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=False)
    return set(map(key,old_rows)).issubset(set(map(key,new_rows)))


def refresh_symbol(client,source,clone,symbol):
    if not re.fullmatch(r'[A-Z][A-Z0-9]{1,9}',symbol):
        raise ValueError('Unsafe symbol in recovery input')
    results=[]
    for kind,endpoint in [('ohlcv','/api/v3/data/ohlc'),('summary','/api/v3/data/securitiesSummary')]:
        first=source/'raw'/kind/(symbol+'_page1.json')
        params=json.loads(first.read_text(encoding='utf-8'))['params']
        query={k:v for k,v in params.items() if k not in ('pageIndex','pageSize')}
        fresh=clone/'raw/recovery_sources/fresh'/kind
        rows=client.pages(endpoint,query,fresh,symbol)
        old=read_pages(source/'raw'/kind,symbol)
        adopt=retains_every_old_row(old,rows)
        if adopt:
            prior=clone/'raw/recovery_sources/prior'/kind
            prior.mkdir(parents=True,exist_ok=True)
            for path in (clone/'raw'/kind).glob(symbol+'_page*.json'):
                if not path.resolve().is_relative_to(clone.resolve()):raise ValueError('Unsafe checkpoint path')
                path.rename(prior/path.name)
            for path in fresh.glob(symbol+'_page*.json'):
                shutil.copy2(path,clone/'raw'/kind/path.name)
        results.append({'symbol':symbol,'kind':kind,'old_rows':len(old) if old is not None else None,
                        'fresh_rows':len(rows),'decision':'ADOPT_NATIVE_RESPONSE' if adopt else 'RETAIN_OLD_REJECT_LOSS_OR_REVISION',
                        'old_source':str(first),'fresh_source':str(fresh/(symbol+'_page1.json'))})
    return results


def supplement_missing_pairs(client,run,workers=4):
    """Recover missing daily endpoints without modifying any native range response."""
    run=Path(run)
    _,_,audit,_=observations(run)
    jobs=[]
    for row in audit[audit.result.eq('UNPAIRED_OR_CONFLICTING')].itertuples(index=False):
        for kind,endpoint in [('ohlcv','/api/v3/data/ohlc'),('summary','/api/v3/data/securitiesSummary')]:
            old=read_pages(run/'raw'/kind,row.symbol)
            matches=[] if old is None else [r for r in old if str(r.get('tradingDate','')).replace('/','-')[:10]==row.tradingDate]
            if old is not None and not matches:
                jobs.append((row.symbol,row.tradingDate,kind,endpoint))
    batch=uuid4().hex[:12]
    def one(job):
        symbol,day,kind,endpoint=job
        if not re.fullmatch(r'[A-Z][A-Z0-9]{1,9}',symbol):raise ValueError('Unsafe supplement symbol')
        folder=run/'raw'/kind/'_daily'/batch
        query={'symbol':symbol,'from':day.replace('-','/'),'to':day.replace('-','/')}
        if kind=='ohlcv':query.update(timeFrame='1d',**{'from':query['from']+' 00:00:00','to':query['to']+' 23:59:59'})
        prefix=symbol+'_'+day
        rows=client.pages(endpoint,query,folder,prefix)
        sources=[]
        for path in sorted(folder.glob(prefix+'_page*.json')):
            with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            sources.append({'path':path.relative_to(run/'raw'/kind).as_posix(),'sha256':digest,'trading_date':day})
        return {'symbol':symbol,'day':day,'kind':kind,'source_rows':len(rows),'sources':sources}
    completed=[];failures=[]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(one,job):job for job in jobs}
        for future in as_completed(futures):
            try:completed.append(future.result())
            except Exception as exc:failures.append({'job':futures[future],'error_type':type(exc).__name__})
    grouped={}
    for result in completed:
        grouped.setdefault((result['kind'],result['symbol']),[]).extend(result['sources'])
    for (kind,symbol),sources in grouped.items():
        path=run/'raw'/kind/(symbol+'_supplements.json')
        manifest=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'schema_version':1,'symbol':symbol,'sources':[]}
        manifest['sources'].extend(sources)
        atomic_json(path,manifest)
    return {'requested':len(jobs),'completed':completed,'failures':failures}
