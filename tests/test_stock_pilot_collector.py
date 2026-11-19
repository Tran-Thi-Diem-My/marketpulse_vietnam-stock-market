"""Mock stock DATA fixtures stay in temporary directories, never production journals."""
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

import websocket

from src.intraday.protocol import VN
from src.intraday.operations import CollectorLock
from src.intraday.stock_pilot_collector import StockPilotCollector, load_stock_config
from src.intraday.stock_pilot_storage import StockPilotStore, TOPICS, SYMBOLS, sanitize
from src.intraday.storage import DurabilityError

ROOT = Path(__file__).resolve().parents[1]
DAY = '2026-11-19'
AT = datetime(2026, 11, 19, 9, 30, tzinfo=VN)
ACK = {'method': 'SUBSCRIBE', 'status': 'ok', 'channel': 'DATA'}
LIST = {'trading': 'PRIVATE_ACCOUNT_SCOPE', 'data': ';'.join(TOPICS)}


def data(kind='trade', symbol='FPT', **values):
    payload = {'s': symbol, 't': '2026/11/19 09:30:00', 'p': '48500', **values}
    return {'channel': 'DATA', 'topic': f'{kind}.{symbol}', 'data': payload}


class FakeSocket:
    def __init__(self, frames, stop):
        self.frames, self.sent, self.stop, self.closed = list(frames), [], stop, False

    def settimeout(self, _): pass
    def send(self, text): self.sent.append(json.loads(text))
    def close(self): self.closed = True
    def recv(self):
        if not self.frames:
            self.stop.set()
            raise websocket.WebSocketTimeoutException()
        item = self.frames.pop(0)
        if callable(item): item = item()
        if isinstance(item, Exception): raise item
        return item if isinstance(item, str) else json.dumps(item)


