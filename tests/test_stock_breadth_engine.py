"""Synthetic abnormal events live only in tests, never in production stock journals."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import json
import unittest

from src.intraday.stock_breadth_protocol import (SYMBOLS, InvalidTrade, parse_trade, references, timestamp)
from src.intraday.stock_breadth_engine import StockBreadthEngine

DAY = '2026-11-19'


def reference_document(available='08:59:00'):
    return {'session_date': DAY, 'source': 'SSI_REST_MASTERDATA',
            'received_at': f'{DAY}T{available}+07:00',
            'data': {s: {'symbol': s, 'board': 'HOSE', 'tradingDate': '2026/11/19',
                         'refPrice': 10000, 'floor': 9000, 'ceiling': 11000} for s in SYMBOLS}}


def envelope(price='10000', symbol='FPT', volume='100', quantity='100', source='09:15:00',
             received='09:15:01', raw_id='one'):
    return {'direction': 'RECEIVED', 'received_at': f'{DAY}T{received}+07:00', 'raw_id': raw_id,
            'frame': {'topic': f'trade.{symbol}@tick', 'data': {'s': symbol, 'p': price, 'q': quantity,
                      'v': volume, 't': f'2026/11/19 {source}'}}}


def trade(**kwargs):
    return parse_trade(envelope(**kwargs), DAY, 10)


class StockBreadthProtocolTests(unittest.TestCase):
    def test_decimal_mapping_nested_json_and_source_timezone(self):
        raw = envelope(price='10000.01', source='09:15:00.123')
        raw['frame']['data'] = json.dumps(raw['frame']['data'])
        event = parse_trade(raw, DAY, 42)
        self.assertEqual(event.price, Decimal('10000.01'))
        self.assertEqual(event.source_at.microsecond, 123000)
        self.assertEqual(event.source_at.utcoffset().total_seconds(), 7 * 3600)
        self.assertEqual(event.raw_line, 42)
        raw['frame']['data'] = json.loads(raw['frame']['data'])
        raw['frame']['data']['t'] = '2026-11-19T02:15:00.123+00:00'
        self.assertEqual(parse_trade(raw, DAY).source_at, event.source_at)

    def test_reject_bad_prices_volumes_and_timestamps(self):
        for field, value in [('p', 'NaN'), ('p', 'Infinity'), ('p', 0), ('p', True), ('p', 10.5),
                             ('p', '-1'), ('q', '0'), ('q', '1.5'), ('v', '99'), ('v', '-100'),
                             ('t', '2026/11/19'), ('t', '2026/11/18 09:15:00'),
                             ('t', '2026/11/19 09:16:00')]:
            with self.subTest(field=field, value=value):
                raw = envelope()
                raw['frame']['data'][field] = value
                with self.assertRaises(InvalidTrade):
                    parse_trade(raw, DAY)

    def test_reject_bad_envelopes_and_symbol_mismatch(self):
        bad = []
        for key, value in [('received_at', f'{DAY}T09:15:01'), ('raw_id', ''), ('direction', 'INVALID'), ('frame', [])]:
            raw = envelope()
            raw[key] = value
            bad.append(raw)
        raw = envelope()
        raw['frame']['data']['s'] = 'HPG'
        bad.append(raw)
        raw = envelope()
        raw['frame']['data'] = '{broken'
        bad.append(raw)
        raw = envelope()
        raw['frame']['topic'] = 'trade.FPT@1m'
        bad.append(raw)
        for raw in bad:
            with self.assertRaises(InvalidTrade):
                parse_trade(raw, DAY)

    def test_quote_control_other_symbol_and_index_do_not_supply_price(self):
        for topic in ('quote.FPT', 'market.FPT', 'trade.VIC', 'trade.index.VNINDEX', ''):
            raw = envelope()
            raw['frame']['topic'] = topic
            self.assertIsNone(parse_trade(raw, DAY))
        raw = envelope()
        raw['direction'] = 'SENT'
        self.assertIsNone(parse_trade(raw, DAY))

    def test_reference_identity_limits_and_missing_symbol(self):
        for field, value in [('tradingDate', '2026/11/18'), ('board', 'HNX'), ('symbol', 'HPG'),
                             ('refPrice', 0), ('floor', 10500), ('ceiling', 'NaN')]:
            doc = reference_document()
            doc['data']['FPT'][field] = value
            _, valid, errors = references(doc, DAY)
            self.assertNotIn('FPT', valid)
            self.assertIn('FPT', errors)
        doc = reference_document()
        del doc['data']['FPT']
        self.assertNotIn('FPT', references(doc, DAY)[1])
        doc['session_date'] = '2026-11-18'
        with self.assertRaises(InvalidTrade):
            references(doc, DAY)


class StockBreadthEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = StockBreadthEngine(DAY, reference_document())

    def test_initial_unknown_and_all_classification_transitions(self):
        self.assertEqual(self.engine.counts['UNKNOWN'], 5)
        for i, price in enumerate(('10100', '9900', '10000', '10100'), start=1):
            for symbol in SYMBOLS:
                self.engine.apply(trade(price=price, symbol=symbol, volume=str(100 * i), raw_id=f'{symbol}-{i}'))
            expected = 'ADVANCING' if price == '10100' else 'DECLINING' if price == '9900' else 'UNCHANGED'
            self.assertEqual(self.engine.counts[expected], 5)
            self.engine.verify()
            self.assertEqual(self.engine.counts, self.engine.recompute())
        self.assertEqual(self.engine.snapshot(timestamp(f'{DAY}T09:16:00+07:00'))['net_breadth'], 5)

    def test_reference_availability_and_missing_reference_keep_unknown(self):
        engine = StockBreadthEngine(DAY, reference_document('09:16:00'))
        engine.apply(trade(price='10100'))
        before = engine.snapshot(timestamp(f'{DAY}T09:15:30+07:00'))
        self.assertEqual(before['UNKNOWN'], 5)
        self.assertIsNone(before['stocks']['FPT']['ref_price_vnd'])
        engine.advance(timestamp(f'{DAY}T09:16:00+07:00'))
        self.assertEqual(engine.states['FPT'], 'ADVANCING')
        self.assertEqual(engine.counts['UNKNOWN'], 4)
        doc = reference_document()
        del doc['data']['FPT']
        engine = StockBreadthEngine(DAY, doc)
        engine.apply(trade())
        self.assertEqual(engine.states['FPT'], 'UNKNOWN')

    def test_same_price_and_timestamp_with_new_volume_are_distinct_events(self):
        self.engine.apply(trade())
        result = self.engine.apply(trade(volume='200', raw_id='two'))
        self.assertEqual(result, 'APPLIED')
        self.assertEqual(self.engine.latest['FPT'].volume, 200)
        self.assertEqual(len(self.engine.seen), 2)

    def test_local_duplicate_is_idempotent_across_restart(self):
        event = trade(price='10100')
        self.engine.apply(event)
        engine = StockBreadthEngine.restore(json.loads(json.dumps(self.engine.dump())))
        self.assertEqual(engine.apply(event), 'DUPLICATE_LOCAL')
        self.assertEqual(engine.counts['ADVANCING'], 1)
        self.assertEqual(engine.counts['UNKNOWN'], 4)
        self.assertEqual(engine.latest['FPT'], event)

    def test_identical_source_update_new_local_id_is_retained_without_price_change(self):
        self.engine.apply(trade())
        result = self.engine.apply(trade(raw_id='two'))
        self.assertEqual(result, 'REDUNDANT_SOURCE_UPDATE')
        self.assertEqual(len(self.engine.seen), 2)
        self.assertEqual(self.engine.counts['UNCHANGED'], 1)

    def test_late_and_equal_timestamp_lower_volume_never_rollback_price(self):
        self.engine.apply(trade(price='10100', volume='200', quantity='200', source='09:15:10', received='09:15:11'))
        result = self.engine.apply(trade(price='9900', source='09:15:00', received='09:15:12', raw_id='late'))
        self.assertEqual(result, 'LATE_IGNORED')
        result = self.engine.apply(trade(price='9900', source='09:15:10', received='09:15:13', raw_id='late2'))
        self.assertEqual(result, 'LATE_IGNORED')
        self.assertEqual(self.engine.states['FPT'], 'ADVANCING')

    def test_ambiguous_correction_and_volume_reset_latch_unknown(self):
        for event in [trade(price='9900', raw_id='conflict'),
                      trade(volume='100', source='09:15:02', received='09:15:03', raw_id='reset')]:
            with self.subTest(event=event):
                engine = StockBreadthEngine(DAY, reference_document())
                engine.apply(trade(price='10100', volume='200', quantity='200') if event.raw_id == 'reset'
                             else trade(price='10100'))
                engine.apply(event)
                self.assertEqual(engine.states['FPT'], 'UNKNOWN')
                self.assertIsNotNone(engine.blocked['FPT'])
                engine.apply(trade(volume='300', source='09:15:04', received='09:15:05', raw_id='later'))
                self.assertEqual(engine.states['FPT'], 'UNKNOWN')

    def test_raw_id_conflict_is_not_silently_deduplicated(self):
        self.engine.apply(trade(price='10100'))
        self.assertEqual(self.engine.apply(trade(price='9900')), 'RAW_ID_CONFLICT')
        self.assertEqual(self.engine.states['FPT'], 'UNKNOWN')

    def test_invalid_price_does_not_replace_last_good_price(self):
        self.engine.apply(trade(price='10100'))
        result = self.engine.apply(trade(price='50000', volume='200', raw_id='invalid'))
        self.assertEqual(result, 'INVALID_PRICE_LIMITS')
        self.assertEqual(self.engine.states['FPT'], 'ADVANCING')
        self.assertEqual(self.engine.latest['FPT'].price, 10100)

    def test_gap_is_visible_and_latest_observed_price_is_classified(self):
        self.engine.apply(trade())
        self.assertEqual(self.engine.apply(trade(price='10100', volume='300', raw_id='gap')),
                         'APPLIED_WITH_VOLUME_GAP')
        self.assertEqual(self.engine.states['FPT'], 'ADVANCING')

    def test_restart_rejects_corrupt_counters_and_wrong_reference_activation(self):
        self.engine.apply(trade())
        for key, value in [('counts', {'UNKNOWN': 5, 'UNCHANGED': 1}), ('references_active', False), ('version', 999)]:
            data = deepcopy(self.engine.dump())
            data[key] = value
            with self.assertRaises((AssertionError, ValueError)):
                StockBreadthEngine.restore(data)

    def test_clock_cannot_regress(self):
        self.engine.apply(trade())
        with self.assertRaises(ValueError):
            self.engine.snapshot(timestamp(f'{DAY}T09:14:00+07:00'))
