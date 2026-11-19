"""Audit checks must detect omitted/duplicated trades and candle differences."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.audit_stock_pilot_session import audit_trades, compare_candles, write_json


class StockPilotAuditTests(unittest.TestCase):
    def audit(self, volumes, quantities=None):
        quantities = quantities or [100] * len(volumes)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'raw.jsonl'
            events = [{'received_at': f'2026-11-19T09:15:{i:02d}+07:00',
                       'direction': 'RECEIVED', 'raw_id': str(i),
                       'frame': {'topic': 'trade.FPT', 'data': {'s': 'FPT',
                                 't': f'2026/11/19 09:15:{i:02d}', 'p': '45700',
                                 'q': str(q), 'v': str(v)}}} for i, (v, q) in enumerate(zip(volumes, quantities))]
            path.write_text(''.join(json.dumps(e) + '\n' for e in events), encoding='utf-8')
            return audit_trades(path, '2026-11-19')

    def test_complete_chain_and_missing_opening_or_middle_trade(self):
        self.assertTrue(self.audit([100, 200, 300])['stocks']['FPT']['volume_continuity_pass'])
        for volumes in ([200, 300], [100, 300]):
            with self.subTest(volumes=volumes):
                a = self.audit(volumes)['stocks']['FPT']
                self.assertFalse(a['volume_continuity_pass'])
                self.assertEqual(a['volume_discontinuities'], 1)

    def test_duplicate_and_volume_reset_are_not_passed(self):
        for volumes in ([100, 100, 200], [100, 0, 100]):
            self.assertFalse(self.audit(volumes)['stocks']['FPT']['volume_continuity_pass'])

    def test_rest_detects_missing_tail_and_different_minute(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            row = {'symbol': 'FPT', 'tradingDate': '2026/11/19 09:15:00',
                   'open': '45700', 'high': '45700', 'low': '45700', 'close': '45700', 'volume': '300'}
            path = directory / 'FPT_1m_complete.json'
            def compare(audit, candle):
                write_json(path, {'session_date': '2026-11-19', 'symbol': 'FPT', 'data': [candle]})
                compare_candles(audit, '2026-11-19', directory)
                return audit['stocks']['FPT']['rest_comparison']
            good = compare(self.audit([100, 200, 300]), row)
            self.assertEqual(good['status'], 'AGGREGATES_MATCH')
            self.assertEqual(good['minute_comparison_status'], 'MATCH')
            close_difference = compare(self.audit([100, 200, 300]), dict(row, close='45800'))
            self.assertEqual(close_difference['minute_field_mismatches']['close'], 1)
            self.assertEqual(close_difference['minute_field_mismatches']['volume'], 0)
            short = compare(self.audit([100, 200]), row)
            self.assertEqual(short['status'], 'AGGREGATE_MISMATCH')
            moved = compare(self.audit([100, 200, 300]), dict(row, tradingDate='2026/11/19 09:16:00'))
            self.assertEqual(moved['status'], 'AGGREGATES_MATCH')
            self.assertEqual(moved['minute_comparison_status'], 'MISMATCH')


if __name__ == '__main__':
    unittest.main()
