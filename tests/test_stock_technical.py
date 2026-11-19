"""Indicator arithmetic, causal history, gaps, duplicate conflicts and weekly OHLCV."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from src.stock_technical import stock_catalog, stock_history, with_indicators


def bars(closes):
    return [{'date': d.strftime('%Y-%m-%d'), 'valid': True, 'reason': None,
             'open': c, 'high': c + 1, 'low': c - 1, 'close': c, 'volume': 100.0}
            for d, c in zip(pd.bdate_range('2026-01-01', periods=len(closes)), closes)]


class IndicatorTests(unittest.TestCase):
    def test_seeded_macd_sma_and_warmup_have_known_ramp_values(self):
        result = with_indicators(bars([100.0 + i for i in range(250)]))
        self.assertIsNone(result[18]['ma20'])
        self.assertEqual(result[19]['ma20'], 109.5)
        self.assertIsNone(result[198]['ma200'])
        self.assertEqual(result[199]['ma200'], 199.5)
        self.assertIsNone(result[24]['macd'])
        self.assertAlmostEqual(result[25]['macd'], 7)
        self.assertIsNone(result[32]['macdSignal'])
        self.assertAlmostEqual(result[33]['macdSignal'], 7)
        self.assertAlmostEqual(result[33]['macdHistogram'], 0)
        self.assertEqual(result[14]['rsi14'], 100)

    def test_wilder_rsi_reference_example_flat_and_downward(self):
        prices = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
                  45.89, 46.03, 45.61, 46.28, 46.28]
        self.assertAlmostEqual(with_indicators(bars(prices))[-1]['rsi14'], 70.46413502109705)
        self.assertEqual(with_indicators(bars([100.] * 20))[-1]['rsi14'], 50)
        self.assertEqual(with_indicators(bars([100. - i for i in range(20)]))[-1]['rsi14'], 0)

    def test_bollinger_population_sd_and_atr(self):
        result = with_indicators(bars([100.] * 30))
        self.assertEqual(result[-1]['bbUpper'], 100)
        self.assertEqual(result[-1]['bbLower'], 100)
        self.assertEqual(result[13]['atr14'], 2)
        self.assertEqual(result[19]['volumeMa20'], 100)

    def test_prefix_unchanged_by_future_prices_and_gaps_restart_warmup(self):
        raw = bars([100. + i for i in range(100)])
        full = with_indicators(raw)
        self.assertEqual(with_indicators(raw[:60]), full[:60])
        raw[50] = {**raw[50], 'valid': False, 'open': None, 'high': None, 'low': None, 'close': None, 'volume': None}
        reset = with_indicators(raw)
        self.assertIsNone(reset[50]['ma20'])
        self.assertIsNone(reset[69]['ma20'])
        self.assertIsNotNone(reset[70]['ma20'])
        self.assertIsNone(reset[64]['rsi14'])
        self.assertIsNotNone(reset[65]['rsi14'])


class HistoryTests(unittest.TestCase):
    def fixture(self, root, rows):
        path = Path(root) / 'data/processed/market_ohlcv_full.csv'
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(path, index=False)
        return path

    def row(self, day, symbol='FPT', **values):
        return {'board': 'HOSE', 'symbol': symbol, 'tradingDate': day,
                'open': 100, 'high': 110, 'low': 90, 'close': 105, 'volume': 1000, **values}

    def test_date_cutoff_catalog_and_weekly_never_use_future(self):
        with TemporaryDirectory() as tmp:
            source = self.fixture(tmp, [self.row('2026-11-16'), self.row('2026-11-17', close=109)])
            before = source.read_bytes()
            payload = stock_history(tmp, 'HOSE', 'FPT', '2026-11-16', '1w')
            self.assertEqual(payload['bars'][0]['close'], 105)
            self.assertEqual(payload['bars'][0]['volume'], 1000)
            self.assertTrue(payload['bars'][0]['partial'])
            self.assertEqual(stock_catalog(tmp, '2026-11-16')['items'][0]['sessions'], 1)
            both = stock_history(tmp, 'HOSE', 'FPT', timeframe='1w')['bars'][0]
            self.assertEqual(both['close'], 109)
            self.assertEqual(both['volume'], 2000)
            self.assertEqual(source.read_bytes(), before)

    def test_missing_session_is_null_and_not_filled_with_previous_close(self):
        with TemporaryDirectory() as tmp:
            self.fixture(tmp, [self.row('2026-11-16'), self.row('2026-11-18'), self.row('2026-11-17', 'HPG')])
            payload = stock_history(tmp, 'HOSE', 'FPT')
            self.assertEqual(payload['metadata']['missingSessions'], 1)
            gap = payload['bars'][1]
            self.assertFalse(gap['valid'])
            self.assertIsNone(gap['close'])
            self.assertIsNone(gap['volume'])

    def test_conflicting_duplicate_and_invalid_ohlc_are_not_drawable(self):
        with TemporaryDirectory() as tmp:
            self.fixture(tmp, [self.row('2026-11-16'), self.row('2026-11-16', close=106),
                               self.row('2026-11-17', high=99)])
            result = stock_history(tmp, 'HOSE', 'FPT')
            self.assertEqual(result['metadata']['invalidCandles'], 2)
            self.assertEqual(result['metadata']['duplicateCopies'], 1)
            self.assertTrue(all(not b['valid'] and b['close'] is None for b in result['bars']))

    def test_missing_stock_invalid_selection_and_short_history_are_explicit(self):
        with TemporaryDirectory() as tmp:
            self.fixture(tmp, [self.row('2026-11-16')])
            self.assertEqual(stock_history(tmp, 'HOSE', 'HPG')['bars'], [])
            self.assertEqual(stock_history(tmp, 'HOSE', 'FPT', '2020-01-01')['bars'], [])
            self.assertIsNone(stock_history(tmp, 'HOSE', 'FPT')['bars'][0]['ma20'])
            for board, symbol, day in [('ALL', 'FPT', None), ('HOSE', '../FPT', None), ('HOSE', 'FPT', '2026-02-31')]:
                with self.assertRaises(ValueError):
                    stock_history(tmp, board, symbol, day)


if __name__ == '__main__':
    unittest.main()
