"""Read stock journals and optionally fetch SSI 1m candles into a separate audit folder.

No collector, production report, EOD data or scheduled task is changed.
Volume continuity is evidence about trade quantities, not proof of every WS message.
"""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SYMBOLS = ('FPT', 'HPG', 'SSI', 'TCB', 'VNM')
SOURCES = [
    'https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData',
    'https://developers.ssi.com.vn/en/docs/api-reference/connectWebSocket',
    'https://developers.ssi.com.vn/en/docs/faq/websocket',
    'https://developers.ssi.com.vn/en/docs/api-reference/data-ohlc',
    'https://developers.ssi.com.vn/en/docs/api-reference/data-marketFile',
]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')


def audit_trades(journal, day):
    stocks = {s: {'count': 0, 'sum_q': Decimal(0), 'last_v': Decimal(0),
                  'volume_discontinuities': 0, 'nonpositive_q': 0,
                  'source_date_mismatches': 0, 'examples': [], 'first': None, 'last': None,
                  'observed_high': None, 'observed_low': None, 'minutes': {}} for s in SYMBOLS}
    topics, frame_keys, payload_keys = Counter(), set(), set()
    previous_receive, max_gap = None, 0
    digest = hashlib.sha256()
    records = 0
    with journal.open('rb') as handle:
        for line in handle:
            digest.update(line)
            e = json.loads(line)  # Fail on corrupt/truncated lines; never repair audit inputs.
            records += 1
            if e.get('direction') != 'RECEIVED':
                continue
            f = e['frame']
            frame_keys.update(f)
            now = datetime.fromisoformat(e['received_at'])
            if previous_receive:
                max_gap = max(max_gap, (now - previous_receive).total_seconds())
            previous_receive = now
            topic = f.get('topic', '')
            topics[topic] += 1
            base = topic.split('@')[0]
            if base not in {f'trade.{s}' for s in SYMBOLS}:
                continue
            d = f['data']
            d = json.loads(d) if isinstance(d, str) else d
            if d['s'] != base.split('.')[1]:
                raise ValueError('Topic/payload symbol mismatch')
            payload_keys.update(d)
            a = stocks[d['s']]
            p, q, v = (Decimal(d[k]) for k in ('p', 'q', 'v'))
            if not all(x.is_finite() for x in (p, q, v)) or p <= 0 or v < 0:
                raise ValueError('Invalid trade price/volume')
            delta = v - a['last_v']  # Zero baseline also checks missing opening volume.
            a['count'] += 1
            a['sum_q'] += q
            a['nonpositive_q'] += int(q <= 0)
            a['source_date_mismatches'] += int(d['t'].replace('/', '-')[:10] != day)
            if delta != q:
                a['volume_discontinuities'] += 1
                if len(a['examples']) < 10:
                    a['examples'].append({'raw_id': e['raw_id'], 't': d['t'],
                                          'previous_v': a['last_v'], 'v': v, 'q': q, 'delta': delta})
            a['first'] = a['first'] or d
            a['last'] = d
            a['last_v'] = v
            a['observed_high'] = p if a['observed_high'] is None else max(p, a['observed_high'])
            a['observed_low'] = p if a['observed_low'] is None else min(p, a['observed_low'])
            minute = datetime.fromisoformat(d['t'].replace('/', '-')).strftime('%Y-%m-%d %H:%M')
            candle = a['minutes'].setdefault(minute, {'open': p, 'high': p, 'low': p, 'close': p, 'volume': Decimal(0)})
            candle.update(high=max(candle['high'], p), low=min(candle['low'], p), close=p,
                          volume=candle['volume'] + q)
    for a in stocks.values():
        a['volume_continuity_pass'] = bool(a['count'] and not a['volume_discontinuities']
                                          and not a['nonpositive_q'] and not a['source_date_mismatches']
                                          and a['sum_q'] == a['last_v'])
    return {'raw_sha256': digest.hexdigest(), 'journal_records': records,
            'received_topic_counts': dict(topics), 'frame_keys': sorted(frame_keys),
            'trade_payload_keys': sorted(payload_keys), 'max_server_receive_gap_seconds': max_gap,
            'stocks': stocks}


def fetch_candles(day, directory):
    from src.ssi_api import SSIClient
    client = SSIClient()
    # Restrict credential use to the existing production SSI host.
    from src.ssi_api import BASE_URL
    if BASE_URL != 'https://api.ssi.com.vn':
        raise ValueError('Only production SSI API is allowed for this audit')
    text_day = day.replace('-', '/')
    for symbol in SYMBOLS:
        rows = []
        for page in range(1, 11):
            params = {'symbol': symbol, 'from': text_day + ' 00:00:00',
                      'to': text_day + ' 23:59:59', 'timeFrame': '1m',
                      'pageIndex': page, 'pageSize': 1000}
            result = client.get('/api/v3/data/ohlc', params)
            if not isinstance(result, dict) or str(result.get('code', 200)) not in ('0', '200'):
                raise ValueError('SSI returned an unsuccessful data response')
            batch = result.get('data')
            if not isinstance(batch, list):
                raise ValueError('SSI returned invalid candle data')
            write_json(directory / f'{symbol}_1m_page{page}.json', {
                'fetched_at_utc': datetime.now(timezone.utc).isoformat(),
                'endpoint': '/api/v3/data/ohlc', 'params': params, 'response': result})
            rows.extend(batch)
            pages = result.get('pagesCount', result.get('pageCount'))
            if (pages is not None and page >= int(pages)) or (pages is None and len(batch) < 1000):
                break
            if not batch:
                raise ValueError('Empty page before pagination finished')
        else:
            raise ValueError('Pagination limit reached')
        write_json(directory / f'{symbol}_1m_complete.json', {'session_date': day, 'symbol': symbol, 'data': rows})
        print(f'{symbol}: saved {len(rows)} candles', flush=True)