class StockPilotTests(unittest.TestCase):
    def config(self, temp):
        cfg = load_stock_config(ROOT)
        cfg.update(data_dir=str(Path(temp) / 'stock_pilot'), reconnect_delays_seconds=[.001],
            checkpoint_seconds=.001, heartbeat_interval_seconds=.001, heartbeat_timeout_seconds=.5,
            subscription_timeout_seconds=.05, reference_retry_seconds=1)
        return cfg

    def collector(self, temp, groups, clock=lambda: AT):
        stop, sockets = threading.Event(), []
        def connect(*_, **__):
            sock = FakeSocket(groups[len(sockets)], stop)
            sockets.append(sock)
            return sock
        collector = StockPilotCollector(self.config(temp), stop=stop, connect=connect, clock=clock)
        return collector, sockets

    def run_mock(self, collector):
        def refs(_):
            collector.store.references = {'session_date': DAY, 'source': 'FIXTURE_ONLY', 'data': {
                symbol: {'board': 'HOSE', 'symbol': symbol, 'tradingDate': DAY, 'refPrice': '48500', 'floor': '45000', 'ceiling': '52000'} for symbol in SYMBOLS}}
        watchdog = threading.Timer(5, collector.stop.set)
        watchdog.start()
        try:
            with patch.object(collector, 'token', side_effect=['FIXTURE_TOKEN_ONE', 'FIXTURE_TOKEN_TWO', 'FIXTURE_TOKEN_THREE']) as token, \
                 patch.object(collector, 'fetch_references', side_effect=refs):
                result = collector.run()
                return result, token.call_count
        finally:
            watchdog.cancel()

    def test_reconnect_refresh_token_resubscribe_exact_fifteen_and_heartbeat(self):
        with TemporaryDirectory() as temp:
            collector, sockets = self.collector(temp, [[ACK, LIST, {'method': 'PING', 'time': 'fixture'}, ''],
                [ACK, LIST, data(), {'method': 'PING_PONG', 'status': 'ok'}]])
            result, tokens = self.run_mock(collector)
            self.assertEqual(result['exit_code'], 0)
            self.assertEqual(tokens, 2)
            self.assertEqual(collector.run_state['reconnect_count'], 1)
            self.assertEqual(len(sockets), 2)
            for sock in sockets:
                self.assertEqual([m['topics'] for m in sock.sent if m.get('method') == 'SUBSCRIBE'], [list(TOPICS)])
                self.assertTrue(any(m.get('method') == 'LIST_SUBSCRIPTION' for m in sock.sent))
                self.assertTrue(sock.closed)
            self.assertTrue(any(m.get('method') == 'PONG' for m in sockets[0].sent))
            report = json.loads(Path(result['report']).read_text(encoding='utf-8'))
            self.assertEqual(report['maximum_observed_confirmed_topic_count'], 15)
            self.assertEqual(report['current_confirmed_topic_count'], 0)
            self.assertEqual(report['message_counts']['trade'], 1)
            self.assertEqual(report['positive_current_day_trade_symbols'], ['FPT'])
            self.assertIsNone(report['net_breadth_count'])
            self.assertNotEqual(report['data_status'], 'LIVE')
            raw = (Path(result['report']).parent / 'websocket_raw.jsonl').read_text(encoding='utf-8')
            self.assertNotIn('PRIVATE_ACCOUNT_SCOPE', raw)

    def test_ack_without_list_never_confirms_subscriptions_or_creates_prices(self):
        with TemporaryDirectory() as temp:
            collector, _ = self.collector(temp, [[ACK, {'method': 'PING', 'time': 'fixture'}]])
            result, _ = self.run_mock(collector)
            report = json.loads(Path(result['report']).read_text(encoding='utf-8'))
            self.assertEqual(report['maximum_observed_confirmed_topic_count'], 0)
            self.assertEqual(report['message_counts'], {'trade': 0, 'market': 0, 'quote': 0})
            self.assertEqual(report['price_message_coverage_pct'], 0)
            self.assertEqual(report['unknown_price_state_count'], 5)
            self.assertIsNone(report['net_breadth_count'])

    def test_partial_list_is_not_accepted_and_retries(self):
        with TemporaryDirectory() as temp:
            collector, _ = self.collector(temp, [[ACK, {'trading': '', 'data': 'trade.FPT@tick'}], [ACK, LIST]])
            result, _ = self.run_mock(collector)
            report = json.loads(Path(result['report']).read_text())
            self.assertEqual(report['reconnect_count'], 1)
            self.assertEqual(report['maximum_observed_confirmed_topic_count'], 15)

    def test_heartbeat_silence_triggers_reconnect_and_client_ping(self):
        with TemporaryDirectory() as temp:
            stop, sockets = threading.Event(), []
            class SilentSocket(FakeSocket):
                def recv(self):
                    if self.frames: return super().recv()
                    time.sleep(.005)
                    raise websocket.WebSocketTimeoutException()
            def connect(*_, **__):
                sock = SilentSocket([ACK, LIST], stop) if not sockets else FakeSocket([ACK, LIST], stop)
                sockets.append(sock)
                return sock
            cfg = self.config(temp)
            cfg.update(heartbeat_interval_seconds=.03, heartbeat_timeout_seconds=.2, subscription_timeout_seconds=2)
            collector = StockPilotCollector(cfg, stop=stop, connect=connect, clock=lambda: AT)
            result, _ = self.run_mock(collector)
            self.assertEqual(result['exit_code'], 0)
            self.assertEqual(len(sockets), 2)
            self.assertTrue(any(m.get('method') == 'PING_PONG' for m in sockets[0].sent))
            self.assertEqual(collector.run_state['reconnect_count'], 1)

    def test_duplicate_collector_is_skipped_and_index_lock_is_independent(self):
        with TemporaryDirectory() as temp:
            collector, _ = self.collector(temp, [[ACK, LIST]])
            directory = Path(collector.config['data_dir'])
            with CollectorLock(directory / 'collector.lock'):
                self.assertEqual(collector.run()['state'], 'SKIPPED_STOCK_PILOT_ALREADY_RUNNING')
            index = Path(temp) / 'vnindex'
            index.mkdir()
            sentinel = index / 'vnindex.csv'
            sentinel.write_bytes(b'UNCHANGED_INDEX_DATA')
            with CollectorLock(index / 'collector.lock'):
                result, _ = self.run_mock(collector)
            self.assertEqual(result['exit_code'], 0)
            self.assertEqual(sentinel.read_bytes(), b'UNCHANGED_INDEX_DATA')

    def test_restart_mid_session_replays_journal_and_keeps_runs(self):
        with TemporaryDirectory() as temp:
            for _ in range(2):
                collector, _ = self.collector(temp, [[ACK, LIST, data()]])
                result, _ = self.run_mock(collector)
                self.assertEqual(result['exit_code'], 0)
            folder = Path(result['report']).parent
            report = json.loads((folder / 'report.json').read_text())
            self.assertEqual(report['run_count'], 2)
            self.assertEqual(report['message_counts']['trade'], 2)
            rows = [json.loads(line) for line in (folder / 'websocket_raw.jsonl').read_text().splitlines()]
            trades = [row for row in rows if row['frame'].get('topic') == 'trade.FPT']
            self.assertEqual(len(trades), 2)
            self.assertNotEqual(trades[0]['raw_id'], trades[1]['raw_id'])

    def test_lunch_break_does_not_restart_and_end_time_closes(self):
        with TemporaryDirectory() as temp:
            current = [datetime(2026, 11, 19, 11, 29, tzinfo=VN)]
            def afternoon():
                current[0] = datetime(2026, 11, 19, 13, 1, tzinfo=VN)
                return data(t='2026/11/19 13:01:00')
            def close():
                current[0] = datetime(2026, 11, 19, 15, 5, 1, tzinfo=VN)
                return {'method': 'PING_PONG', 'status': 'ok'}
            collector, sockets = self.collector(temp, [[ACK, LIST, data(t='2026/11/19 11:29:00'), afternoon, close]], clock=lambda: current[0])
            result, _ = self.run_mock(collector)
            self.assertEqual(result['state'], 'CLOSED')
            self.assertEqual(len(sockets), 1)
            report = json.loads(Path(result['report']).read_text())
            self.assertEqual(report['message_counts']['trade'], 2)
            self.assertEqual(report['data_status'], 'CLOSED')

    def test_early_login_holiday_and_late_login_gate(self):
        with TemporaryDirectory() as temp:
            for moment, expected in ((datetime(2026, 11, 19, 7, 0, tzinfo=VN), 'SKIPPED_EARLY_LOGON_DAILY_TRIGGER_WILL_START'),
                                     (datetime(2026, 11, 19, 16, 0, tzinfo=VN), 'SKIPPED_OUTSIDE_SESSION'),
                                     (datetime(2026, 11, 24, 9, 30, tzinfo=VN), 'SKIPPED_OUTSIDE_SESSION')):
                collector, sockets = self.collector(temp, [], clock=lambda: moment)
                self.assertEqual(collector.run(scheduled=True)['state'], expected)
                self.assertEqual(sockets, [])

    def test_failures_before_data_still_create_report(self):
        with TemporaryDirectory() as temp:
            collector, _ = self.collector(temp, [])
            def fail():
                collector.stop.set()
                raise ConnectionError('fixture')
            with patch.object(collector, 'token', side_effect=fail):
                result = collector.run()
            report = json.loads(Path(result['report']).read_text())
            self.assertEqual(report['acceptance']['connection'], 'PENDING')
            self.assertEqual(report['message_counts']['trade'], 0)
            self.assertTrue(report['errors'])

    def test_raw_journal_tail_repair_and_secrets_redacted(self):
        with TemporaryDirectory() as temp:
            store = StockPilotStore(temp, DAY, secrets=['FIXTURE_SECRET'])
            store.record('RECEIVED', data(note='FIXTURE_SECRET', token='private', nested=json.dumps({'api_secret': 'private'})), AT.isoformat(), 'run', 'conn')
            raw = store.raw_path
            store.close()
            with raw.open('ab') as handle: handle.write(b'{"torn":')
            store = StockPilotStore(temp, DAY)
            self.assertEqual(store.counts['trade'], 1)
            store.record('RECEIVED', data(), AT.isoformat(), 'run', 'conn')
            store.close()
            text = raw.read_text()
            self.assertNotIn('FIXTURE_SECRET', text)
            self.assertNotIn('private', text)
            self.assertEqual(len(text.splitlines()), 2)
            self.assertEqual(len(list(Path(temp).glob('*.partial-*'))), 1)

    def test_interior_corruption_fails_closed(self):
        with TemporaryDirectory() as temp:
            raw = Path(temp) / 'websocket_raw.jsonl'
            raw.write_text('bad\n{}\n')
            with self.assertRaises(DurabilityError): StockPilotStore(temp, DAY)

    def test_no_price_scaling_no_bidask_and_no_wrong_date_price_coverage(self):
        with TemporaryDirectory() as temp:
            store = StockPilotStore(temp, DAY)
            store.references['data'] = {'FPT': {'refPrice': 48500, 'floor': 45000, 'ceiling': 52000}}
            store.record('RECEIVED', data('quote', bids=[['48500', '10']]), AT.isoformat(), 'r', 'c')
            self.assertFalse(store.audit_prices()['FPT']['positive_current_day_trade_observed'])
            store.record('RECEIVED', data(p='48.5'), AT.isoformat(), 'r', 'c')
            audit = store.audit_prices()['FPT']
            self.assertEqual(audit['raw_trade_price'], '48.5')
            self.assertFalse(audit['raw_trade_within_rest_limits'])
            self.assertEqual(audit['price_state'], 'UNKNOWN')
            store.record('RECEIVED', data(t='2026/11/18 09:30:00'), AT.isoformat(), 'r', 'c')
            self.assertFalse(store.audit_prices()['FPT']['positive_current_day_trade_observed'])
            store.close()

    def test_config_rejects_scope_or_path_expansion(self):
        with TemporaryDirectory() as temp:
            original = json.loads((ROOT / 'configs/stock_pilot_websocket.json').read_text())
            path = Path(temp) / 'config.json'
            for changed in ({'symbols': list(SYMBOLS) + ['ACB']}, {'data_dir': 'data/intraday'}, {'websocket_url': 'ws://localhost'}):
                path.write_text(json.dumps({**original, **changed}))
                with self.assertRaises(ValueError): load_stock_config(ROOT, path)

    def test_non_finite_values_are_safe_json_and_keys_are_redacted(self):
        value = sanitize({'access_token': 'secret', 'p': float('nan'), 'note': 'Bearer secret'})
        json.dumps(value, allow_nan=False)
        self.assertEqual(value['access_token'], '[REDACTED]')
        self.assertNotIn('secret', value['note'])
