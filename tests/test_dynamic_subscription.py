"""Dynamic membership is confirmed, causal, bounded and restartable without closing a healthy WS."""
from concurrent.futures import Future
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

import websocket

from scripts.change_stock_subscriptions import submit_change
from src.intraday.dynamic_subscription import DynamicSubscriptionManager, prepare_membership
from src.intraday.protocol import VN
from src.intraday.stock_breadth_protocol import stock_topics, timestamp
from src.intraday.stock_breadth_replay import read_json
from src.intraday.stock_trial import StockTrialCollector, StockTrialStore
from tests.test_stock_breadth_engine import DAY, envelope
from tests.test_stock_trial import SYMBOLS20, CONFIG, ROOT, refs


class ImmediateExecutor:
    def submit(self, fn, *args):
        future = Future()
        try:
            future.set_result(fn(*args))
        except Exception as exc:
            future.set_exception(exc)
        return future
    def shutdown(self, **kwargs):
        pass


def prepared(symbols, cached, universe, token, day, config, clock, cancel):
    doc = refs(symbols)
    doc['received_at'] = clock().isoformat()
    return {'references': doc, 'universe': {'session_date': day, 'symbols': list(symbols),
            'status': 'VERIFIED_CURRENT_SSI_STOCK_LIST', 'data': [
                {'symbol': s, 'board': 'HOSE', 'stockType': 'Stock'} for s in symbols]}}


class Harness:
    def __init__(self, root, executor=None, prepare=prepared):
        self.root, self.now, self.mono = root, datetime(2026, 11, 19, 9, 30, tzinfo=VN), 0
        self.config = {**CONFIG, 'dynamic_timeout_seconds': 3}
        self.run_id = 'fixture'
        self.clock = lambda: self.now
        self.store = StockTrialStore(root / DAY, DAY, symbols=SYMBOLS20, clock=self.clock)
        self.store.references = refs(available='09:30:00')
        self.store.universe = prepared(SYMBOLS20, None, None, None, DAY, None, self.clock, None)['universe']
        self.store.save('references_history/initial.json', self.store.references)
        self.store.checkpoint()
        self.symbols, self.topics = self.store.symbols, self.store.topics
        self.run_state = {'confirmed_topics': list(self.topics), 'subscription_confirmations': [list(self.topics)]}
        self.sent = []
        self.manager = DynamicSubscriptionManager(self, root, prepare, executor or ImmediateExecutor(), lambda: self.mono)
        self.manager.bind('FIXTURE_TOKEN', 'same-connection')
        self.manager.handle({'trading': '', 'data': ';'.join(self.topics)})

    def send(self, frame):
        self.sent.append(deepcopy(frame))
        self.store.record('SENT', frame, self.now.isoformat(), self.run_id, 'same-connection')

    def checkpoint(self):
        return self.store.checkpoint()

    def tick(self, seconds=1):
        self.mono += seconds
        self.now += timedelta(seconds=seconds)

    def start(self, target, revision=None):
        self.tick()
        request = submit_change(self.root, target, self.store.engine.universe_revision if revision is None else revision, self.clock)
        self.manager.poll()
        self.manager.poll()
        return request

    def confirm(self, target):
        for method in sorted(self.manager.pending['acks']):
            self.manager.handle({'method': method, 'status': 'ok', 'channel': 'DATA'})
        self.manager.handle({'method': 'LIST_SUBSCRIPTION', 'data': ';'.join(stock_topics(target))})

    def change(self, target):
        request = self.start(target)
        self.confirm(target)
        return read_json(self.root / 'subscription_results' / (request['request_id'] + '.json'))

    def price(self, symbol='FPT', price='10100', volume='100'):
        row = envelope(symbol=symbol, price=price, volume=volume)
        self.store.record('RECEIVED', row['frame'], self.now.isoformat(), self.run_id, 'same-connection')

    def close(self):
        self.manager.disconnect()
        self.manager.close()
        self.store.close()


