"""Manual phase-1 recovery: audit, safe checkpoint clone, optional targeted refresh, existing validation."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
from src.eod_sync.core import atomic_json,exclusive_lock,invalid_ohlcv
from src.eod_sync.client import DailySSI
from src.eod_sync.pipeline import validate_and_build
from src.eod_sync.recovery import diagnose,clone_inputs,refresh_symbol,verify_manifest,supplement_missing_pairs
import pandas as pd


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--execute',action='store_true',help='Replay in an isolated new run; existing quality gate controls any publication')
    parser.add_argument('--supplement-missing',action='store_true',help='Use verified native single-day responses for absent endpoints; no synthetic range response')
    args=parser.parse_args()
    source=args.source_run.resolve();out=args.output.resolve()
    if not source.is_relative_to(ROOT/'data/eod_sync/runs') or not out.is_relative_to(ROOT/'report'):
        parser.error('Run/output must stay under project runs/report respectively')
    if args.refresh and not args.execute:parser.error('--refresh requires --execute')
    if args.supplement_missing and not args.execute:parser.error('--supplement-missing requires --execute')
    with exclusive_lock(ROOT/'data/eod_sync/sync.lock'):
        before=json.loads((ROOT/'data/eod_sync/active.json').read_text(encoding='utf-8'))
        summary=diagnose(ROOT,source,out)
        print(json.dumps({'stage':'DIAGNOSED','retry_symbols':summary['retry_count'],'counts':summary['counts']}),flush=True)
        if not args.execute:return 0
        clone=ROOT/'data/eod_sync/runs'/('recovery_'+summary['latest_observed_day']+'_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        clone_inputs(ROOT,source,clone)
        results=[];failures=[]
        if args.refresh:
            load_dotenv(ROOT/'.env')
            client=DailySSI(4,clone/'recovery_http_events.jsonl')
            # Explicitly recheck the invalid retained BNW candle; no guessed repair.
            query={'symbol':'BNW','from':'2026/04/14 00:00:00','to':'2026/04/14 23:59:59','timeFrame':'1d'}
            try:
                bnw=client.pages('/api/v3/data/ohlc',query,clone/'raw/recovery_sources/retained_history','BNW')
                check={'symbol':'BNW','day':'2026-04-14','source_rows':bnw,
                       'valid_ohlcv':bool(bnw) and not invalid_ohlcv(pd.DataFrame(bnw)[['open','high','low','close','volume','value']].astype(float)).any(),
                       'action':'Evidence only; no historical value modified'}
            except Exception as exc:
                check={'symbol':'BNW','day':'2026-04-14','valid_ohlcv':False,
                       'error_type':type(exc).__name__,'action':'Keep historical blocker, continue other recovery work'}
            atomic_json(out/'bnw_recheck.json',check)
            with ThreadPoolExecutor(max_workers=4) as pool:
                jobs={pool.submit(refresh_symbol,client,source,clone,s):s for s in summary['retry_symbols']}
                for i,future in enumerate(as_completed(jobs),1):
                    try:results.extend(future.result())
                    except Exception as exc:failures.append({'symbol':jobs[future],'error_type':type(exc).__name__})
                    if i%25==0 or i==len(jobs):
                        atomic_json(out/'refresh_progress.json',{'completed':i,'total':len(jobs),'failures':failures})
                        print(f'REFRESH {i}/{len(jobs)} failed={len(failures)}',flush=True)
            atomic_json(out/'refresh_results.json',results)
            atomic_json(out/'refresh_failures.json',failures)
        if args.supplement_missing:
            load_dotenv(ROOT/'.env')
            client=DailySSI(4,clone/'supplement_http_events.jsonl')
            supplemented=supplement_missing_pairs(client,clone)
            atomic_json(out/'supplement_results.json',supplemented)
            print(json.dumps({'stage':'SUPPLEMENTED','requests':supplemented['requested'],
                              'failures':len(supplemented['failures'])}),flush=True)
        result=validate_and_build(ROOT,clone)
        after=json.loads((ROOT/'data/eod_sync/active.json').read_text(encoding='utf-8'))
        audit=pd.read_csv(clone/'stock_day_audit.csv')
        audit.groupby(['tradingDate','board','result']).size().rename('stock_days').reset_index().to_csv(out/'stock_day_counts_after.csv',index=False,encoding='utf-8-sig')
        final={'source_run':str(source.relative_to(ROOT)),'recovery_run':str(clone.relative_to(ROOT)),
               'result':result,'before_counts':summary['counts'],'after_counts':audit.result.value_counts().to_dict(),
               'refresh_failures':failures,'original_manifest_after':verify_manifest(source),
               'active_before':before,'active_after':after,'active_unchanged':before==after,
               'notes':['Native response replaces copied checkpoint only when every previous row remains identical.',
                        'No missing source row is filled; no candle price or financial threshold modified.',
                        'Default sync status is left to Windows scheduler; this recovery has its own status/evidence.']}
        atomic_json(out/'recovery_result.json',final)
        print(json.dumps({'stage':'VALIDATED','status':result['status'],'reasons':result.get('reasons'),
                          'before':summary['counts'],'after':final['after_counts'],'active_unchanged':before==after}),flush=True)
        return 0 if result['status']=='UP_TO_DATE' else 2


if __name__=='__main__':raise SystemExit(main())
