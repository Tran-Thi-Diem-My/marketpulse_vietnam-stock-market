"""Submit a versioned universe change to the running trial; never opens/closes a websocket."""
import argparse
from datetime import timedelta
import json
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.protocol import now_vn
from src.intraday.operations import CollectorLock
from src.intraday.stock_breadth_protocol import timestamp, validate_dynamic_symbols
from src.intraday.stock_breadth_replay import read_json
from src.intraday.storage import atomic_json
from src.intraday.dynamic_subscription import TERMINAL


def submit_change(root, symbols, base_revision, clock=now_vn, ttl_seconds=120):
    symbols = validate_dynamic_symbols(symbols)
    now = clock()
    request_id = uuid4().hex
    request = {'request_id': request_id, 'session_date': now.date().isoformat(),
               'created_at': now.isoformat(), 'expires_at': (now + timedelta(seconds=ttl_seconds)).isoformat(),
               'base_revision': base_revision, 'symbols': list(symbols)}
    atomic_json(root / 'subscription_requests' / (request_id + '.json'), request)
    return request


def tokens(values):
    return [s.strip().upper() for value in (values or []) for s in value.split(',') if s.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--add', nargs='+')
    parser.add_argument('--remove', nargs='+')
    parser.add_argument('--set', nargs='+', dest='symbols')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--probe-run', help='Control only this isolated probe UUID, not the scheduled collector')
    parser.add_argument('--wait', type=float, default=15, help='Wait 0..60 seconds for result; 0 only queues')
    args = parser.parse_args()
    if not 0 <= args.wait <= 60:
        parser.error('--wait must be 0..60')
    root = ROOT / 'data/intraday/stock_trial_20'
    if args.probe_run:
        if not re.fullmatch(r'[a-f0-9]{32}', args.probe_run):
            parser.error('Invalid probe UUID')
        root = root / 'probes' / args.probe_run
    status_path = root / 'dynamic_subscription_status.json'
    if args.status:
        print(json.dumps(read_json(status_path) if status_path.exists() else {'connected': False, 'phase': 'NOT_RUNNING'}, ensure_ascii=False))
        return 0
    if args.symbols and (args.add or args.remove):
        parser.error('--set cannot be combined with --add/--remove')
    if not (args.symbols or args.add or args.remove):
        parser.error('Use --add, --remove, --set or --status')
    with CollectorLock(root / 'subscription_command.lock'):
        if not status_path.exists():
            parser.error('Collector is not connected; start it or wait for its scheduled session')
        status, now = read_json(status_path), now_vn()
        if (not status['connected'] or status['session_date'] != now.date().isoformat()
                or (now - timestamp(status['heartbeat_at'])).total_seconds() > 15):
            parser.error('No fresh connected collector for this session')
        current = status['active_symbols']
        adding, removing = tokens(args.add), tokens(args.remove)
        if set(adding) & set(removing):
            parser.error('The same symbol cannot be added and removed')
        if set(removing) - set(current):
            parser.error('Cannot remove a symbol outside the active universe')
        target = tokens(args.symbols) if args.symbols else [s for s in current if s not in removing]
        if not args.symbols:
            target += [s for s in dict.fromkeys(adding) if s not in target]
        try:
            request = submit_change(root, target, status['active_revision'])
        except ValueError as exc:
            parser.error(str(exc))
    path = root / 'subscription_results' / (request['request_id'] + '.json')
    until = time.monotonic() + args.wait
    while time.monotonic() < until:
        if path.exists():
            result = read_json(path)
            if result['state'] in TERMINAL:
                print(json.dumps(result, ensure_ascii=False))
                return 0 if result['state'] == 'APPLIED' else 2
        time.sleep(.2)
    result = read_json(path) if path.exists() else {'request_id': request['request_id'], 'state': 'QUEUED'}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if args.wait == 0 or result['state'] == 'APPLIED' else 3


if __name__ == '__main__':
    raise SystemExit(main())
