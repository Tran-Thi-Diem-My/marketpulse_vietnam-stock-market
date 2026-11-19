"""Serialized subscription transactions on an existing SSI socket; durable membership commits."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
import re
import threading
import time

import requests

from .collector import SubscriptionFailure
from .stock_breadth_protocol import references, stock_topics, timestamp, validate_dynamic_symbols
from .stock_breadth_replay import read_json
from .storage import atomic_json, DurabilityError

TERMINAL = {'APPLIED', 'REJECTED', 'FAILED_ROLLED_BACK', 'FAILED_CONNECTION_LOST'}


def persist(path, value):
    try:
        atomic_json(path, value)
    except OSError as exc:
        raise DurabilityError('Cannot persist dynamic subscription state') from exc


def prepare_membership(symbols, cached_references, cached_universe, token, day, config, clock, cancel):
    """Worker thread only: no websocket/store access; REST cannot block receive/heartbeat."""
    deadline = time.monotonic() + config.get('dynamic_timeout_seconds', 30)
    refreshed_auth = False
    def timeout():
        remaining = deadline - time.monotonic()
        if cancel.is_set() or remaining <= 0:
            raise ValueError('Membership validation cancelled or timed out')
        return min(config['rest_timeout_seconds'], remaining)
    def get(session, endpoint, params):
        nonlocal refreshed_auth
        response = session.get('https://api.ssi.com.vn/api/v3/data/' + endpoint,
                               params=params, timeout=timeout())
        if getattr(response, 'status_code', 200) == 401 and not refreshed_auth:
            refreshed_auth = True
            key, secret = os.getenv('SSI_API_KEY'), os.getenv('SSI_API_SECRET')
            if not key or not secret:
                raise ValueError('REST authentication expired; SSI credentials unavailable')
            auth = session.post('https://api.ssi.com.vn/api/v3/auth/token',
                                json={'apiKey': key, 'apiSecret': secret}, timeout=timeout())
            auth.raise_for_status()
            fresh = auth.json().get('accessToken')
            if not isinstance(fresh, str) or not fresh:
                raise ValueError('SSI did not return a REST access token')
            session.headers['Authorization'] = 'Bearer ' + fresh
            response = session.get('https://api.ssi.com.vn/api/v3/data/' + endpoint, params=params, timeout=timeout())
        response.raise_for_status()
        value = response.json()
        if isinstance(value, dict) and str(value.get('code', 200)) not in ('0', '200'):
            raise ValueError('SSI membership REST request rejected')
        return value
    cached_rows = {r['symbol']: r for r in cached_universe.get('data', [])}
    with requests.Session() as session:
        session.headers.update({'Authorization': 'Bearer ' + token})
        if not set(symbols).issubset(cached_rows):
            value = get(session, 'securitiesByBoard', {'board': 'HOSE'})
            rows = value if isinstance(value, list) else value.get('data', [])
        else:
            rows = list(cached_rows.values())
        matched = [r for r in rows if r.get('symbol') in symbols
                   and (r.get('board') or r.get('exchange')) == 'HOSE'
                   and str(r.get('stockType', '')).lower() == 'stock']
        if len(matched) != len(symbols) or {r['symbol'] for r in matched} != set(symbols):
            raise ValueError('Requested symbols are not all verified HOSE Stock instruments')
        refs = {s: row for s, row in cached_references.get('data', {}).items() if s in symbols}
        if not set(symbols).issubset(refs):
            text_day = day.replace('-', '/')
            seen_references = set()
            for page in range(1, config['max_reference_pages'] + 1):
                value = get(session, 'masterdata', {'from': text_day, 'to': text_day,
                            'pageIndex': page, 'pageSize': 1000})
                rows = value if isinstance(value, list) else value.get('data', [])
                for row in rows:
                    if (row.get('symbol') in symbols and (row.get('board') or row.get('exchange')) == 'HOSE'
                            and str(row.get('tradingDate')).replace('/', '-') == day):
                        if row['symbol'] in seen_references:
                            raise ValueError('Duplicate same-day membership reference')
                        seen_references.add(row['symbol'])
                        refs[row['symbol']] = row
                pages = int(value.get('pagesCount', 1)) if isinstance(value, dict) else 1
                if page >= pages:
                    break
            else:
                raise ValueError('Membership reference page limit reached')
    document = {'session_date': day, 'source': 'SSI_REST_MASTERDATA', 'received_at': clock().isoformat(), 'data': refs}
    _, valid, _ = references(document, day, symbols)
    document['data'] = {s: refs[s] for s in valid}
    document['status'] = 'COMPLETE_REFERENCE_ONLY' if len(valid) == len(symbols) else 'PARTIAL_REFERENCE_ONLY'
    return {'references': document, 'universe': {'session_date': day, 'symbols': list(symbols), 'board': 'HOSE',
            'observed_at': clock().isoformat(), 'status': 'VERIFIED_CURRENT_SSI_STOCK_LIST', 'data': matched}}


class DynamicSubscriptionManager:
    def __init__(self, collector, control_root, prepare=prepare_membership, executor=None, monotonic=time.monotonic):
        self.collector, self.store = collector, collector.store
        self.root, self.prepare, self.monotonic = control_root, prepare, monotonic
        self.executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix='ssi-membership-rest')
        self.pending = None
        self.connection_id = self.token = None
        self.ready = False
        self.phase = 'DISCONNECTED'
        self.consistent = False
        self.last_recorded_status = None
        self.next_scan = self.next_heartbeat = 0
        self.cancel = threading.Event()
        self.reference_refresh = None
        for name in ('subscription_requests', 'subscription_results'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        for commit in self.store.membership_commits:
            self._result(commit['request_id'], 'APPLIED', revision=commit['revision'],
                         raw_line=commit['raw_line'], recovered_from_journal=True)

    def status(self):
        return {'session_date': self.store.day, 'heartbeat_at': self.collector.clock().isoformat(),
                'connection_id': self.connection_id, 'connected': bool(self.connection_id), 'phase': self.phase,
                'subscription_consistent': self.consistent, 'active_revision': self.store.engine.universe_revision,
                'active_symbols': list(self.store.symbols), 'active_topic_count': len(self.store.topics),
                'request_id': self.pending['request']['request_id'] if self.pending else None,
                'target_symbols': self.pending['target'] if self.pending else None}

    def publish(self, phase=None, consistent=None):
        if phase is not None:
            self.phase = phase
        if consistent is not None:
            self.consistent = consistent
        status = self.status()
        marker = {k: status[k] for k in ('phase', 'subscription_consistent', 'request_id')}
        if marker != self.last_recorded_status:
            self.store.dynamic_status(marker, self.collector.run_id, self.connection_id)
            self.last_recorded_status = marker
        persist(self.root / 'dynamic_subscription_status.json', status)
        self.next_heartbeat = self.monotonic() + 5

    def _result(self, request_id, state, **details):
        persist(self.root / 'subscription_results' / (request_id + '.json'), {
            'request_id': request_id, 'session_date': self.store.day, 'state': state,
            'updated_at': self.collector.clock().isoformat(), **details})

    def bind(self, token, connection_id):
        self.token, self.connection_id, self.ready = token, connection_id, False
        self.publish('CONNECTING', False)

    def disconnect(self):
        if self.connection_id is None:
            return
        if self.reference_refresh:
            self.reference_refresh['cancel'].set()
            self.reference_refresh = None
        if self.pending:
            self.cancel.set()
            self._result(self.pending['request']['request_id'], 'FAILED_CONNECTION_LOST')
            self.pending = None
        self.connection_id, self.ready = None, False
        self.publish('DISCONNECTED', False)

    def close(self):
        self.cancel.set()
        if self.reference_refresh:
            self.reference_refresh['cancel'].set()
        self.executor.shutdown(wait=False, cancel_futures=True)

    def start_reference_refresh(self):
        if self.pending or self.reference_refresh or not self.ready:
            return
        if self.monotonic() < self.collector.next_reference_attempt:
            return
        self.collector.next_reference_attempt = self.monotonic() + self.collector.config['reference_retry_seconds']
        cancel = threading.Event()
        symbols = tuple(self.store.symbols)
        future = self.executor.submit(self.prepare, symbols, deepcopy(self.store.references),
            deepcopy(self.store.universe), self.token, self.store.day, self.collector.config,
            self.collector.clock, cancel)
        self.reference_refresh = {'future': future, 'cancel': cancel, 'symbols': symbols}

    def _poll_reference_refresh(self):
        job = self.reference_refresh
        if not job or not job['future'].done():
            return
        self.reference_refresh = None
        try:
            prepared = job['future'].result()
        except Exception as exc:
            self.collector.event('ASYNC_REFERENCE_REFRESH_FAILED', error_type=type(exc).__name__)
            return
        if job['symbols'] != tuple(self.store.symbols):
            return  # Scope changed while REST was in flight; never install an old-universe response.
        document = {**prepared['references'], 'received_at': self.collector.clock().isoformat(),
                    'rest_received_at': prepared['references']['received_at']}
        self.store.references = document
        self.store.save('references_history/async_' + self.collector.run_id + '_' + str(time.time_ns()) + '.json', document)
        if len(document['data']) == len(self.store.symbols):
            self.collector.next_reference_attempt = float('inf')
        self.collector.checkpoint()

    def _start(self, request):
        request_id = request['request_id']
        now = self.collector.clock()
        if (request.get('session_date') != self.store.day or timestamp(request['created_at']) > now
                or timestamp(request['expires_at']) <= now):
            raise ValueError('Wrong session, future request or expired request')
        target = validate_dynamic_symbols(request['symbols'])
        if type(request.get('base_revision')) is not int or request['base_revision'] != self.store.engine.universe_revision:
            raise ValueError('Stale base revision; read status and resubmit')
        if tuple(target) == tuple(self.store.symbols):
            self._result(request_id, 'APPLIED', revision=self.store.engine.universe_revision, no_op=True)
            return
        self.cancel = threading.Event()
        self.pending = {'request': request, 'target': list(target), 'old': list(self.store.symbols),
                        'deadline': self.monotonic() + self.collector.config.get('dynamic_timeout_seconds', 30)}
        self.pending['future'] = self.executor.submit(self.prepare, target, deepcopy(self.store.references),
            deepcopy(self.store.universe), self.token, self.store.day, self.collector.config,
            self.collector.clock, self.cancel)
        self._result(request_id, 'PREPARING')
        self.publish('PREPARING', True)

    def _scan(self):
        for path in sorted((self.root / 'subscription_requests').glob('*.json'), key=lambda p: (p.stat().st_mtime_ns, p.name)):
            request_id = path.stem
            if not re.fullmatch(r'[a-f0-9]{32}', request_id):
                continue
            result = self.root / 'subscription_results' / path.name
            if result.exists() and read_json(result).get('state') in TERMINAL:
                continue
            try:
                request = read_json(path)
                if not isinstance(request, dict):
                    raise ValueError('Request must be an object')
                if request.get('request_id') != request_id:
                    raise ValueError('Request ID and filename differ')
                self._start(request)
            except (ValueError, KeyError, TypeError) as exc:
                self._result(request_id, 'REJECTED', reason=str(exc)[:200])
            if self.pending:
                break

    def _wire(self, adding, removing):
        required = set()
        if removing:
            required.add('UNSUBSCRIBE')
        if adding:
            required.add('SUBSCRIBE')
        self.pending['acks'] = required
        self.pending['next_list'] = self.monotonic() + 1
        # Remove first so a 50->50 replacement does not transiently exceed the cap.
        if removing:
            self.collector.send({'method': 'UNSUBSCRIBE', 'channel': 'DATA', 'topics': list(stock_topics(removing))})
        if adding:
            self.collector.send({'method': 'SUBSCRIBE', 'channel': 'DATA', 'topics': list(stock_topics(adding))})
        self.collector.send({'method': 'LIST_SUBSCRIPTION'})

    def _rollback(self, reason):
        self.pending['reason'] = reason
        self.pending['deadline'] = self.monotonic() + self.collector.config.get('dynamic_timeout_seconds', 30)
        self._result(self.pending['request']['request_id'], 'ROLLING_BACK', reason=reason)
        self.publish('ROLLING_BACK', False)
        old, target = set(self.pending['old']), set(self.pending['target'])
        self._wire(sorted(old - target), sorted(target - old))

    def poll(self):
        if not self.ready:
            return
        self._poll_reference_refresh()
        now = self.monotonic()
        if self.pending:
            if self.phase == 'PREPARING':
                future = self.pending['future']
                if (now >= self.pending['deadline'] or
                        timestamp(self.pending['request']['expires_at']) <= self.collector.clock()):
                    self.cancel.set()
                    self._result(self.pending['request']['request_id'], 'REJECTED', reason='REST validation/request timeout')
                    self.pending = None
                    self.publish('IDLE', True)
                elif future.done():
                    try:
                        self.pending['prepared'] = future.result()
                    except Exception as exc:
                        self._result(self.pending['request']['request_id'], 'REJECTED', reason=type(exc).__name__ + ': ' + str(exc)[:160])
                        self.pending = None
                        self.publish('IDLE', True)
                        return
                    self.pending['deadline'] = now + self.collector.config.get('dynamic_timeout_seconds', 30)
                    self._result(self.pending['request']['request_id'], 'APPLYING')
                    self.publish('APPLYING', False)
                    old, target = set(self.pending['old']), set(self.pending['target'])
                    self._wire(sorted(target - old), sorted(old - target))
            elif now >= self.pending['deadline']:
                if self.phase == 'APPLYING':
                    self._rollback('Confirmation timeout')
                else:
                    # Surface uncertainty; keep receiving/heartbeating and retry rollback on this socket.
                    self.publish('DESYNCHRONIZED', False)
                    self.pending['deadline'] = now + 5
                    old, target = set(self.pending['old']), set(self.pending['target'])
                    self._wire(sorted(old - target), sorted(target - old))
            elif now >= self.pending.get('next_list', float('inf')) and self.phase != 'PREPARING':
                self.collector.send({'method': 'LIST_SUBSCRIPTION'})
                self.pending['next_list'] = now + 1
        elif now >= self.next_scan:
            self.next_scan = now + .5
            self._scan()
        if now >= self.next_heartbeat:
            self.publish()

    def handle(self, message):
        method = str(message.get('method', '')).upper()
        is_list = (method == 'LIST_SUBSCRIPTION' or 'trading' in message) and isinstance(message.get('data'), str)
        if self.pending and self.phase in ('APPLYING', 'ROLLING_BACK', 'DESYNCHRONIZED'):
            if method in ('SUBSCRIBE', 'UNSUBSCRIBE'):
                if (str(message.get('status', '')).lower() != 'ok'
                        or message.get('code') in (400, 401, 403, 429, '400', '401', '403', '429')):
                    if self.phase == 'APPLYING':
                        self._rollback('SSI rejected ' + method)
                    else:
                        self.publish('DESYNCHRONIZED', False)
                    return True
                self.pending['acks'].discard(method)
                if not self.pending['acks']:
                    self.collector.send({'method': 'LIST_SUBSCRIPTION'})
                return True
            if is_list:
                target = self.pending['target'] if self.phase == 'APPLYING' else self.pending['old']
                if self.pending['acks'] or set(message['data'].split(';')) != set(stock_topics(target)):
                    return True  # ACKs and an exact set are both required; partial/stale lists do not commit.
                request_id = self.pending['request']['request_id']
                if self.phase == 'APPLYING':
                    revision = self.store.engine.universe_revision + 1
                    self.store.commit_membership(target, revision, request_id, self.pending['prepared'],
                                                 self.collector.run_id, self.connection_id)
                    self.collector.symbols, self.collector.topics = tuple(self.store.symbols), self.store.topics
                    self.collector.run_state['confirmed_topics'] = list(self.store.topics)
                    self.collector.run_state['subscription_confirmations'].append(list(self.store.topics))
                    self.collector.next_reference_attempt = (float('inf') if len(self.store.engine.reference_book) == len(target) else 0)
                    self._result(request_id, 'APPLIED', revision=revision, raw_line=self.store.raw_line)
                else:
                    self._result(request_id, 'FAILED_ROLLED_BACK', reason=self.pending.get('reason'))
                self.pending = None
                self.publish('IDLE', True)
                self.collector.checkpoint()
                return True
        if is_list:
            if set(message['data'].split(';')) != set(self.store.topics):
                raise SubscriptionFailure('Initial/current topic list differs from committed universe')
            if not self.ready:
                self.ready = True
                self.publish('IDLE', True)
        return False
