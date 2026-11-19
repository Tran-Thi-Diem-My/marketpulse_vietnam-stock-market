"""Explicit 20-stock SSI trial, separate files/task and live as-observed breadth."""
from collections import Counter
from datetime import timedelta
import json
from pathlib import Path

from .stock_breadth_engine import StockBreadthEngine
from .stock_breadth_protocol import (SYMBOLS, InvalidTrade, parse_trade, scope_label,
                                     timestamp, validate_symbols, validate_dynamic_symbols, stock_topics)
from .stock_breadth_replay import read_json, sha256
from .stock_pilot_collector import StockPilotCollector
from .stock_pilot_storage import StockPilotStore
from .protocol import now_vn


def load_trial_config(root, path=None):
    root = Path(root).resolve()
    config = read_json(path or root / 'configs/stock_breadth_trial.json')
    symbols = validate_symbols(config['symbols'])
    if len(symbols) != 20 or not set(SYMBOLS).issubset(symbols):
        raise ValueError('This deployment is exactly 20 stocks including the original five')
    if (config['websocket_url'] != 'wss://stream.ssi.com.vn/ws/v3' or config['board'] != 'HOSE'
            or config['timezone'] != 'Asia/Ho_Chi_Minh' or config['start_time'] != '08:55'
            or config['stop_time'] != '15:05'):
        raise ValueError('Unexpected trial endpoint/board/timezone/session')
    if (root / config['data_dir']).resolve() != root / 'data/intraday/stock_trial_20':
        raise ValueError('Trial data must stay isolated from pilot and VNINDEX')
    for key in ('universe_file', 'calendar_file', 'acceptance_gate'):
        candidate = (root / config[key]).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError('Trial evidence/configuration must be within the repository')
        config[key] = str(candidate)
    universe = read_json(config['universe_file'])
    rows = universe.get('data', [])
    if (universe.get('status') != 'VERIFIED_CURRENT_SSI_STOCK_LIST' or universe.get('symbols') != list(symbols)
            or len(rows) != len(symbols) or {r['symbol'] for r in rows} != set(symbols)
            or any((r.get('board') or r.get('exchange')) != 'HOSE'
                   or str(r.get('stockType', '')).lower() != 'stock' for r in rows)):
        raise ValueError('Twenty-stock universe does not match verified SSI evidence')
    gate = read_json(config['acceptance_gate'])
    criteria = gate.get('criteria', [])
    if (gate.get('overall') != 'PASS' or gate.get('symbols') != list(SYMBOLS)
            or {c['id'] for c in criteria} != {f'AC-{i:02d}' for i in range(1, 9)}
            or len(criteria) != 8 or any(c['status'] != 'PASS' for c in criteria)):
        raise ValueError('Five-stock acceptance must PASS all eight criteria before expansion')
    manifest = read_json(Path(config['acceptance_gate']).with_name('manifest.json'))
    for name, digest in manifest['inputs_before'].items():
        if sha256(Path(manifest['input_directory']) / name) != digest:
            raise ValueError('Five-stock accepted source evidence changed')
    for name in ('minute_snapshots.jsonl', 'final_snapshot.json', 'tests.json', 'restart_evidence.json'):
        if sha256(Path(config['acceptance_gate']).with_name(name)) != manifest['artifacts'][name]:
            raise ValueError('Five-stock acceptance artifact changed')
    if not 0 < config['heartbeat_interval_seconds'] < config['heartbeat_timeout_seconds']:
        raise ValueError('Invalid heartbeat timing')
    for name in ('subscription_timeout_seconds', 'checkpoint_seconds', 'reference_retry_seconds',
                 'rest_timeout_seconds', 'max_reference_pages'):
        if config[name] <= 0:
            raise ValueError('Invalid trial timing/limit')
    if not config['reconnect_delays_seconds'] or any(d <= 0 for d in config['reconnect_delays_seconds']):
        raise ValueError('Invalid reconnect delays')
    config['data_dir'] = str((root / config['data_dir']).resolve())
    return config


