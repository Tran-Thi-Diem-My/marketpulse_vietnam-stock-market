"""Independent daily SSI synchronization; run --help for safe backfill/replay options."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_sync.core import VN, atomic_json, exclusive_lock, latest_expected
from src.eod_sync.client import DailySSI
from src.eod_sync.collect import collect
from src.eod_active import processed_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from-date')
    parser.add_argument('--to-date')
    parser.add_argument('--refresh-from')
    parser.add_argument('--refresh-to')
    parser.add_argument('--collect-only', action='store_true')
    parser.add_argument('--replay', type=Path, help='Rebuild from immutable collected run; no network')
    parser.add_argument('--scheduled', action='store_true')
    args = parser.parse_args()
    config = json.loads((ROOT / 'configs/daily_ohlcv_sync.json').read_text(encoding='utf-8'))
    now = datetime.now(VN)
    if args.scheduled and now.strftime('%H:%M') < config['scheduled_time_vietnam']:
        print('NOT_DUE'); return 0
    store = ROOT / 'data/eod_sync'
    status_path = store / 'status.json'
    import pandas as pd
    synced = None
    status = {'status': 'SYNCING', 'started_at': now.isoformat(), 'latest_synced_trading_date': synced,
        'latest_available_trading_date': None, 'latest_expected_trading_date': None, 'api_health': 'NOT_CHECKED'}
    try:
        with exclusive_lock(store / 'sync.lock'):
            try:
                current = pd.read_csv(processed_dir(ROOT) / 'market_ohlcv_full.csv')
                synced = str(current.tradingDate.max())[:10]
                status['latest_synced_trading_date'] = synced
                calendar = json.loads((ROOT / config['calendar']).read_text(encoding='utf-8'))
                expected = latest_expected(now, calendar)
                status['latest_expected_trading_date'] = expected
                atomic_json(status_path, status)
                if bool(args.refresh_from) != bool(args.refresh_to):
                    raise ValueError('Both --refresh-from and --refresh-to are required')
                start = args.refresh_from or args.from_date or str((pd.Timestamp(synced) + pd.Timedelta(days=1)).date())
                end = args.refresh_to or args.to_date or expected
                for value in [start, end]:
                    datetime.strptime(value, '%Y-%m-%d')
                if end > expected:
                    raise ValueError('Requested session has not closed or calendar is unverified')
                if start > end and not args.replay:
                    status.update(status='UP_TO_DATE' if synced >= expected else 'STALE', latest_available_trading_date=synced,
                                  api_health='NOT_CHECKED', note='No missing expected sessions; no HTTP freshness claim')
                    atomic_json(status_path, status); print(json.dumps(status)); return 0 if status['status'] == 'UP_TO_DATE' else 2
                load_dotenv(ROOT / '.env')
                run = args.replay.resolve() if args.replay else store / 'runs' / f'{start}_{end}'
                if not args.replay and (run / 'collection.json').exists():
                    # Completed attempts are immutable. Retry rechecks delayed/empty source data.
                    run = store / 'runs' / f'{start}_{end}_{now:%Y%m%dT%H%M%S}'
                if args.replay and not run.is_relative_to((store / 'runs').resolve()):
                    raise ValueError('Replay path must belong to data/eod_sync/runs')
                run.mkdir(parents=True, exist_ok=True)
                if not args.replay:
                    atomic_json(run / 'plan.json', {'start': start, 'end': end,
                        'expected_sessions': [d for d in calendar['trading_dates'] if start <= d <= end
                                              and d not in calendar.get('closed_dates', [])],
                        'calendar_source': config['calendar'], 'allow_refresh': bool(args.refresh_from)})
                if not args.replay:
                    client = DailySSI(config['requests_per_second'], run / 'http_events.jsonl')
                    failures = collect(client, ROOT, run, start, end, config['workers'])
                    status['api_health'] = 'DEGRADED' if failures else 'OK'
                else:
                    status['api_health'] = 'OFFLINE_REPLAY'
                status['run'] = str(run.relative_to(ROOT))
                if args.collect_only:
                    status.update(status='PARTIAL', reason='COLLECT_ONLY_NOT_VALIDATED')
                else:
                    from src.eod_sync.pipeline import validate_and_build
                    result = validate_and_build(ROOT, run, allow_refresh=bool(args.refresh_from))
                    status.update(result)
                    if status['status'] == 'UP_TO_DATE' and status['latest_synced_trading_date'] < expected:
                        status['status'] = 'STALE'
                status['finished_at'] = datetime.now(VN).isoformat()
                atomic_json(status_path, status)
                print(json.dumps(status, ensure_ascii=True), flush=True)
                return 0 if status['status'] == 'UP_TO_DATE' else 2
            except Exception as exc:
                # Exception text from providers/URLs is deliberately excluded from public status.
                status.update(status='ERROR', api_health='ERROR', error_type=type(exc).__name__,
                              finished_at=datetime.now(VN).isoformat())
                atomic_json(status_path, status)
                raise
    except BlockingIOError:
        print('ALREADY_RUNNING'); return 0


if __name__ == '__main__':
    sys.exit(main())
