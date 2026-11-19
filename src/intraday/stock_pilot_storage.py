"""Independent stock-pilot journal and replayable evidence, not a breadth engine."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import re
from uuid import uuid4

from .protocol import event_timestamp, now_vn
from .storage import atomic_json, DurabilityError
from .operations import merge_seconds

SYMBOLS = ('FPT', 'HPG', 'SSI', 'TCB', 'VNM')
TOPICS = tuple(f'{kind}.{s}' + ('@tick' if kind != 'market' else '') for kind in ('trade', 'market', 'quote') for s in SYMBOLS)


def positive(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number > 0 else None
    except (ValueError, TypeError, InvalidOperation):
        return None


def sanitize(value, secrets=()):
    if isinstance(value, dict):
        sensitive = {'authorization', 'apikey', 'apisecret', 'accesstoken', 'refreshtoken', 'token', 'accountno', 'accountnumber', 'trading'}
        return {k: '[REDACTED]' if str(k).lower().replace('_', '') in sensitive else sanitize(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, '[REDACTED]')
        if value.lstrip().startswith(('{', '[')):
            try:
                return json.dumps(sanitize(json.loads(value), secrets), ensure_ascii=False)
            except ValueError:
                pass
        return re.sub(r'Bearer\s+\S+', 'Bearer [REDACTED]', value, flags=re.I)
    if isinstance(value, float) and not math.isfinite(value):
        return '[NON_FINITE_SOURCE_VALUE]'
    return value


def recover_lines(path):
    """Preserve torn tail before truncating it. Interior corruption fails closed."""
    if not path.exists():
        path.touch()
        return
    row_count, good_end, newline = 0, 0, True
    with path.open('rb') as handle:
        while line := handle.readline():
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError('journal record is not an object')
            except (ValueError, UnicodeDecodeError):
                tail = line + handle.read()
                if b'\n' in tail.rstrip(b'\r\n'):
                    raise DurabilityError('Interior stock journal corruption')
                backup = path.with_name(path.name + '.partial-' + uuid4().hex)
                backup.write_bytes(tail)
                with path.open('r+b') as repaired:
                    repaired.truncate(good_end)
                    repaired.flush(); os.fsync(repaired.fileno())
                break
            row_count += 1
            good_end = handle.tell()
            newline = line.endswith(b'\n')
            yield row
    if row_count and not newline:
        with path.open('ab') as handle:
            handle.write(b'\n'); handle.flush(); os.fsync(handle.fileno())


class StockPilotStore:
    def __init__(self, directory, session_date, secrets=(), symbols=SYMBOLS):
        self.directory = Path(directory)
        self.symbols = tuple(symbols)
        self.topics = tuple(f'{kind}.{s}' + ('@tick' if kind != 'market' else '') for kind in ('trade', 'market', 'quote') for s in self.symbols)
        self.day = str(date.fromisoformat(str(session_date)))
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / 'runs').mkdir(exist_ok=True)
        self.secrets = list(secrets)
        self.counts, self.schemas, self.latest = Counter(), {}, {}
        self.invalid_messages = 0
        self.source_date_mismatch = 0
        self.last_price_received_at = None
        self.raw_path = self.directory / 'websocket_raw.jsonl'
        self.events_path = self.directory / 'connection_events.jsonl'
        for row in recover_lines(self.raw_path):
            self.observe(row)
        for _ in recover_lines(self.events_path):
            pass
        self.raw = self.raw_path.open('a', encoding='utf-8', newline='')
        self.events = self.events_path.open('a', encoding='utf-8', newline='')
        self.references = self.read('references.json', {'session_date': self.day, 'source': 'SSI_REST_MASTERDATA', 'status': 'NOT_FETCHED', 'data': {}})
        # A directory/cache name alone does not prove the reference belongs to this session.
        refs = self.references.get('data', {})
        self.references['data'] = {symbol: row for symbol, row in refs.items() if symbol in self.symbols
            and (row.get('board') or row.get('exchange')) == 'HOSE'
            and str(row.get('tradingDate', '')).replace('/', '-')[:10] == self.day
            and positive(row.get('refPrice')) is not None}
        self.universe = self.read('universe.json', {'session_date': self.day, 'symbols': list(self.symbols), 'board': 'HOSE', 'status': 'TARGETS_NOT_YET_VERIFIED'})
        if self.universe.get('session_date') != self.day:
            self.universe = {'session_date': self.day, 'symbols': list(self.symbols), 'board': 'HOSE', 'status': 'TARGETS_NOT_YET_VERIFIED'}

    def read(self, name, default):
        path = self.directory / name
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

    def save(self, name, value):
        try:
            atomic_json(self.directory / name, sanitize(value, self.secrets))
        except OSError as exc:
            raise DurabilityError('Stock pilot checkpoint failed') from exc

    def append(self, handle, value):
        try:
            handle.write(json.dumps(sanitize(value, self.secrets), ensure_ascii=False, allow_nan=False) + '\n')
            handle.flush(); os.fsync(handle.fileno())
        except OSError as exc:
            raise DurabilityError('Stock pilot journal write failed') from exc

    def event(self, name, run_id, at, **values):
        self.append(self.events, {'at': at, 'run_id': run_id, 'event': name, **values})

    def record(self, direction, frame, at, run_id, connection_id):
        envelope = {'received_at': at, 'direction': direction, 'frame': sanitize(frame, self.secrets),
            'run_id': run_id, 'connection_id': connection_id, 'raw_id': uuid4().hex}
        self.append(self.raw, envelope)
        self.observe(envelope)

    def observe(self, envelope):
        if envelope.get('direction') != 'RECEIVED':
            return
        message = envelope.get('frame')
        if not isinstance(message, dict):
            self.invalid_messages += 1
            return
        if message.get('invalid_json'):
            self.invalid_messages += 1
            return
        topic = message.get('topic', '')
        if not isinstance(topic, str):
            self.invalid_messages += 1
            return
        base, _, interval = topic.partition('@')
        if base not in {t.split('@')[0] for t in self.topics} or interval not in ('', 'tick'):
            return
        kind, symbol = base.split('.', 1)
        payload = message.get('data')
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                payload = None
        if not isinstance(payload, dict) or payload.get('s') != symbol:
            self.invalid_messages += 1
            return
        self.counts[kind] += 1
        self.schemas.setdefault(kind, set()).update(payload)
        source_date = str(payload.get('t') or '').replace('/', '-')[:10]
        if source_date != self.day:
            self.source_date_mismatch += 1
        record = {'kind': kind, 'symbol': symbol, 'data': payload, 'received_at': envelope['received_at'],
                  'raw_id': envelope['raw_id'], 'source_date_matches_session': source_date == self.day}
        self.latest[(kind, symbol)] = record
        if kind == 'trade' and source_date == self.day and positive(payload.get('p')) is not None:
            try:
                stamp = event_timestamp(payload.get('t'))
            except ValueError:
                stamp = None
            if stamp:
                self.last_price_received_at = envelope['received_at']

    def audit_prices(self):
        output = {}
        for symbol in self.symbols:
            trade = self.latest.get(('trade', symbol), {})
            market = self.latest.get(('market', symbol), {})
            rest = self.references.get('data', {}).get(symbol, {})
            price = positive(trade.get('data', {}).get('p')) if trade.get('source_date_matches_session') else None
            try:
                stamp = event_timestamp(trade.get('data', {}).get('t')) if price else None
            except ValueError:
                stamp = None
            reference = positive(rest.get('refPrice'))
            floor, ceiling = positive(rest.get('floor')), positive(rest.get('ceiling'))
            market_ref = positive(market.get('data', {}).get('ref')) if market.get('source_date_matches_session') else None
            output[symbol] = {'positive_current_day_trade_observed': bool(price and stamp),
                'raw_trade_price': str(price) if price else None, 'raw_market_reference': str(market_ref) if market_ref else None,
                'rest_reference': str(reference) if reference else None,
                'raw_market_ref_equals_rest': market_ref == reference if market_ref and reference else None,
                'raw_trade_within_rest_limits': floor <= price <= ceiling if price and floor and ceiling else None,
                'source_timestamp': stamp, 'unit_status': 'PENDING_MANUAL_REAL_DATA_REVIEW', 'price_state': 'UNKNOWN'}
        return output

    def checkpoint(self, run=None):
        if run:
            self.save('runs/' + run['run_id'] + '.json', run)
        runs = [json.loads(p.read_text(encoding='utf-8')) for p in (self.directory / 'runs').glob('*.json')]
        intervals = []
        for row in runs:
            checkpoint = datetime.fromisoformat(row['checkpoint_at'])
            for interval in row.get('connections', []):
                start = datetime.fromisoformat(interval['start'])
                end = datetime.fromisoformat(interval['end']) if interval.get('end') else checkpoint
                intervals.append((start, end))
        current = run or (max(runs, key=lambda r: r['started_at']) if runs else {})
        price_audit = self.audit_prices()
        price_count = sum(row['positive_current_day_trade_observed'] for row in price_audit.values())
        reference_count = sum(positive(row.get('refPrice')) is not None for row in self.references.get('data', {}).values())
        confirmed_current = current.get('confirmed_topics', []) if current.get('state') == 'SUBSCRIBED' else []
        max_confirmed = max((len(topics) for row in runs for topics in row.get('subscription_confirmations', [])), default=0)
        report = {'session_date': self.day, 'generated_at': now_vn().isoformat(), 'mode': current.get('mode', 'PREPARED'),
            'state': current.get('state', 'PREPARED_NOT_STARTED'), 'data_status': 'CLOSED' if current.get('state') == 'CLOSED' else 'DISCONNECTED' if current.get('state') in ('DISCONNECTED', 'RECONNECTING', 'STOPPED', 'FAILED') else 'INITIALIZING',
            'pilot_symbols': list(self.symbols), 'universe_count': len(self.symbols), 'board': 'HOSE', 'run_count': len(runs),
            'started_at': min((r['started_at'] for r in runs), default=None), 'ended_at': current.get('ended_at'),
            'checkpoint_at': current.get('checkpoint_at'), 'connected_seconds_estimate': merge_seconds(intervals),
            'connection_coverage_note': 'Wall-clock connected intervals only; not complete event coverage. Unclean runs credited only to durable checkpoint.',
            'reconnect_count': sum(r.get('reconnect_count', 0) for r in runs), 'ungraceful_runs': sum(r.get('ended_at') is None for r in runs),
            'requested_topic_count': len(self.topics), 'current_confirmed_topic_count': len(confirmed_current),
            'maximum_observed_confirmed_topic_count': max_confirmed, 'message_counts': {kind: self.counts[kind] for kind in ('trade', 'market', 'quote')},
            'schema_keys': {k: sorted(v) for k, v in self.schemas.items()}, 'positive_current_day_trade_symbols': [s for s, r in price_audit.items() if r['positive_current_day_trade_observed']],
            'price_message_coverage_pct': price_count / len(self.symbols) * 100, 'price_coverage_definition': 'Positive raw trade p with valid same-day source timestamp; not synchronized snapshot or verified price-unit coverage.',
            'rest_reference_count': reference_count, 'rest_reference_coverage_pct': reference_count / len(self.symbols) * 100,
            'last_price_received_at': self.last_price_received_at, 'last_server_at': current.get('last_server_at'),
            'invalid_messages': self.invalid_messages, 'source_date_mismatch_messages': self.source_date_mismatch,
            'raw_trade_duplicates_removed': 0, 'retention_note': 'Retain repeated trade frames: no reliable source event identity verified.',
            'price_audit': price_audit, 'verified_price_unit_count': 0, 'verified_price_state_count': 0, 'unknown_price_state_count': len(self.symbols),
            'net_breadth_count': None, 'breadth_publishable': False, 'errors': [e for r in runs for e in r.get('errors', [])][-100:],
            'acceptance': {'connection': 'PASS' if any(r.get('connections') for r in runs) else 'PENDING',
                'exact_subscriptions': 'PASS' if max_confirmed == len(self.topics) else 'PENDING', 'durable_storage': 'PASS' if runs else 'READY_NOT_STARTED',
                'real_stock_price': 'PARTIAL_PENDING_UNIT_REVIEW' if price_count else 'PENDING',
                'net_breadth': 'NOT_IMPLEMENTED_PILOT_ONLY'}}
        self.save('report.json', report)
        self.save('subscriptions.json', {'session_date': self.day, 'requested_topics': list(self.topics), 'current_connection_id': current.get('connection_id'),
            'current_confirmed_topics': confirmed_current, 'maximum_observed_confirmed_topic_count': max_confirmed,
            'current_connection_state': current.get('state', 'PREPARED_NOT_STARTED'), 'definition': 'Only exact LIST_SUBSCRIPTION topics count; ACK alone does not.'})
        self.save('references.json', self.references)
        self.save('universe.json', self.universe)
        self.save('latest_observed_payloads.json', list(self.latest.values()))
        return report

    def close(self):
        self.raw.close()
        self.events.close()
