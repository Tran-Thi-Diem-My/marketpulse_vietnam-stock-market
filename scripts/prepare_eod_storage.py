"""Inventory and allowlisted migration plan. No cloud credentials or upload operations."""
from collections import defaultdict
from datetime import datetime,timezone
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.eod_sync.core import atomic_json,normalize_posix_ref,posix_relpath,resolve_manifest_path

OUT=ROOT/'report/eod_stageC_storage_20261125'
ALLOWED_SUFFIXES={'.csv','.json','.jsonl','.parquet','.txt','.png','.svg','.html'}


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def safe_source(path):
    name=path.name.lower()
    if name.startswith('.env') or any(x in name for x in ('credential','secret','token')):
        raise ValueError('Forbidden secret-bearing migration path')
    if path.suffix not in ALLOWED_SUFFIXES:raise ValueError('Non-data file in migration selection')
    if not path.resolve().is_relative_to(ROOT):raise ValueError('Migration source escaped workspace')


def make_plan():
    selected={}
    def add(path,role):
        path=Path(path);safe_source(path)
        if not path.is_file():raise FileNotFoundError(path)
        name=posix_relpath(path,ROOT)
        selected.setdefault(name,{'path':name,'bytes':path.stat().st_size,'sha256':sha(path),'roles':[]})['roles'].append(role)
    def tree(folder,role):
        for path in sorted(folder.rglob('*')):
            if path.is_file() and path.suffix in ALLOWED_SUFFIXES:add(path,role)
    historical=json.loads((ROOT/'data/eod_sync/active.json').read_text())
    provisional=json.loads((ROOT/'data/eod_sync/provisional_active.json').read_text())
    historical_dir=resolve_manifest_path(ROOT,historical['release'],ROOT/'data/eod_sync/releases')
    provisional_dir=resolve_manifest_path(ROOT,provisional['release'],ROOT/'data/eod_sync/provisional/releases')
    checkpoint=resolve_manifest_path(ROOT,provisional['input_run'],ROOT/'data/eod_sync/runs')
    producer=json.loads((provisional_dir/'manifest.json').read_text())
    if (sha(provisional_dir/'manifest.json')!=provisional.get('manifest_sha256') or
            producer.get('release_id')!=provisional.get('release_id') or producer.get('channel')!='PROVISIONAL'):
        raise ValueError('Provisional pointer/producer manifest binding mismatch')
    tree(historical_dir,'HISTORICAL_BOOTSTRAP_AND_FINANCIAL_REPLAY')
    tree(provisional_dir,'ACTIVE_PROVISIONAL_AND_DASHBOARD_CONTRACT')
    tree(checkpoint,'ONE_ACTIVE_INCREMENTAL_CHECKPOINT_AND_NATIVE_MANIFEST_CLOSURE')
    for name in ['active.json','provisional_active.json','session_ledger.json','status.json','provisional/history.json']:
        path=ROOT/'data/eod_sync'/name
        if path.exists():add(path,'PUBLICATION_POINTER_LEDGER_RETRY_STATE')
    for name in ['daily_ohlcv_sync.json','hose_collection_calendar.json','market_regime.json','eod_history.json']:
        add(ROOT/'configs'/name,'RUNNER_CONFIGURATION')
    # Keep exact registry evidence without migrating every research candidate.
    registry=json.loads((provisional_dir/'quarantine_registry.json').read_text())
    for event in registry.get('whole_stock_day_events',[])+registry.get('events',[]):
        ref=event.get('evidence_reference')
        if ref:
            source=resolve_manifest_path(ROOT,ref,ROOT)
            if sha(source)!=event['source_sha256']:raise ValueError('Quarantine provenance mismatch')
            add(source,'QUARANTINE_SOURCE_REFERENCE_ONLY_NOT_FULL_RESEARCH_CANDIDATE')
    for ref in ['data/eod_runs/250_sessions_2026-11-17/raw/ohlcv/UPCOM/BNW_page1.json',
                'data/eod_sync/evidence/phase1_20261125/BNW_daily_official.parquet']:
        path=ROOT/ref
        if path.exists():add(path,'RETAINED_INVALID_CANDLE_ORIGINAL_SOURCE_EVIDENCE')
    entries=sorted(selected.values(),key=lambda x:x['path'])
    unique={e['sha256']:e['bytes'] for e in entries}
    payload={'schema_version':1,'prepared_at_utc':datetime.now(timezone.utc).isoformat(),
        'scope':'PRIVATE_DATA_MIGRATION_PLAN_ONLY_NOT_AUTHORIZATION_TO_UPLOAD',
        'historical_pointer':historical,'provisional_pointer':provisional,
        'source_code_required_from_curated_checkout':True,
        'source_code_sha256':{n:sha(ROOT/n) for n in ['src/market_indicators.py','src/market_regime_classifier.py',
                                                     'src/eod_sync/pipeline.py','src/eod_sync/core.py']},
        'selection':'Both active producer releases in full to preserve existing manifest contracts, one canonical run, retry ledger/configs, exact registry evidence; excludes other candidates/clones/research/logs/WS',
        'files':entries,'logical_bytes':sum(e['bytes'] for e in entries),
        'unique_blob_bytes':sum(unique.values()),'unique_blob_count':len(unique),
        'remote_upload_authorized':False,'required_approvals':['Storage provider/account/cost','SSI private external storage authorization']}
    atomic_json(OUT/'bootstrap_plan.json',payload)
    print(json.dumps({'stage':'PLAN','files':len(entries),'logical_bytes':payload['logical_bytes'],
                      'unique_blob_bytes':payload['unique_blob_bytes']}),flush=True)
    return payload