class DynamicSubscriptionTests(unittest.TestCase):
    def test_add_waits_for_acks_and_exact_list_and_keeps_retained_state(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                h.price()
                target = SYMBOLS20 + ('VJC',)
                h.start(target)
                h.manager.handle({'data': ';'.join(stock_topics(target)), 'method': 'LIST_SUBSCRIPTION'})
                self.assertEqual(len(h.store.symbols), 20)  # List before ACK cannot commit.
                h.manager.handle({'method': 'SUBSCRIBE', 'status': 'ok'})
                h.manager.handle({'method': 'LIST_SUBSCRIPTION', 'data': ';'.join(stock_topics(target)[:-1])})
                self.assertEqual(h.store.engine.universe_revision, 0)
                h.manager.handle({'method': 'LIST_SUBSCRIPTION', 'data': ';'.join(stock_topics(target))})
                self.assertEqual(h.store.engine.universe_revision, 1)
                self.assertEqual(h.store.engine.states['FPT'], 'ADVANCING')
                self.assertEqual(h.store.engine.states['VJC'], 'UNKNOWN')
                self.assertEqual(h.store.engine.counts['UNKNOWN'], 20)
                self.assertEqual(h.manager.connection_id, 'same-connection')
            finally:
                h.close()

    def test_shrink_to_one_and_readd_requires_fresh_price(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                h.price()
                self.assertEqual(h.change(('ACB',))['state'], 'APPLIED')
                self.assertEqual(h.store.engine.snapshot(h.now)['N'], 1)
                self.assertFalse(any(key[1] == 'FPT' for key in h.store.latest))
                self.assertEqual(h.change(('ACB', 'FPT'))['state'], 'APPLIED')
                self.assertEqual(h.store.engine.states['FPT'], 'UNKNOWN')
                self.assertIsNone(h.store.engine.latest['FPT'])
                h.tick()
                h.price()
                self.assertEqual(h.store.engine.states['FPT'], 'ADVANCING')
                h.store.engine.verify()
            finally:
                h.close()

    def test_stale_revision_duplicate_request_and_noop_are_safe(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                first = h.change(SYMBOLS20 + ('VJC',))
                sent = len(h.sent)
                h.tick()
                h.manager.poll()
                self.assertEqual(len(h.sent), sent)
                stale = h.start(SYMBOLS20, revision=0)
                self.assertEqual(read_json(h.root / 'subscription_results' / (stale['request_id'] + '.json'))['state'], 'REJECTED')
                noop = h.start(h.store.symbols)
                result = read_json(h.root / 'subscription_results' / (noop['request_id'] + '.json'))
                self.assertTrue(result['no_op'])
                self.assertEqual(result['revision'], first['revision'])
            finally:
                h.close()

    def test_fifty_stock_replacement_removes_before_adding(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                fifty = SYMBOLS20 + tuple(f'X{i:02d}' for i in range(30))
                h.change(fifty)
                h.sent.clear()
                replacement = fifty[:-1] + ('Y99',)
                h.start(replacement)
                methods = [m['method'] for m in h.sent]
                self.assertEqual(methods[:2], ['UNSUBSCRIBE', 'SUBSCRIBE'])
                active = set(stock_topics(fifty))
                for frame in h.sent:
                    if frame['method'] == 'UNSUBSCRIBE': active.difference_update(frame['topics'])
                    if frame['method'] == 'SUBSCRIBE': active.update(frame['topics'])
                    self.assertLessEqual(len(active), 150)
                h.confirm(replacement)
                self.assertEqual(h.store.engine.snapshot(h.now)['N'], 50)
            finally:
                h.close()

    def test_disconnect_aborts_pending_change_and_next_connection_uses_committed_universe(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                request = h.start(SYMBOLS20 + ('VJC',))
                h.manager.disconnect()
                result = read_json(h.root / 'subscription_results' / (request['request_id'] + '.json'))
                self.assertEqual(result['state'], 'FAILED_CONNECTION_LOST')
                h.manager.bind('new-token', 'replacement-connection')
                h.manager.handle({'trading': '', 'data': ';'.join(stock_topics(SYMBOLS20))})
                self.assertEqual(h.store.symbols, SYMBOLS20)
                self.assertTrue(h.manager.ready)
            finally:
                h.close()

    def test_crash_before_commit_can_retry_same_request_after_restart(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            h = Harness(root)
            request = h.start(SYMBOLS20 + ('VJC',))
            h.manager.close()  # Simulated process loss without a disconnect/final status marker.
            h.store.close()
            h.store = StockTrialStore(root / DAY, DAY, symbols=SYMBOLS20, clock=h.clock)
            h.symbols, h.topics = h.store.symbols, h.store.topics
            h.manager = DynamicSubscriptionManager(h, root, prepared, ImmediateExecutor(), lambda: h.mono)
            try:
                self.assertEqual(h.store.engine.universe_revision, 0)
                h.manager.bind('new-token', 'new-connection')
                h.manager.handle({'trading': '', 'data': ';'.join(stock_topics(SYMBOLS20))})
                h.manager.poll()
                h.manager.poll()
                h.confirm(SYMBOLS20 + ('VJC',))
                result = read_json(root / 'subscription_results' / (request['request_id'] + '.json'))
                self.assertEqual(result['state'], 'APPLIED')
                self.assertEqual(h.store.engine.universe_revision, 1)
            finally:
                h.close()

    def test_preparing_rest_does_not_block_existing_price_events(self):
        class PendingExecutor(ImmediateExecutor):
            def submit(self, *args):
                return Future()
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp), executor=PendingExecutor())
            try:
                h.start(SYMBOLS20 + ('VJC',))
                self.assertEqual(h.manager.phase, 'PREPARING')
                h.price()
                self.assertEqual(h.store.engine.states['FPT'], 'ADVANCING')
                h.tick(4)
                h.manager.poll()
                self.assertIsNone(h.manager.pending)
                self.assertFalse(any(m['method'] == 'SUBSCRIBE' for m in h.sent))
            finally:
                h.close()

    def test_periodic_reference_retry_is_async_and_applies_at_observation_time(self):
        class PendingExecutor(ImmediateExecutor):
            def submit(self, *args):
                return Future()
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp), executor=PendingExecutor())
            try:
                h.next_reference_attempt = 0
                h.manager.start_reference_refresh()
                job = h.manager.reference_refresh
                self.assertFalse(job['future'].done())
                h.price()
                self.assertEqual(h.store.engine.states['FPT'], 'ADVANCING')
                document = prepared(SYMBOLS20, None, None, None, DAY, None, h.clock, None)
                fetched_at = document['references']['received_at']
                h.tick()
                job['future'].set_result(document)
                h.manager.poll()
                self.assertEqual(h.store.engine.reference_at, h.now)
                self.assertEqual(h.store.references['rest_received_at'], fetched_at)
                self.assertEqual(h.next_reference_attempt, float('inf'))
            finally:
                h.close()

    def test_timeout_and_negative_ack_rollback_without_universe_change(self):
        for negative in (False, True):
            with self.subTest(negative=negative), TemporaryDirectory() as tmp:
                h = Harness(Path(tmp))
                try:
                    request = h.start(SYMBOLS20 + ('VJC',))
                    if negative:
                        h.manager.handle({'method': 'SUBSCRIBE', 'status': 'error', 'code': 403})
                    else:
                        h.tick(4)
                        h.manager.poll()
                    self.assertEqual(h.manager.phase, 'ROLLING_BACK')
                    h.confirm(SYMBOLS20)
                    self.assertEqual(h.manager.phase, 'IDLE')
                    self.assertEqual(tuple(h.store.symbols), SYMBOLS20)
                    self.assertEqual(h.store.engine.universe_revision, 0)
                    result = read_json(h.root / 'subscription_results' / (request['request_id'] + '.json'))
                    self.assertEqual(result['state'], 'FAILED_ROLLED_BACK')
                finally:
                    h.close()

    def test_failed_rollback_exposes_desync_and_later_recovers_on_same_connection(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                h.start(SYMBOLS20 + ('VJC',))
                h.tick(4)
                h.manager.poll()
                h.tick(4)
                h.manager.poll()
                self.assertEqual(h.manager.phase, 'DESYNCHRONIZED')
                self.assertFalse(h.manager.status()['subscription_consistent'])
                h.price()
                h.confirm(SYMBOLS20)
                self.assertTrue(h.manager.status()['subscription_consistent'])
                self.assertEqual(h.manager.connection_id, 'same-connection')
            finally:
                h.close()

    def test_invalid_scope_and_expired_request_never_send_wire_commands(self):
        with TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            try:
                for symbols in ([], ['*'], list(SYMBOLS20) + ['FPT'], ['X' + str(i) for i in range(51)]):
                    with self.assertRaises(ValueError):
                        submit_change(h.root, symbols, 0, h.clock)
                request = submit_change(h.root, SYMBOLS20 + ('VJC',), 0, h.clock, ttl_seconds=-1)
                h.manager.poll()
                self.assertEqual(read_json(h.root / 'subscription_results' / (request['request_id'] + '.json'))['state'], 'REJECTED')
                self.assertEqual(h.sent, [])
            finally:
                h.close()

    def test_restart_restores_commits_prices_minutes_and_recovers_missing_result(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            h = Harness(root)
            h.price()
            result = h.change(SYMBOLS20 + ('VJC',))
            h.tick(65)
            h.store.checkpoint()
            expected = deepcopy(h.store.minute_snapshots)
            expected_final = h.store.engine.snapshot(h.now)
            now = h.now
            h.close()
            (root / 'subscription_results' / (result['request_id'] + '.json')).unlink()
            recovered = StockTrialStore(root / DAY, DAY, symbols=SYMBOLS20, clock=lambda: now)
            try:
                recovered.checkpoint()
                self.assertEqual(recovered.engine.snapshot(now), expected_final)
                self.assertEqual(recovered.minute_snapshots, expected)
                self.assertEqual(recovered.engine.universe_revision, 1)
                self.assertEqual(recovered.engine.states['VJC'], 'UNKNOWN')
                h.store = recovered
                manager = DynamicSubscriptionManager(h, root, executor=ImmediateExecutor())
                self.assertTrue(read_json(root / 'subscription_results' / (result['request_id'] + '.json'))['recovered_from_journal'])
                manager.close()
            finally:
                recovered.close()

    def test_worker_rejects_non_hose_and_keeps_missing_reference_unknown(self):
        class Response:
            def __init__(self, data): self.data = data
            def raise_for_status(self): pass
            def json(self): return self.data
        class Session:
            def __init__(self, listing): self.headers, self.listing = {}, listing
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def get(self, url, **kwargs):
                return Response(self.listing if url.endswith('securitiesByBoard') else {'data': [], 'pagesCount': 1})
        at = datetime(2026, 11, 19, 9, 30, tzinfo=VN)
        for board in ('HNX', 'HOSE'):
            with patch('src.intraday.dynamic_subscription.requests.Session', return_value=Session([
                    {'symbol': 'VJC', 'board': board, 'stockType': 'Stock'}])):
                if board == 'HNX':
                    with self.assertRaises(ValueError):
                        prepare_membership(('VJC',), refs(), {}, 'fixture', DAY, CONFIG, lambda: at, threading.Event())
                else:
                    result = prepare_membership(('VJC',), refs(), {}, 'fixture', DAY, CONFIG, lambda: at, threading.Event())
                    self.assertEqual(result['references']['data'], {})

    def test_worker_refreshes_expired_rest_auth_without_touching_websocket(self):
        class Response:
            def __init__(self, data, status=200): self.data, self.status_code = data, status
            def raise_for_status(self):
                if self.status_code >= 400: raise ValueError('fixture HTTP error')
            def json(self): return self.data
        class Session:
            def __init__(self): self.headers, self.calls, self.posts = {}, 0, 0
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def post(self, url, **kwargs):
                self.posts += 1
                return Response({'accessToken': 'FRESH_FIXTURE_TOKEN'})
            def get(self, url, **kwargs):
                self.calls += 1
                if self.calls == 1: return Response({}, 401)
                if url.endswith('securitiesByBoard'):
                    return Response([{'symbol': 'VJC', 'board': 'HOSE', 'stockType': 'Stock'}])
                return Response({'data': [], 'pagesCount': 1})
        session = Session()
        with patch('src.intraday.dynamic_subscription.requests.Session', return_value=session), \
             patch.dict('os.environ', {'SSI_API_KEY': 'FIXTURE_KEY', 'SSI_API_SECRET': 'FIXTURE_SECRET'}):
            result = prepare_membership(('VJC',), refs(), {}, 'OLD_FIXTURE_TOKEN', DAY, CONFIG,
                                        lambda: datetime(2026, 11, 19, 9, 30, tzinfo=VN), threading.Event())
        self.assertEqual(session.posts, 1)
        self.assertEqual(session.headers['Authorization'], 'Bearer FRESH_FIXTURE_TOKEN')
        self.assertEqual(result['universe']['symbols'], ['VJC'])
        self.assertNotIn('FIXTURE_TOKEN', json.dumps(result))

    def test_full_collector_adds_on_one_socket_without_reconnect(self):
        with TemporaryDirectory() as tmp:
            at = datetime(2026, 11, 19, 9, 30, tzinfo=VN)
            stop = threading.Event()
            class Collector(StockTrialCollector):
                def on_store_ready(self):
                    super().on_store_ready()
                    self.dynamic_manager.executor.shutdown(wait=False)
                    self.dynamic_manager.executor = ImmediateExecutor()
                    self.dynamic_manager.prepare = prepared
            cfg = {**CONFIG, 'data_dir': tmp, 'calendar_file': str(ROOT / CONFIG['calendar_file'])}
            collector = Collector(cfg, stop=stop, clock=lambda: at)
            sockets = []
            class Socket:
                def __init__(self): self.actual, self.queue, self.requested, self.closed = set(), [], False, False
                def settimeout(self, _): pass
                def close(self): self.closed = True
                def send(self, text):
                    frame = json.loads(text)
                    if frame['method'] in ('SUBSCRIBE', 'UNSUBSCRIBE'):
                        if frame['method'] == 'SUBSCRIBE': self.actual.update(frame['topics'])
                        else: self.actual.difference_update(frame['topics'])
                        self.queue.append({'method': frame['method'], 'status': 'ok'})
                    elif frame['method'] == 'LIST_SUBSCRIPTION':
                        self.queue.append({'trading': '', 'data': ';'.join(sorted(self.actual))})
                def recv(self):
                    if self.queue: return json.dumps(self.queue.pop(0))
                    if not self.requested:
                        submit_change(collector.store.directory.parent, SYMBOLS20 + ('VJC',), 0, lambda: at)
                        self.requested = True
                        return json.dumps(envelope()['frame'])
                    if collector.store.engine.universe_revision == 1: stop.set()
                    time.sleep(.002)
                    raise websocket.WebSocketTimeoutException()
            def connect(*_, **__):
                sock = Socket()
                sockets.append(sock)
                return sock
            collector.connect = connect
            def refresh(_):
                data = prepared(SYMBOLS20, None, None, None, DAY, None, lambda: at, None)
                collector.store.references, collector.store.universe = data['references'], data['universe']
            watchdog = threading.Timer(5, stop.set)
            watchdog.start()
            try:
                with patch.object(collector, 'token', return_value='fixture'), patch.object(collector, 'fetch_references', side_effect=refresh):
                    result = collector.run()
                self.assertEqual(result['exit_code'], 0)
                self.assertEqual(len(sockets), 1)
                self.assertEqual(collector.run_state['reconnect_count'], 0)
                self.assertEqual(collector.store.engine.universe_revision, 1)
                self.assertEqual(len(collector.store.symbols), 21)
            finally:
                watchdog.cancel()
