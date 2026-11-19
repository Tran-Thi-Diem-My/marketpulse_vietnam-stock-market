"""Causal receive-time replay and restartable acceptance evidence for five SSI stocks."""
from collections import Counter
from datetime import timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from .stock_breadth_protocol import SYMBOLS, VERSION, InvalidTrade, Trade, parse_trade, timestamp, validate_symbols
from .stock_breadth_engine import StockBreadthEngine
from .storage import atomic_json

INPUTS = ('websocket_raw.jsonl', 'references.json', 'report.json', 'subscriptions.json')


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


class Replay:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.inputs = {name: sha256(self.directory / name) for name in INPUTS}
        self.collector_report = read_json(self.directory / 'report.json')
        if self.collector_report.get('dynamic_subscription_enabled'):
            raise ValueError('Dynamic sessions require membership-aware StockTrialStore recovery, not fixed-universe Replay')
        self.subscriptions = read_json(self.directory / 'subscriptions.json')
        self.day = self.collector_report['session_date']
        self.symbols = validate_symbols(self.collector_report['pilot_symbols'])
        if self.subscriptions.get('session_date') != self.day:
            raise ValueError('pilot_input_identity_mismatch')
        self.engine = StockBreadthEngine(self.day, read_json(self.directory / 'references.json'), self.symbols)
        self.start = timestamp(self.collector_report['started_at'])
        self.end = timestamp(self.collector_report['ended_at'])
        if self.start >= self.end or self.start.date().isoformat() != self.day or self.end.date().isoformat() != self.day:
            raise ValueError('invalid_replay_window')
        self.next_minute = self.start.replace(second=0, microsecond=0) + timedelta(minutes=1)
        self.line = self.offset = 0
        self.previous_receive = None
        self.snapshots, self.anomalies = [], []
        self.stats = Counter()
        self.schemas = set()
        self.samples = {}
        # Independent prefix oracle: best raw trade by source time/volume, separate from engine counters.
        self.oracle = {s: None for s in self.symbols}
        self.completed = False
        self.final = None

    def _anomaly(self, reason, line, raw_id=None):
        self.stats['anomaly:' + reason] += 1
        if len(self.anomalies) < 1000:
            self.anomalies.append({'reason': reason, 'raw_line': line, 'raw_id': raw_id})

    def _oracle_counts(self, at):
        counts = {'A': 0, 'D': 0, 'U': 0, 'UNKNOWN': 0}
        for s in self.symbols:
            event = self.oracle[s]
            ref = self.engine.reference_book.get(s) if at >= self.engine.reference_at else None
            if event is None or ref is None:
                counts['UNKNOWN'] += 1
            else:
                price, reference = event.price, Decimal(ref['refPrice'])
                key = 'A' if price > reference else 'D' if price < reference else 'U'
                counts[key] += 1
        return counts

    def _check(self, at):
        self.engine.verify()
        expected = self._oracle_counts(at)
        actual = {'A': self.engine.counts['ADVANCING'], 'D': self.engine.counts['DECLINING'],
                  'U': self.engine.counts['UNCHANGED'], 'UNKNOWN': self.engine.counts['UNKNOWN']}
        self.stats['prefix_recompute_checks'] += 1
        if expected != actual:
            self.stats['prefix_recompute_mismatches'] += 1
            self._anomaly('ORACLE_MISMATCH', self.line)

    def _snapshot(self, at):
        snapshot = self.engine.snapshot(at)
        snapshot['processed_raw_line'] = self.line
        snapshot['reference_available_at'] = self.engine.reference_at.isoformat()
        self._check(at)
        for s, row in snapshot['stocks'].items():
            if row['received_at'] and timestamp(row['received_at']) > at:
                raise AssertionError('snapshot_looks_ahead_at_price')
            if row['ref_price_vnd'] and self.engine.reference_at > at:
                raise AssertionError('snapshot_looks_ahead_at_reference')
            if row['raw_line'] and row['raw_line'] > self.line:
                raise AssertionError('snapshot_looks_ahead_at_raw_line')
        self.stats['causal_snapshot_checks'] += 1
        return snapshot

    def run(self, stop_after=None):
        if self.completed:
            return self
        with (self.directory / 'websocket_raw.jsonl').open('rb') as handle:
            handle.seek(self.offset)
            while raw := handle.readline():
                line = self.line + 1
                try:
                    envelope = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    raise ValueError(f'corrupt_raw_journal_line:{line}') from None
                if not isinstance(envelope, dict):
                    raise ValueError(f'invalid_raw_envelope_line:{line}')
                try:
                    received = timestamp(envelope.get('received_at'))
                except InvalidTrade as exc:
                    self._anomaly(str(exc), line, envelope.get('raw_id'))
                    self.line, self.offset = line, handle.tell()
                    if stop_after is not None and self.line >= stop_after:
                        return self
                    continue
                if (self.previous_receive and received < self.previous_receive) or not self.start <= received <= self.end:
                    raise ValueError(f'journal_receive_order_or_window_error:{line}')
                # Emit strictly before the unseen row; events exactly at a boundary are included at that boundary.
                while self.next_minute < received and self.next_minute <= self.end:
                    self.snapshots.append(self._snapshot(self.next_minute))
                    self.next_minute += timedelta(minutes=1)
                self.engine.advance(received)
                try:
                    event = parse_trade(envelope, self.day, line, self.symbols)
                except InvalidTrade as exc:
                    self.stats['invalid_trade_or_frame'] += 1
                    self._anomaly(str(exc), line, envelope.get('raw_id'))
                    event = None
                if event:
                    self.stats['parsed_trades'] += 1
                    self.stats['trades:' + event.symbol] += 1
                    payload = envelope['frame']['data']
                    payload = json.loads(payload) if isinstance(payload, str) else payload
                    self.schemas.update(payload)
                    self.samples.setdefault(event.symbol, {'first': event.dump()})['last'] = event.dump()
                    ref = self.engine.reference_book.get(event.symbol)
                    in_limits = bool(ref and Decimal(ref['floor']) <= event.price <= Decimal(ref['ceiling']))
                    self.stats['prices_in_reference_limits'] += int(in_limits)
                    previous = self.oracle[event.symbol]
                    if previous and event.source_at == previous.source_at:
                        self.stats['equal_source_timestamp_updates'] += 1
                    if in_limits and (previous is None or (event.source_at, event.volume) > (previous.source_at, previous.volume)):
                        self.oracle[event.symbol] = event
                    outcome = self.engine.apply(event)
                    if outcome not in ('APPLIED', 'DUPLICATE_LOCAL', 'REDUNDANT_SOURCE_UPDATE'):
                        self._anomaly(outcome, line, event.raw_id)
                    self._check(received)
                else:
                    self.stats['non_trade_or_rejected_records'] += 1
                self.line, self.offset = line, handle.tell()
                self.previous_receive = received
                if stop_after is not None and self.line >= stop_after:
                    return self
        while self.next_minute <= self.end:
            self.snapshots.append(self._snapshot(self.next_minute))
            self.next_minute += timedelta(minutes=1)
        self.final = self._snapshot(self.end)
        self.completed = True
        return self

    def checkpoint(self, path):
        atomic_json(path, {'version': VERSION, 'input_directory': str(self.directory), 'inputs': self.inputs,
                           'line': self.line, 'offset': self.offset, 'next_minute': self.next_minute.isoformat(),
                           'previous_receive': self.previous_receive.isoformat() if self.previous_receive else None,
                           'engine': self.engine.dump(), 'oracle': {s: e.dump() if e else None for s, e in self.oracle.items()},
                           'snapshots': self.snapshots, 'anomalies': self.anomalies, 'stats': dict(self.stats),
                           'schemas': sorted(self.schemas), 'samples': self.samples,
                           'completed': self.completed, 'final': self.final})

    @classmethod
    def resume(cls, directory, checkpoint):
        data = read_json(checkpoint)
        replay = cls(directory)
        if data['version'] != VERSION or data['inputs'] != replay.inputs:
            raise ValueError('checkpoint_input_hash_or_version_mismatch')
        replay.engine = StockBreadthEngine.restore(data['engine'])
        if replay.engine.reference_document != read_json(replay.directory / 'references.json'):
            raise ValueError('checkpoint_reference_document_mismatch')
        # Bind the cursor to a real line boundary; source prefix is protected by the full input digest.
        with (replay.directory / 'websocket_raw.jsonl').open('rb') as handle:
            for _ in range(data['line']):
                if not handle.readline():
                    raise ValueError('checkpoint_cursor_beyond_eof')
            if handle.tell() != data['offset']:
                raise ValueError('checkpoint_cursor_mismatch')
        replay.line, replay.offset = data['line'], data['offset']
        replay.next_minute = timestamp(data['next_minute'])
        replay.previous_receive = timestamp(data['previous_receive']) if data['previous_receive'] else None
        replay.oracle = {s: Trade.load(e) if e else None for s, e in data['oracle'].items()}
        replay.snapshots, replay.anomalies = data['snapshots'], data['anomalies']
        replay.stats, replay.schemas = Counter(data['stats']), set(data['schemas'])
        replay.samples, replay.completed, replay.final = data['samples'], data['completed'], data['final']
        return replay