class StockTrialStore(StockPilotStore):
    """Recover breadth causally from raw plus timed reference history; raw is authoritative."""
    def __init__(self, directory, session_date, secrets=(), symbols=SYMBOLS, clock=now_vn):
        self.engine = None
        self.membership_reference_signatures = set()
        self.clock = clock
        super().__init__(directory, session_date, secrets, symbols)
        initial_path = self.directory / 'membership_initial.json'
        if initial_path.exists():
            initial = read_json(initial_path)
            if initial['session_date'] != self.day:
                raise ValueError('Wrong membership initial session')
            self.symbols = validate_dynamic_symbols(initial['symbols'])
        else:
            self.save('membership_initial.json', {'session_date': self.day, 'symbols': list(self.symbols)})
        self.topics = stock_topics(self.symbols)
        self.counts, self.schemas, self.latest = Counter(), {}, {}
        self.invalid_messages = self.source_date_mismatch = 0
        self.last_price_received_at = None
        self.membership_commits = []
        self.dynamic_state = {'phase': 'DISCONNECTED', 'subscription_consistent': False}
        if (self.directory / 'references.json').exists():
            original_reference = read_json(self.directory / 'references.json')
            if original_reference.get('session_date') == self.day:
                self.references = original_reference
        empty = {'session_date': self.day, 'source': 'SSI_REST_MASTERDATA',
                 'received_at': self.day + 'T00:00:00+07:00', 'data': {}}
        self.engine = StockBreadthEngine(self.day, empty, self.symbols, allow_dynamic=True)
        self.breadth_stats = Counter()
        self.breadth_anomalies = []
        self.minute_snapshots = []
        self.next_minute = None
        # Preserve idle minutes before the first raw frame (e.g. slow REST/auth) on restart.
        starts = [timestamp(read_json(p)['started_at']) for p in (self.directory / 'runs').glob('*.json')]
        if starts:
            self.next_minute = min(starts).replace(second=0, microsecond=0) + timedelta(minutes=1)
        self.raw_line = 0
        self.pending_references, self.known_reference_documents = [], set()
        for path in sorted((self.directory / 'references_history').glob('*.json')):
            self._queue_reference(read_json(path))
        self._queue_reference(self.references)
        # The base store recovers its own counters first; only replay the derived engine here.
        try:
            with self.raw_path.open(encoding='utf-8') as handle:
                for raw in handle:
                    self.observe(json.loads(raw))
        except Exception:
            self.close()
            raise

    def _queue_reference(self, document):
        if not document.get('received_at') or document.get('session_date') != self.day:
            return
        signature = json.dumps(document, sort_keys=True)
        if signature in self.membership_reference_signatures:
            return  # This reference becomes available atomically with its membership commit marker.
        if signature not in self.known_reference_documents:
            self.known_reference_documents.add(signature)
            self.pending_references.append(document)
            self.pending_references.sort(key=lambda d: timestamp(d['received_at']))

    def _emit_before(self, at):
        if self.next_minute is None:
            self.next_minute = at.replace(second=0, microsecond=0) + timedelta(minutes=1)
        while self.next_minute < at:
            snapshot = self.engine.snapshot(self.next_minute)
            snapshot['processed_raw_line'] = self.raw_line
            snapshot['dynamic_subscription'] = dict(self.dynamic_state)
            self.minute_snapshots.append(snapshot)
            self.next_minute += timedelta(minutes=1)

    def _advance(self, at):
        while self.pending_references and timestamp(self.pending_references[0]['received_at']) <= at:
            doc = self.pending_references.pop(0)
            reference_at = timestamp(doc['received_at'])
            self._emit_before(reference_at)
            self.engine.set_references(doc)
        self._emit_before(at)
        self.engine.advance(at)

    def _observe_engine(self, envelope):
        next_line = self.raw_line + 1
        try:
            at = timestamp(envelope.get('received_at'))
            self._advance(at)
            self.raw_line = next_line
            if envelope.get('direction') == 'INTERNAL':
                frame = envelope['frame']
                if frame.get('event') == 'UNIVERSE_COMMITTED':
                    symbols = validate_dynamic_symbols(frame['symbols'])
                    self.engine.resize(symbols, at, frame['revision'])
                    self.engine.set_references(frame['reference_document'])
                    self.symbols, self.topics = symbols, stock_topics(symbols)
                    self.latest = {key: value for key, value in self.latest.items() if key[1] in symbols}
                    self.references, self.universe = frame['reference_document'], frame['universe']
                    self.membership_commits.append({**frame, 'raw_line': self.raw_line, 'raw_id': envelope['raw_id']})
                    self.dynamic_state = {'phase': 'IDLE', 'subscription_consistent': True,
                                          'request_id': frame['request_id']}
                elif frame.get('event') == 'DYNAMIC_SUBSCRIPTION_STATUS':
                    self.dynamic_state = dict(frame['status'])
                else:
                    raise ValueError('Unknown internal journal event')
                return
            event = parse_trade(envelope, self.day, self.raw_line, self.symbols)
            if event:
                outcome = self.engine.apply(event)
                self.breadth_stats[outcome] += 1
                self.breadth_stats['incremental_recompute_checks'] += 1
                if outcome not in ('APPLIED', 'DUPLICATE_LOCAL', 'REDUNDANT_SOURCE_UPDATE'):
                    self._anomaly(outcome, envelope)
        except (InvalidTrade, ValueError) as exc:
            if envelope.get('direction') == 'INTERNAL':
                raise  # A contradictory durable commit must never be silently quarantined.
            self.raw_line = next_line
            self._anomaly(str(exc), envelope)
        finally:
            self.raw_line = next_line

    def _anomaly(self, reason, envelope):
        self.breadth_stats['invalid_or_anomalous'] += 1
        if len(self.breadth_anomalies) < 100:
            self.breadth_anomalies.append({'reason': reason, 'raw_line': self.raw_line, 'raw_id': envelope.get('raw_id')})

    def observe(self, envelope):
        frame = envelope.get('frame')
        if envelope.get('direction') == 'INTERNAL' and isinstance(frame, dict) and frame.get('event') == 'UNIVERSE_COMMITTED':
            self.membership_reference_signatures.add(json.dumps(frame['reference_document'], sort_keys=True))
        super().observe(envelope)
        if self.engine is not None:
            self._observe_engine(envelope)

    def dynamic_status(self, status, run_id, connection_id):
        self.record('INTERNAL', {'event': 'DYNAMIC_SUBSCRIPTION_STATUS', 'status': status},
                    self.clock().isoformat(), run_id, connection_id)

    def commit_membership(self, symbols, revision, request_id, prepared, run_id, connection_id):
        at = self.clock().isoformat()
        reference = {**prepared['references'], 'received_at': at,
                     'rest_received_at': prepared['references']['received_at']}
        frame = {'event': 'UNIVERSE_COMMITTED', 'session_date': self.day, 'symbols': list(symbols),
                 'revision': revision, 'request_id': request_id, 'reference_document': reference,
                 'universe': prepared['universe'], 'confirmed_at': at}
        self.record('INTERNAL', frame, at, run_id, connection_id)  # fsync before changing engine state.
        self.save(f'membership_history/revision_{revision:04d}.json', self.membership_commits[-1])
        self.save('references.json', self.references)
        self.save('universe.json', self.universe)

    def checkpoint(self, run=None):
        self._queue_reference(self.references)
        now = self.clock()
        if now.date().isoformat() != self.day:
            now = timestamp(self.day + 'T00:00:00+07:00')  # Preparing a future session is not a live observation.
        if self.engine.clock is None or now >= self.engine.clock:
            self._advance(now)
        snapshot = self.engine.snapshot(self.engine.clock)
        snapshot['processed_raw_line'] = self.raw_line
        snapshot['dynamic_subscription'] = dict(self.dynamic_state)
        snapshot['acceptance'] = 'TRIAL_OBSERVATION_NOT_FULL_SESSION_ACCEPTED'
        self.save('breadth_latest.json', snapshot)
        self.save('breadth_minutes.json', {'scope': scope_label(self.symbols), 'clock': 'RECEIVE_TIME', 'snapshots': self.minute_snapshots})
        report = super().checkpoint(run)
        unit_count = 0
        for symbol, audit in report['price_audit'].items():
            latest = self.engine.latest[symbol]
            ref = self.engine.reference_book.get(symbol) if self.engine.references_active else None
            compatible = bool(latest and ref and self.engine.states[symbol] != 'UNKNOWN')
            unit_count += int(compatible)
            audit.update(price_state=self.engine.states[symbol],
                         engine_last_valid_price_vnd=str(latest.price) if latest else None,
                         unit_status='EMPIRICAL_VND_COMPATIBILITY_VERIFIED' if compatible else 'PENDING_VALID_TRADE_AND_REFERENCE')
        report.update(scope=scope_label(self.symbols), net_breadth_count=snapshot['net_breadth'],
                      dynamic_subscription_enabled=True, universe_revision=self.engine.universe_revision,
                      dynamic_subscription=dict(self.dynamic_state), membership_history='membership_history/',
                      breadth_counts={k: snapshot[k] for k in ('N', 'A', 'D', 'U', 'UNKNOWN')},
                      verified_price_state_count=len(self.symbols) - snapshot['UNKNOWN'],
                      verified_price_unit_count=unit_count,
                      unknown_price_state_count=snapshot['UNKNOWN'], breadth_publishable=False,
                      breadth_engine_stats=dict(self.breadth_stats), breadth_engine_anomalies=self.breadth_anomalies,
                      breadth_snapshot='breadth_latest.json', breadth_minutes='breadth_minutes.json',
                      full_session_acceptance='PENDING_REAL_TRIAL_SESSION')
        report['acceptance']['net_breadth'] = 'INCREMENTAL_ENGINE_TRIAL_ONLY'
        if self.membership_commits:
            report['acceptance']['exact_subscriptions'] = 'PASS'
        self.save('report.json', report)
        return report


