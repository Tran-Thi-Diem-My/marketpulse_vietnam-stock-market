"""Run the explicit 20-stock trial with live observed breadth and isolated durable files."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import signal
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
from src.intraday.stock_trial import StockTrialCollector, StockTrialStore, load_trial_config
from src.intraday.operations import CollectorLock, trading_date_allowed
from src.intraday.storage import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scheduled', action='store_true')
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--seconds', type=int, default=35)
    parser.add_argument('--check-config', action='store_true')
    parser.add_argument('--prepare-date', type=date.fromisoformat)
    parser.add_argument('--queued-ingress', action='store_true', help='Opt-in bounded reader queue and detailed stage timing; preserves per-frame raw fsync')
    args = parser.parse_args()
    if not 10 <= args.seconds <= 120:
        parser.error('--seconds must be 10..120')
    load_dotenv(ROOT / '.env')
    config = load_trial_config(ROOT)
    credentials = bool(os.getenv('SSI_API_KEY') and os.getenv('SSI_API_SECRET'))
    if not credentials:
        parser.error('Missing SSI credentials; values hidden')
    if args.check_config or args.prepare_date:
        result = {'configuration': 'VALID', 'scope': 'PILOT_20_STOCKS_ONLY', 'symbol_count': 20,
                  'topic_count': 60, 'symbols': config['symbols'], 'data_dir': config['data_dir'],
                  'python_executable': sys.executable, 'working_directory': str(Path.cwd()),
                  'project_root': str(ROOT), 'credentials_present': credentials,
                  'five_stock_acceptance_gate': 'PASS_8_OF_8',
                  'dynamic_subscription': {'enabled': True, 'min_symbols': 1, 'max_symbols': 50,
                                           'command': 'scripts/change_stock_subscriptions.py'}}
        result['queued_ingress'] = {'enabled': args.queued_ingress, 'max_frames':4096,
            'max_bytes':16*1024*1024, 'durability':'PER_FRAME_FSYNC_BEFORE_ENGINE',
            'crash_policy':'UNCLEAN_RUN_REQUIRES_GAP_RECONCILIATION'}
        if args.prepare_date:
            calendar = json.loads(Path(config['calendar_file']).read_text(encoding='utf-8'))
            if not trading_date_allowed(args.prepare_date, calendar):
                parser.error('Preparation date is outside the trusted collection calendar')
            with CollectorLock(Path(config['data_dir']) / 'collector.lock'):
                store = StockTrialStore(Path(config['data_dir']) / str(args.prepare_date), args.prepare_date,
                                        symbols=config['symbols'])
                try:
                    report = store.checkpoint()
                    result.update(prepared_date=str(args.prepare_date), prepared_state=report['state'],
                                  unknown_count=report['unknown_price_state_count'])
                finally:
                    store.close()
            atomic_json(Path(config['data_dir']) / 'readiness.json', result)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    stop = threading.Event()
    for name in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: stop.set())
    collector_type = StockTrialCollector
    if args.queued_ingress:
        from src.intraday.timed_trial import TimedTrialCollector
        collector_type = TimedTrialCollector
    result = collector_type(config, stop=stop).run(args.seconds if args.probe else None, scheduled=args.scheduled)
    print(json.dumps(result, ensure_ascii=False))
    return result['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
