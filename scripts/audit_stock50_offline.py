"""Replay the saved twenty into a fifty-stock staging engine; absent stocks stay UNKNOWN."""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.stock_breadth_engine import StockBreadthEngine
from src.intraday.stock_breadth_protocol import parse_trade, timestamp
from src.intraday.trial_readiness import validate_staged_config, volume_observation, snapshot_checks


def main():
    out = ROOT / 'report/stock50_preparation_20261120'
    source = ROOT / 'data/intraday/stock_trial_20/2026-11-20'
    read = lambda p: json.loads(p.read_text(encoding='utf-8'))
    staged = read(ROOT / 'configs/stock_breadth_trial_50_staged.json')
    symbols = validate_staged_config(staged, read(ROOT / 'configs/stock_breadth_trial.json'),
                                    read(ROOT / 'report/vn100_vndirect_20261120/constituents_and_candidate50.json'))
    reference = read(source / 'references.json')
    engine = StockBreadthEngine('2026-11-20', reference, symbols)
    previous, gaps, outcomes, lags = {}, [], Counter(), []
    digest = hashlib.sha256()
    start = time.perf_counter()
    line_count = 0
    with (source / 'websocket_raw.jsonl').open('rb') as handle:
        for line_count, line in enumerate(handle, 1):
            digest.update(line)
            envelope = json.loads(line)
            if envelope.get('direction') == 'INTERNAL':
                if envelope.get('frame', {}).get('event') == 'UNIVERSE_COMMITTED':
                    raise ValueError('Static overlay audit requires an unchanged control universe')
                continue
            event = parse_trade(envelope, '2026-11-20', line_count, symbols)
            if event is None:
                continue
            observation = volume_observation(event, previous.get(event.symbol))
            if observation:
                gaps.append(observation)
            previous[event.symbol] = event
            outcomes[engine.apply(event)] += 1
            lags.append((event.received_at - event.source_at).total_seconds())
    final20 = read(source / 'breadth_latest.json')
    final50 = engine.snapshot(timestamp(final20['as_of']))
    restored = StockBreadthEngine.restore(engine.dump())
    restart_match = restored.snapshot(timestamp(final20['as_of'])) == final50
    minutes = read(source / 'breadth_minutes.json')['snapshots']
    lags.sort()
    snapshot_pass = all(snapshot_checks(s) for s in minutes + [final20])
    result = {'status': 'PASS' if (restart_match and snapshot_pass
              and final50['UNKNOWN'] == 30
              and all(final50[k] == final20[k] for k in ('A', 'D', 'U', 'net_breadth'))) else 'FAIL',
              'mode': 'OFFLINE_20_OBSERVED_PLUS_30_UNKNOWN', 'activation_allowed': False,
              'scope': 'PILOT_50_STOCKS_ONLY', 'raw_lines': line_count, 'raw_sha256': digest.hexdigest(),
              'outcomes': dict(outcomes), 'offline_engine_seconds': time.perf_counter() - start,
              'offline_timing_is_not_live_load_test': True,
              'trade_latency_seconds': {'p50': lags[len(lags)//2], 'p95': lags[int((len(lags)-1)*.95)],
                                       'p99': lags[int((len(lags)-1)*.99)], 'max': max(lags)},
              'minute_count': len(minutes), 'control_snapshot_checks': snapshot_pass,
              'final_counts': {k: final50[k] for k in ('N', 'A', 'D', 'U', 'UNKNOWN', 'net_breadth')},
              'state_dump_restore_match': restart_match, 'volume_observations': gaps,
              'volume_categories': dict(Counter(g['category'] for g in gaps)),
              'volume_policy': 'Retain all alerts. Isolate common-time ATC candidates; no auto-resolution, q/v rewriting or price interpolation.',
              'limitation': 'Only twenty real traded symbols available. This does not prove live 150-topic capacity or upstream losslessness.'}
    (out / 'offline_replay.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'offline_final50.json').write_text(json.dumps(final50, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('status', 'raw_lines', 'final_counts', 'volume_categories', 'state_dump_restore_match')}))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
