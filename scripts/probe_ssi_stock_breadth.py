"""Bounded DATA-only feasibility probe. Does not publish breadth or modify EOD/VNINDEX."""
import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

import requests
import websocket
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.protocol import now_vn
from src.intraday.storage import atomic_json

BOARDS = ('HOSE', 'HNX', 'UPCOM')
SAMPLE = ('FPT', 'HPG', 'SSI', 'TCB', 'VNM')


def positive(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number > 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def safe_frame(value):
    if isinstance(value, dict):
        return {key: '[REDACTED]' if key.lower().replace('_', '') in ('authorization', 'token', 'accesstoken', 'refreshtoken', 'apikey', 'apisecret', 'trading', 'accountno')
                else safe_frame(item) for key, item in value.items()}
    if isinstance(value, list):
        return [safe_frame(item) for item in value]
    return value


def records(response):
    data = response if isinstance(response, list) else response.get('data', [])
    if not isinstance(data, list):
        raise ValueError('REST_DATA_NOT_LIST')
    return data


def subscription_coverage(requested, list_responses):
    """Count only exact topics echoed by the last observed DATA list, never API scopes or an ACK alone."""
    listed = list_responses[-1].get('data', '') if list_responses else ''
    listed = set(listed.split(';')) if isinstance(listed, str) else set()
    confirmed = set(requested) & listed
    by_kind = {}
    for topic in confirmed:
        kind, symbol = topic.split('.', 1)
        by_kind.setdefault(kind, []).append(symbol.split('@')[0])
    return {'requested_topic_count': len(requested), 'confirmed_topic_count': len(confirmed),
        'confirmed_topics': sorted(confirmed), 'unconfirmed_topics': sorted(set(requested) - confirmed),
        'confirmed_symbols_by_kind': {key: sorted(set(value)) for key, value in by_kind.items()},
        'basis': 'Exact topic names in last observed LIST_SUBSCRIPTION response; no wildcard expansion or capacity extrapolation.'}


def finalize_coverage(report):
    report['subscription_coverage'] = subscription_coverage(report['requested_topics'], report['list_responses'])
    symbols = report['requested_symbols']
    valid_refs = sum(positive((report.get('pilot_rest_references', {}).get(symbol) or {}).get('refPrice')) is not None for symbol in symbols)
    observed_prices = report.get('stream_symbols', {}).get('trade', [])
    # A trade update does not by itself prove a complete synchronized stock snapshot.
    report['pilot_coverage'] = {'universe_count': len(symbols), 'same_day_rest_reference_count': valid_refs,
        'observed_trade_symbol_count': len(observed_prices), 'synchronized_snapshot_verified_count': 0,
        'validated_price_status_count': 0, 'unknown_price_status_count': len(symbols),
        'validated_price_coverage_pct': 0.0 if symbols else None, 'net_breadth_count': None,
        'note': 'Audit capture only. Real trade/reference unit mapping and state transitions require review before computing breadth.'}
    report['acceptance'] = {
        'connection': 'PASS' if report['connection_established'] else 'NOT_VERIFIED',
        'pilot_subscriptions': 'PASS' if report['requested_topics'] and report['subscription_coverage']['confirmed_topic_count'] == len(report['requested_topics']) else 'NOT_VERIFIED',
        'pilot_rest_reference': 'PASS' if symbols and valid_refs == len(symbols) else 'NOT_VERIFIED',
        'stock_price_stream': 'CAPTURED_PENDING_SCHEMA_REVIEW' if observed_prices else 'PENDING_NO_STOCK_PRICE_MESSAGE',
        'net_breadth_real_data_validation': 'PENDING', 'full_universe_stream': 'NOT_ATTEMPTED_BEFORE_PILOT_VALIDATION',
        'dashboard_integration': 'NOT_ATTEMPTED_BEFORE_PILOT_VALIDATION'}
    report['documentation_sources'] = [
        'https://developers.ssi.com.vn/en/docs/api-reference/subscribeUnsubscribeMarketData',
        'https://developers.ssi.com.vn/en/docs/api-reference/getHeartbeatStructure',
        'https://developers.ssi.com.vn/en/docs/api-reference/data-masterData']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=45)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 120:
        parser.error('--seconds must be 10..120')
    load_dotenv(ROOT / '.env')
    if not os.getenv('SSI_API_KEY') or not os.getenv('SSI_API_SECRET'):
        parser.error('SSI credentials unavailable (values hidden)')
    observed = now_vn()
    folder = ROOT / 'data/intraday/breadth_probes' / f'{observed:%Y%m%dT%H%M%S}_{uuid4().hex[:8]}'
    folder.mkdir(parents=True)
    report = {'started_at': observed.isoformat(), 'observation_date': str(observed.date()), 'mode': 'FEASIBILITY_PROBE_ONLY',
        'phase': 'INITIALIZING', 'connection_established': False, 'universe': {}, 'rest_reference_coverage': {},
        'requested_symbols': [], 'requested_topics': [], 'subscribe_responses': [], 'list_responses': [],
        'stream_messages': 0, 'stream_symbols': {}, 'schema_keys': {}, 'errors': [],
        'maximum_subscription_capacity': None, 'capacity_note': 'No load test; a successful batch is not a maximum-capacity measurement.',
        'breadth_publishable': False}
    atomic_json(folder / 'report.json', report)
    client = requests.Session()
    ws = None
    def get(endpoint, params, filename):
        result = client.get('https://api.ssi.com.vn/api/v3/data/' + endpoint, params=params, timeout=20)
        report.setdefault('rest_requests', []).append({'endpoint': endpoint, 'params': params, 'http_status': result.status_code,
            'rate_limit': {k: result.headers[k] for k in ('X-RATELIMIT-LIMIT', 'X-RATELIMIT-REMAINING', 'X-RATELIMIT-RESET') if k in result.headers}})
        result.raise_for_status()
        value = result.json()
        atomic_json(folder / filename, {'received_at': now_vn().isoformat(), 'endpoint': endpoint, 'params': params, 'response': value})
        return value
    try:
        auth = client.post('https://api.ssi.com.vn/api/v3/auth/token',
            json={'apiKey': os.environ['SSI_API_KEY'], 'apiSecret': os.environ['SSI_API_SECRET']}, timeout=20)
        auth.raise_for_status()
        token = auth.json().get('accessToken')
        if not isinstance(token, str) or not token:
            raise ValueError('TOKEN_MISSING')
        client.headers.update({'Authorization': 'Bearer ' + token})
        universe = []
        for board in BOARDS:
            rows = records(get('securitiesByBoard', {'board': board}, f'universe_{board}.json'))
            kept = [dict(row, board=board) for row in rows if str(row.get('stockType', '')).strip().lower() == 'stock']
            if len({r['symbol'] for r in kept}) != len(kept):
                raise ValueError('DUPLICATE_UNIVERSE_SYMBOL')
            report['universe'][board] = {'received': len(rows), 'stock_only': len(kept), 'excluded_non_stock': len(rows) - len(kept)}
            universe.extend(kept)
            time.sleep(.4)
        atomic_json(folder / 'universe.json', {'observed_at': now_vn().isoformat(), 'status': 'CURRENT_OBSERVATION_NOT_HISTORICAL_MEMBERSHIP', 'data': universe})
        report['universe_sha256'] = hashlib.sha256((folder / 'universe.json').read_bytes()).hexdigest()
        references = []
        date = observed.strftime('%Y/%m/%d')
        for page in range(1, 11):
            response = get('masterdata', {'from': date, 'to': date, 'pageIndex': page, 'pageSize': 1000}, f'masterdata_{page}.json')
            references.extend(records(response))
            pages = int(response.get('pagesCount', 1)) if isinstance(response, dict) else 1
            if page >= pages:
                break
            time.sleep(.4)
        else:
            raise ValueError('MASTERDATA_PAGE_LIMIT')
        report['masterdata_records'] = len(references)
        ref_map = {(str(r.get('exchange') or r.get('board')), r.get('symbol')): r for r in references
            if str(r.get('tradingDate', '')).replace('/', '-')[:10] == str(observed.date())}
        for board in BOARDS:
            group = [r for r in universe if r['board'] == board]
            good = sum(positive(ref_map.get((board, r['symbol']), {}).get('refPrice')) is not None for r in group)
            report['rest_reference_coverage'][board] = {'valid': good, 'universe_count': len(group), 'coverage_pct': good / len(group) * 100 if group else 0}
        hose = {r['symbol'] for r in universe if r['board'] == 'HOSE'}
        symbols = [s for s in SAMPLE if s in hose]
        if len(symbols) != len(SAMPLE):
            raise ValueError('PILOT_SYMBOL_MISSING_FROM_CURRENT_UNIVERSE')
        report['requested_symbols'] = symbols
        report['pilot_rest_references'] = {s: ref_map.get(('HOSE', s)) for s in symbols}
        topics = [f'{kind}.{symbol}' + ('@tick' if kind != 'market' else '') for kind in ('trade', 'market', 'quote') for symbol in symbols]
        report['requested_topics'] = topics
        report['phase'] = 'CONNECTING'
        atomic_json(folder / 'report.json', report)
        ws = websocket.create_connection('wss://stream.ssi.com.vn/ws/v3', header=['Authorization: Bearer ' + token], timeout=10)
        ws.settimeout(1)
        report['connection_established'] = True
        report['phase'] = 'OBSERVING'
        counts, keys, latest = Counter(), {}, {}
        started = time.monotonic()
        last_ping = started
        listed = False
        with (folder / 'websocket.jsonl').open('x', encoding='utf-8') as raw:
            def write(direction, frame):
                raw.write(json.dumps({'received_at': now_vn().isoformat(), 'direction': direction, 'frame': safe_frame(frame)}, ensure_ascii=False) + '\n')
                raw.flush()
                os.fsync(raw.fileno())
            def send(frame):
                ws.send(json.dumps(frame))
                write('SENT', frame)
            send({'method': 'SUBSCRIBE', 'channel': 'DATA', 'topics': topics})
            while time.monotonic() - started < args.seconds:
                if time.monotonic() - last_ping > 15:
                    send({'method': 'PING_PONG', 'channel': 'HEARTBEAT'})
                    last_ping = time.monotonic()
                try:
                    frame = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not frame:
                    report['errors'].append('SOCKET_CLOSED_BY_SERVER')
                    break
                try:
                    message = json.loads(frame)
                except (TypeError, ValueError):
                    report['errors'].append('NON_JSON_FRAME')
                    continue
                write('RECEIVED', message)
                if not isinstance(message, dict):
                    continue
                method = str(message.get('method', '')).upper()
                if method == 'SUBSCRIBE':
                    report['subscribe_responses'].append(safe_frame(message))
                    if not listed:
                        send({'method': 'LIST_SUBSCRIPTION'})
                        listed = True
                if method == 'LIST_SUBSCRIPTION' or ('data' in message and 'trading' in message):
                    report['list_responses'].append(safe_frame(message))
                if method == 'PING':
                    send({'method': 'PONG', 'channel': 'HEARTBEAT', 'time': message.get('time')})
                if message.get('code') in (401, 403, 429, '401', '403', '429'):
                    report['errors'].append('SERVER_REJECTION_' + str(message['code']))
                    break
                topic = message.get('topic', '')
                payload = message.get('data')
                if isinstance(payload, str):
                    try:
                        payload = json.loads(payload)
                    except ValueError:
                        payload = None
                if topic and isinstance(payload, dict):
                    kind = topic.split('.')[0]
                    symbol = payload.get('s')
                    counts[kind] += 1
                    keys.setdefault(kind, set()).update(payload)
                    if symbol in symbols:
                        latest[(kind, symbol)] = payload
            report['stream_messages'] = sum(counts.values())
            report['message_counts'] = dict(counts)
            report['schema_keys'] = {k: sorted(v) for k, v in keys.items()}
            report['stream_symbols'] = {kind: sorted({s for k, s in latest if k == kind}) for kind in counts}
            atomic_json(folder / 'latest_observed_payloads.json', [{'kind': k, 'symbol': s, 'data': v} for (k, s), v in latest.items()])
        report['phase'] = 'PROBE_ENDED'
    except Exception as exc:
        # Do not serialize auth headers, token responses or websocket handshake exceptions.
        report['phase'] = 'PROBE_FAILED'
        report['errors'].append(type(exc).__name__)
    finally:
        if ws is not None:
            ws.close()
        client.close()
        report['ended_at'] = now_vn().isoformat()
        report['socket_closed'] = True
        finalize_coverage(report)
        atomic_json(folder / 'report.json', report)
    print(json.dumps({'report': str(folder / 'report.json'), **report}, ensure_ascii=False))
    return 1 if report['phase'] == 'PROBE_FAILED' else 0


if __name__ == '__main__':
    raise SystemExit(main())
