"""Five-symbol full-session SSI DATA pilot, independent of the VNINDEX collector."""
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import random
import threading
import time
from uuid import uuid4

import requests
import websocket

from .collector import Collector, AuthFailure, SubscriptionFailure
from .operations import CollectorLock, boundary, trading_date_allowed
from .protocol import now_vn
from .storage import DurabilityError
from .stock_pilot_storage import StockPilotStore, SYMBOLS, TOPICS, positive, sanitize


def load_stock_config(root, path=None):
    root = Path(root).resolve()
    config = json.loads(Path(path or root / 'configs/stock_pilot_websocket.json').read_text(encoding='utf-8'))
    if tuple(config['symbols']) != SYMBOLS or config['board'] != 'HOSE' or config['timezone'] != 'Asia/Ho_Chi_Minh':
        raise ValueError('Stock pilot supports exactly the five approved HOSE symbols')
    if config['websocket_url'] != 'wss://stream.ssi.com.vn/ws/v3':
        raise ValueError('Unexpected stock pilot websocket endpoint')
    directory = (root / config['data_dir']).resolve()
    if directory != root / 'data/intraday/stock_pilot':
        raise ValueError('Stock pilot must use its own data/intraday/stock_pilot directory')
    config['data_dir'] = str(directory)
    config['calendar_file'] = str(root / config['calendar_file'])
    if not 0 < config['heartbeat_interval_seconds'] < config['heartbeat_timeout_seconds']:
        raise ValueError('Invalid stock heartbeat timing')
    if config['start_time'] != '08:55' or config['stop_time'] != '15:05':
        raise ValueError('Stock pilot must use the approved session window')
    if not config['reconnect_delays_seconds'] or any(x <= 0 for x in config['reconnect_delays_seconds']):
        raise ValueError('Invalid reconnect backoff')
    for name in ('subscription_timeout_seconds', 'checkpoint_seconds', 'reference_retry_seconds', 'rest_timeout_seconds', 'max_reference_pages'):
        if config[name] <= 0:
            raise ValueError('Invalid stock pilot timing/limit')
    return config