class StockTrialCollector(StockPilotCollector):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dynamic_manager = None
        self.store_type = lambda *a, **kw: StockTrialStore(*a, **kw, clock=self.clock)

    def on_store_ready(self):
        from .dynamic_subscription import DynamicSubscriptionManager
        self.symbols, self.topics = self.store.symbols, self.store.topics
        self.dynamic_manager = DynamicSubscriptionManager(self, self.store.directory.parent)

    def on_connected(self, token, deadline):
        self.dynamic_manager.bind(token, self.run_state['connection_id'])

    def refresh_safely(self, token):
        if self.ws is not None and self.dynamic_manager:
            self.dynamic_manager.start_reference_refresh()
            self.checkpoint()
        else:
            super().refresh_safely(token)  # Initial REST runs before the socket is opened.

    def poll_controls(self):
        if self.dynamic_manager:
            self.dynamic_manager.poll()

    def handle_control(self, message):
        return self.dynamic_manager.handle(message) if self.dynamic_manager else False

    def end_connection(self):
        if self.dynamic_manager:
            self.dynamic_manager.disconnect()
        super().end_connection()

    def run(self, *args, **kwargs):
        try:
            return super().run(*args, **kwargs)
        finally:
            if self.dynamic_manager:
                self.dynamic_manager.close()
