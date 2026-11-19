"""Five HOSE stocks, 08:55–15:05, independent from VNINDEX. No trading orders."""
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
from src.intraday.stock_pilot_collector import StockPilotCollector, load_stock_config
from src.intraday.stock_pilot_storage import StockPilotStore, TOPICS
from src.intraday.operations import CollectorLock, trading_date_allowed
from src.intraday.storage import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scheduled', action='store_true')
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--seconds', type=int, default=45)
    parser.add_argument('--check-config', action='store_true')
    parser.add_argument('--prepare-date', help='Prepare empty, explicitly NOT_STARTED evidence files; no network.')
    args = parser.parse_args()
    if not 10 <= args.seconds <= 120:
        parser.error('--seconds must be 10..120 for bounded probes')
    load_dotenv(ROOT / '.env')
    cfg = load_stock_config(ROOT)
    available = bool(os.getenv('SSI_API_KEY') and os.getenv('SSI_API_SECRET'))
    if not available:
        parser.error('Missing SSI credentials; values hidden')
    if args.check_config or args.prepare_date:
        result = {'configuration': 'VALID', 'python_executable': sys.executable,
            'working_directory': str(Path.cwd()), 'project_root': str(ROOT), 'credentials_present': available,
            'topic_count': len(TOPICS), 'data_dir': cfg['data_dir'], 'calendar_file': cfg['calendar_file']}
        if args.prepare_date:
            day = date.fromisoformat(args.prepare_date)
            calendar = json.loads(Path(cfg['calendar_file']).read_text(encoding='utf-8'))
            if not trading_date_allowed(day, calendar):
                parser.error('Requested preparation date not enabled by the trusted calendar')
            with CollectorLock(Path(cfg['data_dir']) / 'collector.lock'):
                store = StockPilotStore(Path(cfg['data_dir']) / str(day), day)
                try:
                    report = store.checkpoint()
                    result.update(prepared_date=str(day), prepared_state=report['state'])
                finally:
                    store.close()
            atomic_json(Path(cfg['data_dir']) / 'readiness.json', result)
        if sys.stdout:
            print(json.dumps(result, ensure_ascii=False))
        return 0
    stop = threading.Event()
    def halt(*_):
        stop.set()
    for name in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), halt)
    result = StockPilotCollector(cfg, stop=stop).run(args.seconds if args.probe else None, scheduled=args.scheduled)
    if sys.stdout:
        print(json.dumps(result, ensure_ascii=False))
    return result['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
