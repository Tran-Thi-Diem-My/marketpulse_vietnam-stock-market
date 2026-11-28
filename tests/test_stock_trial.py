"""20/50-stock scope, causal live state, restart, subscription and legacy isolation."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from src.intraday.protocol import VN
from src.intraday.stock_breadth_engine import StockBreadthEngine
from src.intraday.stock_breadth_protocol import parse_trade, validate_symbols, SYMBOLS as PILOT_SYMBOLS
from src.intraday.stock_trial import StockTrialCollector, StockTrialStore, load_trial_config
from tests.test_stock_breadth_engine import DAY, envelope, reference_document
from tests.test_stock_pilot_collector import FakeSocket

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'configs/stock_breadth_trial.json').read_text(encoding='utf-8'))
SYMBOLS20 = tuple(CONFIG['symbols'])


def refs(symbols=SYMBOLS20, available='08:59:00'):
    doc = reference_document(available)
    row = doc['data']['FPT']
    doc['data'] = {s: {**row, 'symbol': s} for s in symbols}
    return doc


class StockTrialTests(unittest.TestCase):
    def test_twenty_and_fifty_states_counters_and_restore(self):
        for symbols in (SYMBOLS20, SYMBOLS20 + tuple(f'X{i:02d}' for i in range(30))):
            engine = StockBreadthEngine(DAY, refs(symbols), symbols)
            for i, symbol in enumerate(symbols):
                price = '10100' if i % 3 == 0 else '9900' if i % 3 == 1 else '10000'
                engine.apply(parse_trade(envelope(price=price, symbol=symbol, raw_id=symbol), DAY, i + 1, symbols))
            snapshot = engine.snapshot(datetime(2026, 11, 19, 9, 16, tzinfo=VN))
            self.assertEqual(snapshot['N'], len(symbols))
            self.assertEqual(snapshot['A'] + snapshot['D'] + snapshot['U'], len(symbols))
            self.assertEqual(snapshot['UNKNOWN'], 0)
            self.assertEqual(engine.counts, engine.recompute())
            restored = StockBreadthEngine.restore(json.loads(json.dumps(engine.dump())))
            self.assertEqual(restored.snapshot(engine.clock), snapshot)

    def test_scope_rejects_wildcard_duplicates_and_more_than_fifty(self):
        for symbols in (SYMBOLS20 + ('FPT',), ('*',) + SYMBOLS20[1:], SYMBOLS20[:19],
                        SYMBOLS20 + tuple(f'X{i:02d}' for i in range(31))):
            with self.assertRaises(ValueError):
                validate_symbols(symbols)
        self.assertIsNone(parse_trade(envelope(symbol='ACB'), DAY))
        self.assertEqual(parse_trade(envelope(symbol='ACB'), DAY, symbols=SYMBOLS20).symbol, 'ACB')

    def test_legacy_checkpoint_without_universe_still_restores_as_five(self):
        engine = StockBreadthEngine(DAY, reference_document())
        data = engine.dump()
        del data['symbols']
        self.assertEqual(len(StockBreadthEngine.restore(data).symbols), 5)

    def test_new_references_classify_observed_price_only_when_received(self):
        empty = refs()
        empty['data'] = {}
        engine = StockBreadthEngine(DAY, empty, SYMBOLS20)
        event = parse_trade(envelope(symbol='ACB', price='10100'), DAY, symbols=SYMBOLS20)
        engine.apply(event)
        self.assertEqual(engine.states['ACB'], 'UNKNOWN')
        engine.set_references(refs(available='09:15:30'))
        self.assertEqual(engine.states['ACB'], 'ADVANCING')
        self.assertEqual(engine.counts['UNKNOWN'], 19)
        with self.assertRaises(ValueError):
            engine.set_references(refs(available='09:15:00'))

    def test_live_store_restart_rebuilds_identical_minutes_and_breadth(self):
        with TemporaryDirectory() as tmp:
            current = [datetime(2026, 11, 19, 9, 14, tzinfo=VN)]
            store = StockTrialStore(tmp, DAY, symbols=SYMBOLS20, clock=lambda: current[0])
            doc = refs()
            store.references = doc
            store.save('references_history/fixture.json', doc)
            store.checkpoint()
            for i, symbol in enumerate(SYMBOLS20):
                raw = envelope(symbol=symbol, price='10100' if i < 10 else '9900')
                store.record('RECEIVED', raw['frame'], raw['received_at'], 'fixture', 'conn')
            current[0] = datetime(2026, 11, 19, 9, 17, tzinfo=VN)
            report = store.checkpoint()
            final, minutes = store.engine.snapshot(current[0]), deepcopy(store.minute_snapshots)
            self.assertEqual(report['requested_topic_count'], 60)
            self.assertEqual(report['breadth_counts'], {'N': 20, 'A': 10, 'D': 10, 'U': 0, 'UNKNOWN': 0})
            self.assertFalse(report['breadth_publishable'])
            store.close()
            raw_before = (Path(tmp) / 'websocket_raw.jsonl').read_bytes()
            resumed = StockTrialStore(tmp, DAY, symbols=SYMBOLS20, clock=lambda: current[0])
            try:
                resumed.checkpoint()
                self.assertEqual(resumed.engine.snapshot(current[0]), final)
                self.assertEqual(resumed.minute_snapshots, minutes)
                self.assertEqual((Path(tmp) / 'websocket_raw.jsonl').read_bytes(), raw_before)
            finally:
                resumed.close()

    def test_reference_after_trade_does_not_rewrite_previous_minute(self):
        with TemporaryDirectory() as tmp:
            current = [datetime(2026, 11, 19, 9, 14, tzinfo=VN)]
            store = StockTrialStore(tmp, DAY, symbols=SYMBOLS20, clock=lambda: current[0])
            store.checkpoint()
            row = envelope(symbol='ACB', price='10100', received='09:15:01')
            store.record('RECEIVED', row['frame'], row['received_at'], 'r', 'c')
            store.references = refs(available='09:15:30')
            current[0] = datetime(2026, 11, 19, 9, 16, 1, tzinfo=VN)
            store.checkpoint()
            by_minute = {s['as_of'][11:16]: s for s in store.minute_snapshots}
            self.assertEqual(by_minute['09:15']['UNKNOWN'], 20)
            self.assertEqual(by_minute['09:16']['A'], 1)
            self.assertEqual(by_minute['09:16']['UNKNOWN'], 19)
            store.close()

    def test_future_preparation_keeps_all_unknown_and_no_fake_trade(self):
        with TemporaryDirectory() as tmp:
            store = StockTrialStore(tmp, '2026-11-20', symbols=SYMBOLS20,
                                    clock=lambda: datetime(2026, 11, 19, 18, 0, tzinfo=VN))
            report = store.checkpoint()
            self.assertEqual(report['state'], 'PREPARED_NOT_STARTED')
            self.assertEqual(report['unknown_price_state_count'], 20)
            self.assertEqual(report['message_counts']['trade'], 0)
            self.assertEqual(store.raw_path.read_bytes(), b'')
            self.assertEqual(store.minute_snapshots, [])
            store.close()

    def test_restart_preserves_idle_minutes_before_first_frame(self):
        with TemporaryDirectory() as tmp:
            current = [datetime(2026, 11, 19, 8, 55, 5, tzinfo=VN)]
            store = StockTrialStore(tmp, DAY, symbols=SYMBOLS20, clock=lambda: current[0])
            run = {'run_id': 'fixture', 'started_at': current[0].isoformat(),
                   'checkpoint_at': current[0].isoformat(), 'ended_at': None, 'connections': [], 'errors': []}
            store.checkpoint(run)
            raw = envelope(symbol='ACB', price='10100', source='09:01:00', received='09:01:03')
            store.record('RECEIVED', raw['frame'], raw['received_at'], 'r', 'c')
            current[0] = datetime(2026, 11, 19, 9, 2, 1, tzinfo=VN)
            store.checkpoint()
            expected = deepcopy(store.minute_snapshots)
            store.close()
            resumed = StockTrialStore(tmp, DAY, symbols=SYMBOLS20, clock=lambda: current[0])
            try:
                resumed.checkpoint()
                self.assertEqual(resumed.minute_snapshots, expected)
                self.assertEqual(expected[0]['as_of'][11:16], '08:56')
                self.assertEqual(expected[0]['UNKNOWN'], 20)
            finally:
                resumed.close()

    def test_live_store_rejects_bad_prices_without_inventing_state(self):
        with TemporaryDirectory() as tmp:
            at = datetime(2026, 11, 19, 9, 16, tzinfo=VN)
            store = StockTrialStore(tmp, DAY, symbols=SYMBOLS20, clock=lambda: at)
            bad = envelope(symbol='ACB', price='NaN')
            store.record('RECEIVED', bad['frame'], bad['received_at'], 'r', 'c')
            report = store.checkpoint()
            self.assertEqual(report['unknown_price_state_count'], 20)
            self.assertEqual(report['breadth_engine_stats']['invalid_or_anomalous'], 1)
            store.close()

    def test_config_rejects_unsafe_path_or_unapproved_scope(self):
        for key, value in [('data_dir', 'data/intraday'), ('symbols', list(SYMBOLS20) + ['VJC']),
                           ('websocket_url', 'ws://localhost')]:
            cfg = {**CONFIG, key: value}
            with patch('src.intraday.stock_trial.read_json', return_value=cfg):
                with self.assertRaises(ValueError):
                    load_trial_config(ROOT)

    def test_all_eight_acceptance_criteria_are_required(self):
        universe = json.loads((ROOT / CONFIG['universe_file']).read_text(encoding='utf-8'))
        # Test the gate contract without requiring a private local collection journal.
        for index in range(8):
            with self.subTest(criterion=f'AC-{index + 1:02d}'):
                accepted = {'overall': 'PASS', 'symbols': list(PILOT_SYMBOLS),
                            'criteria': [{'id': f'AC-{i:02d}', 'status': 'PASS'} for i in range(1, 9)]}
                accepted['criteria'][index]['status'] = 'PARTIAL'
                with patch('src.intraday.stock_trial.read_json',
                           side_effect=[CONFIG.copy(), universe, accepted]) as reader:
                    with self.assertRaisesRegex(ValueError, 'all eight'):
                        load_trial_config(ROOT)
                    self.assertEqual(reader.call_count, 3)

    def test_sixty_topics_and_partial_subscription_reconnect(self):
        with TemporaryDirectory() as tmp:
            at = datetime(2026, 11, 19, 9, 30, tzinfo=VN)
            stop, sockets = threading.Event(), []
            config = {**CONFIG, 'data_dir': tmp, 'calendar_file': str(ROOT / CONFIG['calendar_file']),
                      'reconnect_delays_seconds': [.001]}
            topics = [f'{k}.{s}' + ('@tick' if k != 'market' else '')
                      for k in ('trade', 'market', 'quote') for s in SYMBOLS20]
            groups = [[{'method': 'SUBSCRIBE', 'status': 'ok'}, {'trading': '', 'data': ';'.join(topics[:-1])}],
                      [{'method': 'SUBSCRIBE', 'status': 'ok'}, {'trading': '', 'data': ';'.join(topics)},
                       envelope(symbol='ACB')['frame']]]
            def connect(*_, **__):
                sock = FakeSocket(groups[len(sockets)], stop)
                sockets.append(sock)
                return sock
            collector = StockTrialCollector(config, stop=stop, connect=connect, clock=lambda: at)
            def refresh(_):
                collector.store.references = refs(available='09:30:00')
            with patch.object(collector, 'token', return_value='FIXTURE_TOKEN'), \
                 patch.object(collector, 'fetch_references', side_effect=refresh):
                result = collector.run()
            self.assertEqual(result['exit_code'], 0)
            self.assertEqual(result['maximum_observed_confirmed_topic_count'], 60)
            self.assertEqual(collector.run_state['reconnect_count'], 1)
            for sock in sockets:
                subscribe = next(m for m in sock.sent if m.get('method') == 'SUBSCRIBE')
                self.assertEqual(subscribe['topics'], topics)
            report = json.loads(Path(result['report']).read_text(encoding='utf-8'))
            self.assertEqual(report['breadth_counts']['N'], 20)
            self.assertEqual(report['unknown_price_state_count'], 19)
            self.assertEqual(report['price_audit']['ACB']['price_state'], 'UNCHANGED')
            self.assertEqual(report['verified_price_unit_count'], 1)