def inventory(plan):
    selected={e['path'] for e in plan['files']}
    rows=[];sizes=defaultdict(list)
    for path in sorted((ROOT/'data').rglob('*')):
        if not path.is_file() or path.is_symlink():continue
        stat=path.stat();name=posix_relpath(path,ROOT)
        if name in selected:category='SELECTED_BOOTSTRAP_CHECKPOINT_OR_ACTIVE'
        elif '/research/' in name or '/candidates/' in name:category='RESEARCH_OR_UNPUBLISHED_CANDIDATE_REPRODUCIBLE'
        elif '/runs/' in name and 'eod_sync/' in name:category='OTHER_EOD_RUN_OR_RAW_CLONE_RETAIN_LOCAL'
        elif 'eod_sync/releases/' in name:category='INACTIVE_HISTORICAL_RELEASE_RETAIN_LOCAL'
        elif 'eod_sync/' in name:category='EOD_EVIDENCE_CACHE_OR_REGENERABLE_LOG'
        elif 'eod_runs/' in name:category='ORIGINAL_HISTORICAL_SOURCE_ARCHIVE_RETAIN_LOCAL'
        else:category='OTHER_PRODUCT_DATA_NOT_IN_STAGE_C_UPLOAD_SCOPE'
        row={'path':name,'bytes':stat.st_size,'mtime_ns':stat.st_mtime_ns,'category':category,
             'selected':name in selected}
        rows.append(row)
        if '/eod_sync/' in name or '/eod_runs/' in name:sizes[stat.st_size].append(row)
    import csv
    with (OUT/'data_inventory.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    categories=defaultdict(lambda:{'files':0,'bytes':0})
    for row in rows:
        categories[row['category']]['files']+=1;categories[row['category']]['bytes']+=row['bytes']
    atomic_json(OUT/'inventory_summary.json',{'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'categories':categories,
        'selected_logical_bytes':plan['logical_bytes'],'selected_unique_blob_bytes':plan['unique_blob_bytes'],
        'no_source_deleted':True,'historical_2_87GB_not_used':True})
    duplicate_groups=[];checked=0;unstable=[]
    for size,group in sizes.items():
        if size==0 or len(group)<2:continue
        by_hash=defaultdict(list)
        for row in group:
            path=ROOT/row['path'];digest=sha(path);after=path.stat()
            if after.st_size!=size or after.st_mtime_ns!=row['mtime_ns']:
                unstable.append(row['path']);continue
            by_hash[digest].append(row['path']);checked+=1
        for digest,names in by_hash.items():
            if len(names)>1:duplicate_groups.append({'sha256':digest,'bytes_each':size,
                'copies':len(names),'duplicate_bytes':size*(len(names)-1),'paths':names})
        if checked and checked%1000<20:
            atomic_json(OUT/'inventory_progress.json',{'hashed_files':checked})
    atomic_json(OUT/'duplicate_inventory.json',{'scope':'Exact bytes, EOD only, same-size groups; not semantic payload dedup',
        'hashed_files':checked,'duplicate_bytes':sum(g['duplicate_bytes'] for g in duplicate_groups),
        'unstable_files_excluded':unstable,'groups':duplicate_groups,'deletion_performed':False})
    print(json.dumps({'stage':'INVENTORIED','files':len(rows),'bytes':sum(r['bytes'] for r in rows),
        'duplicate_bytes':sum(g['duplicate_bytes'] for g in duplicate_groups)}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--inventory',action='store_true')
    args=parser.parse_args();OUT.mkdir(exist_ok=True);plan=make_plan()
    if args.inventory:inventory(plan)