class StockPilotCollector:
    store_type = StockPilotStore

    def __init__(self, config, stop=None, connect=websocket.create_connection, clock=now_vn):
        self.config, self.stop, self.connect, self.clock = config, stop or threading.Event(), connect, clock
        self.symbols = tuple(config.get('symbols', SYMBOLS))
        self.topics = tuple(f'{kind}.{s}' + ('@tick' if kind != 'market' else '') for kind in ('trade', 'market', 'quote') for s in self.symbols)
        self.root = Path(config['data_dir'])
        self.day = clock().date()
        self.run_id = uuid4().hex
        self.store = self.ws = None
        self.next_reference_attempt = 0
        self.run_state = {'run_id': self.run_id, 'session_date': str(self.day), 'started_at': clock().isoformat(),
            'checkpoint_at': clock().isoformat(), 'ended_at': None, 'state': 'INITIALIZING', 'mode': 'SESSION',
            'connections': [], 'subscription_confirmations': [], 'confirmed_topics': [], 'reconnect_count': 0, 'errors': []}

    def event(self, name, **data):
        self.store.event(name, self.run_id, self.clock().isoformat(), **data)

    def token(self):
        # Reuse the existing backend authentication, without changing the index collector.
        token = Collector.token(self)
        self.store.secrets.append(token)
        return token

    def checkpoint(self):
        self.run_state['checkpoint_at'] = self.clock().isoformat()
        return self.store.checkpoint(self.run_state)

    def on_store_ready(self):
        pass

    def on_connected(self, token, deadline):
        pass

    def poll_controls(self):
        pass

    def handle_control(self, message):
        return False

    def record_received(self, message, text, decode_started_ns, decode_finished_ns):
        self.store.record('RECEIVED', message, self.clock().isoformat(), self.run_id, self.run_state['connection_id'])

    def set_state(self, state):
        self.run_state['state'] = state
        self.event(state, connection_id=self.run_state.get('connection_id'))
        self.checkpoint()

    def should_stop(self):
        request = self.root / 'stop_request.json'
        if request.exists():
            try:
                at = json.loads(request.read_text(encoding='utf-8'))['requested_at']
                if at >= self.run_state['started_at']:
                    self.stop.set()
            except (OSError, ValueError, KeyError):
                pass
        return self.stop.is_set()

    def fetch_references(self, token):
        if time.monotonic() < self.next_reference_attempt:
            return
        self.next_reference_attempt = time.monotonic() + self.config['reference_retry_seconds']
        self.event('REST_REFRESH_STARTED')
        # A fresh session per refresh: no shared mutable HTTP auth with VNINDEX.
        with requests.Session() as session:
            session.headers.update({'Authorization': 'Bearer ' + token})
            base = os.getenv('SSI_BASE_URL', 'https://api.ssi.com.vn').rstrip('/')
            if base != 'https://api.ssi.com.vn':
                raise AuthFailure('Unexpected stock REST endpoint')
            if self.store.universe.get('status') != 'VERIFIED_CURRENT_SSI_STOCK_LIST':
                response = session.get(base + '/api/v3/data/securitiesByBoard', params={'board': 'HOSE'}, timeout=self.config['rest_timeout_seconds'])
                response.raise_for_status()
                value = response.json()
                rows = value if isinstance(value, list) else value.get('data', [])
                matched = [r for r in rows if r.get('symbol') in self.symbols and str(r.get('stockType', '')).lower() == 'stock']
                if len(matched) != len(self.symbols) or {r['symbol'] for r in matched} != set(self.symbols):
                    raise ValueError('PILOT_CURRENT_UNIVERSE_NOT_VERIFIED')
                self.store.universe = {'session_date': str(self.day), 'observed_at': self.clock().isoformat(),
                    'symbols': list(self.symbols), 'board': 'HOSE', 'status': 'VERIFIED_CURRENT_SSI_STOCK_LIST', 'data': matched}
            refs, pages = {}, []
            source_date = self.day.strftime('%Y/%m/%d')
            for page in range(1, self.config['max_reference_pages'] + 1):
                if self.should_stop():
                    return
                response = session.get(base + '/api/v3/data/masterdata',
                    params={'from': source_date, 'to': source_date, 'pageIndex': page, 'pageSize': 1000}, timeout=self.config['rest_timeout_seconds'])
                response.raise_for_status()
                value = response.json()
                rows = value if isinstance(value, list) else value.get('data', [])
                pages.append({'page': page, 'rows': len(rows), 'http_status': response.status_code,
                    'rate_limit_remaining': response.headers.get('X-RATELIMIT-REMAINING')})
                for row in rows:
                    symbol = row.get('symbol')
                    if symbol not in self.symbols or (row.get('board') or row.get('exchange')) != 'HOSE':
                        continue
                    if str(row.get('tradingDate', '')).replace('/', '-')[:10] != str(self.day):
                        continue
                    if symbol in refs:
                        raise ValueError('DUPLICATE_SAME_DAY_REFERENCE')
                    if positive(row.get('refPrice')) is not None:
                        refs[symbol] = row
                total = int(value.get('pagesCount', 1)) if isinstance(value, dict) else 1
                if page >= total:
                    break
                if self.stop.wait(.4):
                    return
            else:
                raise ValueError('MASTERDATA_PAGE_LIMIT')
            reference = {'session_date': str(self.day), 'received_at': self.clock().isoformat(), 'source': 'SSI_REST_MASTERDATA',
                'status': 'COMPLETE_REFERENCE_ONLY' if len(refs) == len(self.symbols) else 'PARTIAL_REFERENCE_ONLY', 'data': refs, 'pages': pages,
                'note': 'REST reference is not a live trade snapshot; never replace it with previous close.'}
            # Do not replace a valid same-day cache with an empty transient response.
            if refs or not self.store.references.get('data'):
                self.store.references = reference
                self.store.save('references_history/' + self.run_id + '_' + uuid4().hex[:8] + '.json', reference)
            self.event('REST_REFRESH_FINISHED', valid_references=len(refs))
            if len(refs) == len(self.symbols):
                self.next_reference_attempt = float('inf')

    def refresh_safely(self, token):
        try:
            self.fetch_references(token)
        except (requests.RequestException, ValueError) as exc:
            code = getattr(getattr(exc, 'response', None), 'status_code', None)
            self.event('REST_REFRESH_FAILED', error_type=type(exc).__name__, http_status=code)
            self.run_state['errors'].append({'at': self.clock().isoformat(), 'kind': 'REST_REFRESH_FAILED', 'http_status': code})
            self.run_state['errors'] = self.run_state['errors'][-100:]
            # Even on a REST failure, retain the stream evidence. Retry no sooner than configured.
        self.checkpoint()

    def send(self, frame):
        self.ws.send(json.dumps(frame))
        self.store.record('SENT', frame, self.clock().isoformat(), self.run_id, self.run_state['connection_id'])

    def end_connection(self):
        if self.run_state['connections'] and self.run_state['connections'][-1]['end'] is None:
            ended = self.clock()
            if self.run_state.get('last_server_at'):
                last_alive = datetime_from_iso(self.run_state['last_server_at']) + timedelta(seconds=self.config['heartbeat_timeout_seconds'])
                ended = min(ended, last_alive)
            self.run_state['connections'][-1]['end'] = ended.isoformat()
        self.run_state['confirmed_topics'] = []
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None

    def serve(self, deadline):
        self.set_state('CONNECTING')
        token = self.token()
        self.refresh_safely(token)
        if self.should_stop() or self.clock() >= deadline:
            return
        self.ws = self.connect(self.config['websocket_url'], header=['Authorization: Bearer ' + token], timeout=10)
        self.ws.settimeout(1)
        self.run_state['connection_id'] = uuid4().hex
        self.run_state['confirmed_topics'] = []
        self.run_state['connections'].append({'start': self.clock().isoformat(), 'end': None})
        self.run_state['last_server_at'] = self.clock().isoformat()
        self.set_state('CONNECTED')
        self.on_connected(token, deadline)
        self.send({'method': 'SUBSCRIBE', 'channel': 'DATA', 'topics': list(self.topics)})
        began = last_server = last_ping = last_checkpoint = time.monotonic()
        list_requested = False
        while not self.should_stop() and self.clock() < deadline:
            self.poll_controls()
            now = time.monotonic()
            if now - last_ping >= self.config['heartbeat_interval_seconds']:
                self.send({'method': 'PING_PONG', 'channel': 'HEARTBEAT'})
                last_ping = now
            if now - last_server > self.config['heartbeat_timeout_seconds']:
                raise ConnectionError('Stock pilot heartbeat timeout')
            if self.run_state['state'] != 'SUBSCRIBED' and now - began > self.config['subscription_timeout_seconds']:
                raise SubscriptionFailure('Exact stock topic list not confirmed')
            if not list_requested and now - began > min(10, self.config['subscription_timeout_seconds'] / 2):
                self.send({'method': 'LIST_SUBSCRIPTION'})
                list_requested = True
            if now - last_checkpoint >= self.config['checkpoint_seconds']:
                self.refresh_safely(token)
                last_checkpoint = time.monotonic()
            try:
                text = self.ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not text:
                raise ConnectionError('Stock socket closed')
            last_server = time.monotonic()
            self.run_state['last_server_at'] = self.clock().isoformat()
            decode_started_ns = time.perf_counter_ns()
            try:
                message = json.loads(text)
            except (TypeError, ValueError, UnicodeDecodeError):
                message = {'invalid_json': True, 'raw_sha256': hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()}
            self.record_received(message, text, decode_started_ns, time.perf_counter_ns())
            if not isinstance(message, dict):
                continue
            if self.handle_control(message):
                continue
            if message.get('code') in (401, 403, 429, '401', '403', '429'):
                raise AuthFailure('SSI rejected stock stream authentication or capacity')
            method = str(message.get('method', '')).upper()
            if method == 'PING':
                self.send({'method': 'PONG', 'channel': 'HEARTBEAT', 'time': message.get('time')})
                self.event('HEARTBEAT_REPLIED')
            elif method in ('PING_PONG', 'PONG'):
                self.event('HEARTBEAT_RECEIVED')
            if method == 'SUBSCRIBE':
                if str(message.get('status', '')).lower() != 'ok':
                    raise SubscriptionFailure('Stock subscriptions rejected')
                self.event('SUBSCRIBE_ACK_ONLY', count_requested=len(self.topics))
                if not list_requested:
                    self.send({'method': 'LIST_SUBSCRIPTION'})
                    list_requested = True
            if (method == 'LIST_SUBSCRIPTION' or 'trading' in message) and isinstance(message.get('data'), str):
                listed = set(message['data'].split(';'))
                confirmed = sorted(set(self.topics) & listed)
                self.run_state['confirmed_topics'] = confirmed
                self.run_state['subscription_confirmations'].append(confirmed)
                self.event('EXACT_TOPIC_LIST', confirmed_count=len(confirmed))
                if len(confirmed) == len(self.topics):
                    self.set_state('SUBSCRIBED')
                else:
                    raise SubscriptionFailure('Incomplete exact stock topic list')

    def run(self, probe_seconds=None, scheduled=False):
        calendar = json.loads(Path(self.config['calendar_file']).read_text(encoding='utf-8'))
        start, end = boundary(self.day, self.config['start_time']), boundary(self.day, self.config['stop_time'])
        if probe_seconds is None:
            if not trading_date_allowed(self.day, calendar) or self.clock() >= end:
                return {'state': 'SKIPPED_OUTSIDE_SESSION', 'exit_code': 0}
            if scheduled and (start - self.clock()).total_seconds() > 120:
                return {'state': 'SKIPPED_EARLY_LOGON_DAILY_TRIGGER_WILL_START', 'exit_code': 0}
        else:
            end = self.clock() + timedelta(seconds=probe_seconds)
            self.run_state['mode'] = 'BOUNDED_PROBE'
        try:
            lock = CollectorLock(self.root / 'collector.lock')
            lock.__enter__()
        except RuntimeError:
            return {'state': 'SKIPPED_STOCK_PILOT_ALREADY_RUNNING', 'exit_code': 0}
        try:
            directory = self.root / str(self.day)
            if probe_seconds is not None:
                directory = self.root / 'probes' / self.run_id / str(self.day)
            self.store = self.store_type(directory, self.day,
                secrets=[os.getenv('SSI_API_KEY'), os.getenv('SSI_API_SECRET')], symbols=self.symbols)
            self.run_state['directory'] = str(directory)
            self.on_store_ready()
            self.run_state['started_at'] = self.clock().isoformat()
            self.event('RUN_STARTED', mode=self.run_state['mode'], late_start=self.clock() > boundary(self.day, '09:00'))
            if len(self.store.references.get('data', {})) == len(self.symbols):
                self.next_reference_attempt = float('inf')
            self.set_state('WAITING' if probe_seconds is None and self.clock() < start else 'INITIALIZING')
            while probe_seconds is None and self.clock() < start and not self.should_stop():
                self.stop.wait(min(15, max(0, (start - self.clock()).total_seconds())))
                self.checkpoint()
            attempts = 0
            while not self.should_stop() and self.clock() < end:
                try:
                    self.serve(end)
                    break
                except DurabilityError:
                    raise
                except Exception as exc:
                    self.end_connection()
                    self.run_state['errors'].append({'at': self.clock().isoformat(), 'kind': type(exc).__name__})
                    self.run_state['errors'] = self.run_state['errors'][-100:]
                    self.set_state('DISCONNECTED')
                finally:
                    self.end_connection()
                if self.should_stop() or self.clock() >= end:
                    break
                self.run_state['reconnect_count'] += 1
                delays = self.config['reconnect_delays_seconds']
                delay = min(delays[min(attempts, len(delays) - 1)] + random.uniform(0, .5), delays[-1])
                attempts += 1
                self.event('RECONNECT_BACKOFF', seconds=delay)
                self.set_state('RECONNECTING')
                self.stop.wait(min(delay, max(0, (end - self.clock()).total_seconds())))
            self.end_connection()
            self.run_state['ended_at'] = self.clock().isoformat()
            self.set_state('CLOSED' if probe_seconds is None and self.clock() >= end else 'STOPPED')
            report = self.checkpoint()
            return {'state': self.run_state['state'], 'exit_code': 0, 'report': str(directory / 'report.json'),
                'maximum_observed_confirmed_topic_count': report['maximum_observed_confirmed_topic_count'], 'message_counts': report['message_counts']}
        except KeyboardInterrupt:
            self.stop.set()
            self.end_connection()
            self.run_state.update(state='STOPPED', ended_at=self.clock().isoformat())
            self.checkpoint()
            return {'state': 'STOPPED', 'exit_code': 0}
        except Exception as exc:
            if self.store:
                self.end_connection()
                self.run_state.update(state='FAILED', ended_at=self.clock().isoformat())
                self.run_state['errors'].append({'at': self.clock().isoformat(), 'kind': type(exc).__name__})
                self.checkpoint()
            return {'state': 'FAILED', 'exit_code': 2, 'error_type': type(exc).__name__}
        finally:
            if self.store:
                self.store.close()
            lock.__exit__(None, None, None)


def datetime_from_iso(value):
    from datetime import datetime
    return datetime.fromisoformat(value)