def compare_candles(audit, day, directory):
    for symbol, a in audit['stocks'].items():
        path = directory / f'{symbol}_1m_complete.json'
        if not path.exists():
            a['rest_comparison'] = {'status': 'NOT_FETCHED'}
            continue
        snapshot = json.loads(path.read_text(encoding='utf-8'))
        if snapshot['session_date'] != day or snapshot['symbol'] != symbol:
            raise ValueError('REST snapshot identity mismatch')
        rows = snapshot['data']
        if any(r['symbol'] != symbol or str(r['tradingDate']).replace('/', '-')[:10] != day for r in rows):
            raise ValueError('REST candle outside requested symbol/date')
        timestamps = [r['tradingDate'] for r in rows]
        if len(set(timestamps)) != len(timestamps):
            raise ValueError('Duplicate REST candle timestamps')
        traded = sorted((r for r in rows if Decimal(r['volume']) > 0), key=lambda r: r['tradingDate'])
        if not traded or not a['count']:
            a['rest_comparison'] = {'status': 'NO_TRADED_DATA', 'candle_count': len(rows)}
            continue
        observed = {'open': Decimal(a['first']['p']), 'high': a['observed_high'],
                    'low': a['observed_low'], 'close': Decimal(a['last']['p']), 'volume': a['sum_q']}
        historical = {'open': Decimal(traded[0]['open']), 'high': max(Decimal(r['high']) for r in traded),
                      'low': min(Decimal(r['low']) for r in traded), 'close': Decimal(traded[-1]['close']),
                      'volume': sum((Decimal(r['volume']) for r in rows), Decimal(0))}
        matches = {k: observed[k] == historical[k] for k in observed}
        historical_minutes = {datetime.fromisoformat(r['tradingDate'].replace('/', '-')).strftime('%Y-%m-%d %H:%M'):
                              {k: Decimal(r[k]) for k in observed} for r in traded}
        minute_differences = []
        minute_field_mismatches = {k: 0 for k in observed}
        for minute in sorted(a['minutes'].keys() | historical_minutes.keys()):
            ws, rest = a['minutes'].get(minute), historical_minutes.get(minute)
            if ws != rest:
                minute_differences.append({'minute': minute, 'websocket': ws, 'rest_1m': rest})
            for field in observed:
                minute_field_mismatches[field] += int(ws is None or rest is None or ws[field] != rest[field])
        a['rest_comparison'] = {'status': 'AGGREGATES_MATCH' if all(matches.values()) else 'AGGREGATE_MISMATCH',
                                'candle_count': len(rows), 'traded_candle_count': len(traded),
                                'first_traded_candle': traded[0]['tradingDate'],
                                'last_traded_candle': traded[-1]['tradingDate'],
                                'websocket': observed, 'rest_1m': historical, 'matches': matches,
                                'websocket_traded_minutes': len(a['minutes']),
                                'minute_comparison_status': 'MATCH' if not minute_differences else 'MISMATCH',
                                'minute_field_mismatches': minute_field_mismatches,
                                'minute_differences': minute_differences}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, type=date.fromisoformat)
    parser.add_argument('--fetch', action='store_true', help='Read SSI historical candles; save separate audit snapshots')
    args = parser.parse_args()
    day = args.date.isoformat()
    session = ROOT / 'data/intraday/stock_pilot' / day
    out = ROOT / 'data/intraday/stock_pilot/audits' / day
    report = audit_trades(session / 'websocket_raw.jsonl', day)
    report.update(session_date=day, audited_at_utc=datetime.now(timezone.utc).isoformat(), sources=SOURCES,
                  method='For each symbol in receive order: v[i] - v[i-1] == q[i], initial v = 0; compare daily and each traded minute OHLCV against REST 1m candles without scaling. Minute buckets use source time.',
                  completeness_status='NOT_PROVEN_PER_MESSAGE',
                  limitations=['No documented source sequence/event identity or DATA replay contract found in reviewed SSI pages.',
                               'Trade volume continuity assumes the documented q/v semantics; corrections or scope differences need review.',
                               'OHLCV is aggregate evidence, not an independent event-by-event feed.',
                               'Quote completeness and missing market topic messages cannot be proved by trade volume checks.'])
    if args.fetch:
        fetch_candles(day, out / 'rest')
    compare_candles(report, day, out / 'rest')
    report['collector_report'] = json.loads((session / 'report.json').read_text(encoding='utf-8'))
    write_json(out / 'audit.json', report)
    print(str(out / 'audit.json'))
    for s, a in report['stocks'].items():
        comparison = a['rest_comparison']
        print(f"{s}: trades={a['count']}, discontinuities={a['volume_discontinuities']}, "
              f"REST daily={comparison['status']}, minutes={comparison.get('minute_comparison_status', 'NOT_COMPARED')}")


if __name__ == '__main__':
    main()