def final_price_comparison(replay, historical_directory):
    output = {}
    for s in replay.symbols:
        path = Path(historical_directory) / f'{s}_1m_complete.json'
        if not path.exists():
            output[s] = {'status': 'PARTIAL', 'reason': 'MISSING_HISTORICAL_SNAPSHOT'}
            continue
        doc = read_json(path)
        rows = doc.get('data', [])
        if (doc.get('session_date') != replay.day or doc.get('symbol') != s or
                any(r.get('symbol') != s or str(r.get('tradingDate')).replace('/', '-')[:10] != replay.day for r in rows)):
            output[s] = {'status': 'FAIL', 'reason': 'HISTORICAL_IDENTITY_MISMATCH'}
            continue
        rows = [r for r in rows if Decimal(r['volume']) > 0]
        if not rows or replay.engine.latest[s] is None or s not in replay.engine.reference_book:
            output[s] = {'status': 'PARTIAL', 'reason': 'MISSING_FINAL_PRICE_OR_REFERENCE'}
            continue
        last = max(rows, key=lambda r: timestamp(r['tradingDate'], source=True))
        close, ref = Decimal(last['close']), Decimal(replay.engine.reference_book[s]['refPrice'])
        state = 'ADVANCING' if close > ref else 'DECLINING' if close < ref else 'UNCHANGED'
        event = replay.engine.latest[s]
        volume = sum((Decimal(r['volume']) for r in rows), Decimal(0))
        ok = close == event.price and state == replay.engine.states[s] and volume == event.volume
        output[s] = {'status': 'PASS' if ok else 'FAIL', 'historical_file': str(path),
                     'historical_sha256': sha256(path), 'last_candle': last, 'ref_price_vnd': str(ref),
                     'expected_state': state, 'actual_state': replay.engine.states[s],
                     'raw_trade': event.dump(), 'rest_total_volume': str(volume)}
    return output
