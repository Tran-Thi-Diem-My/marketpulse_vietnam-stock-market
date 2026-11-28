"""Read-only latency forensics. Distinguishes observations from causal hypotheses."""
import argparse
from collections import defaultdict
import csv
from datetime import datetime
import hashlib
import heapq
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def summary(values):
    if not values:
        return None
    values = sorted(values)
    return {'n': len(values), 'min': values[0], 'p50': values[len(values)//2],
            'p95': values[int((len(values)-1)*.95)], 'p99': values[int((len(values)-1)*.99)], 'max': values[-1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, type=lambda value: datetime.strptime(value, '%Y-%m-%d').date())
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / 'report'):
        parser.error('Write diagnostics only under report/')
    out.mkdir(parents=True, exist_ok=True)
    source = ROOT / 'data/intraday/stock_trial_20' / str(args.date)
    paths = [source / 'websocket_raw.jsonl', source / 'connection_events.jsonl',
             ROOT / f'data/intraday/processed/vnindex_{args.date}.csv',
             ROOT / 'src/intraday/stock_trial.py', ROOT / 'src/intraday/stock_pilot_collector.py',
             ROOT / 'src/intraday/stock_pilot_storage.py', ROOT / 'src/intraday/storage.py']
    hashes = {str(p.relative_to(ROOT)): hashlib.file_digest(p.open('rb'), 'sha256').hexdigest() for p in paths}
    vn = ZoneInfo('Asia/Ho_Chi_Minh')
    phases, per_minute, gaps = defaultdict(list), defaultdict(lambda: {'n': 0, 'over10': 0, 'max': 0}), []
    top, previous, spike_rows = [], None, []
    with paths[0].open(encoding='utf-8') as handle:
        for line_no, line in enumerate(handle, 1):
            envelope = json.loads(line)
            received = datetime.fromisoformat(envelope['received_at'])
            if previous:
                seconds = (received - previous).total_seconds()
                if seconds > 2:
                    gaps.append({'from': previous.isoformat(), 'to': received.isoformat(),
                                 'seconds': seconds, 'next_raw_line': line_no})
            previous = received
            frame = envelope.get('frame', {})
            topic = frame.get('topic', '') if isinstance(frame, dict) else ''
            if envelope.get('direction') != 'RECEIVED' or not topic.startswith(('trade.', 'quote.')):
                continue
            data = frame['data']
            if isinstance(data, str):
                data = json.loads(data)
            stamp = datetime.fromisoformat(data['t'].replace('/', '-')).replace(tzinfo=vn)
            lag = (received - stamp).total_seconds()
            kind = topic.split('.')[0]
            phase = 'closing' if stamp.strftime('%H:%M:%S') >= '14:30:00' else 'before1430'
            phases[kind + '_' + phase].append(lag)
            key = received.strftime('%H:%M') + ':' + kind
            per_minute[key]['n'] += 1
            per_minute[key]['over10'] += lag > 10
            per_minute[key]['max'] = max(per_minute[key]['max'], lag)
            row = {'raw_line': line_no, 'raw_id': envelope['raw_id'], 'symbol': data['s'],
                   'source_at': stamp.isoformat(), 'received_at': received.isoformat(), 'lag_seconds': lag}
            if kind == 'trade':
                heapq.heappush(top, (lag, line_no, row))
                if len(top) > 20:
                    heapq.heappop(top)
            if '10:01:30' <= received.strftime('%H:%M:%S') <= '10:04:40':
                spike_rows.append({**row, 'kind': kind})
    with (out / 'stock_spike_rows.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['raw_line','raw_id','symbol','source_at','received_at','lag_seconds','kind'])
        writer.writeheader(); writer.writerows(spike_rows)
    index_rows, index_lags = [], []
    with paths[2].open(encoding='utf-8-sig') as handle:
        for row in csv.DictReader(handle):
            if not row.get('event_time'):
                continue
            received, stamp = datetime.fromisoformat(row['received_at']), datetime.fromisoformat(row['event_time'])
            lag = (received - stamp).total_seconds()
            index_lags.append(lag)
            if '10:01:30' <= received.strftime('%H:%M:%S') <= '10:04:40':
                index_rows.append({'raw_id': row['raw_id'], 'received_at': row['received_at'],
                                   'source_at': row['event_time'], 'lag_seconds': lag})
    (out / 'vnindex_spike_rows.json').write_text(json.dumps(index_rows, indent=2), encoding='utf-8')
    heartbeat = []
    for line in paths[1].read_text(encoding='utf-8').splitlines():
        event = json.loads(line)
        if '10:01:30' <= event['at'][11:19] <= '10:04:40':
            heartbeat.append(event)
    result = {'session_date': str(args.date), 'lag_definition': 'recorded receive wall clock minus SSI event wall clock; not pure network latency',
              'stock_latency': {key: summary(values) for key, values in phases.items()},
              'vnindex_latency': summary(index_lags), 'worst_trades': [row for _, _, row in sorted(top, reverse=True)],
              'longest_recorded_gaps': sorted(gaps, key=lambda row: row['seconds'], reverse=True)[:30],
              'receive_gap_caveat': 'Missing recorded frames alone does not distinguish no server traffic from stalled application, socket/network buffering or host pause.',
              'minute_statistics': dict(per_minute), 'stock_heartbeat_near_spike': heartbeat,
              'code_findings': [
                  'Receive timestamp is sampled after ws.recv and json.loads; no network arrival or recv-start timestamp.',
                  'Each stock raw frame is flushed and fsynced synchronously before observe/parser/engine.',
                  'Full breadth_minutes.json and other checkpoint files are rewritten synchronously on the receive thread.',
                  'Dynamic status persistence also runs on the receive loop every five seconds.'],
              'attribution': {'ssi_only': 'NOT_PROVEN', 'pipeline_only': 'NOT_PROVEN',
                              'normal_four_second_floor': 'Current HTTP-clock comparisons and stopped W32Time support clock-offset contribution; historical correction not established.',
                              'stock_spike': 'Both collectors affected; common host/network/provider pause plus stock backlog are candidates, not isolated proof.',
                              'standby': 'Nearby 10:00:37 exit and 10:06:05 entry do not align with principal 10:02/10:03 pauses; not sufficient to assign causality.'},
              'missing_measurements': ['historical clock offset/NTP evidence', 'socket arrival / recv start/end monotonic timestamps',
                                       'journal fsync and checkpoint duration at the incident', 'CPU/RSS/disk/network telemetry at incident',
                                       'independent same-topic receiver with verified clock for SSI/network discrimination'],
              'source_hashes': hashes,
              'source_unchanged': all(hashlib.file_digest((ROOT/name).open('rb'), 'sha256').hexdigest() == value for name, value in hashes.items())}
    (out / 'diagnosis.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'worst_trade': result['worst_trades'][0], 'vnindex_summary': result['vnindex_latency'],
                      'source_unchanged': result['source_unchanged'], 'attribution': result['attribution']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
