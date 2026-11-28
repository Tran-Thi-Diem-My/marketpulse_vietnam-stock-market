"""Read-only candidate selection, UNKNOWN tails and causal preview payloads."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import pandas as pd

from tests.test_daily_ohlcv_sync import fixture
from src.eod_sync.core import atomic_json, digest
from src.eod_sync.pipeline import validate_and_build
from src.eod_active import active_base
from src.eod_preview import preview_source, preview_metadata, candidate_preview
from src.stock_technical import stock_history, stock_catalog
from src.react_dashboard_data import eod_payload


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.root = Path(cls.temp.name).resolve()
        cls.run_folder, cls.day = fixture(cls.root)
        profile = cls.root / 'data/processed/stock_universe.csv'
        frame = pd.read_csv(profile); frame['symbolNameVi'] = frame.symbol
        frame.to_csv(profile, index=False)
        for kind in ['ohlcv', 'summary']:
            atomic_json(cls.run_folder / f'raw/{kind}/HOSE0_page1.json', {'params': {'symbol': 'HOSE0'}, 'response': {'code': 204}})
        result = validate_and_build(cls.root, cls.run_folder)
        cls.base = cls.root / result['candidate']
        # Materialize the already-confirmed fixture's derived views, excluding the preview date.
        for name in ['market_eod_dashboard.csv', 'market_stock_daily.csv']:
            frame = pd.read_csv(cls.base / 'processed' / name)
            frame[frame.tradingDate.lt(cls.day)].to_csv(cls.root / 'data/processed' / name, index=False)
        cls.confirmed = pd.read_csv(cls.root / 'data/processed/market_ohlcv_full.csv').tradingDate.max()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_opt_in_is_pinned_and_never_changes_confirmed_pointer(self):
        original = self.root / 'data/processed/market_ohlcv_full.csv'
        before = digest(original)
        self.assertEqual(active_base(self.root), self.root / 'data')
        with preview_source(self.root, True):
            self.assertEqual(active_base(self.root), self.base)
        self.assertEqual(active_base(self.root), self.root / 'data')
        self.assertEqual(digest(original), before)
        self.assertFalse((self.root / 'data/eod_sync/active.json').exists())

    def test_context_resets_after_exception(self):
        with self.assertRaises(RuntimeError):
            with preview_source(self.root, True): raise RuntimeError('failed request')
        self.assertEqual(active_base(self.root), self.root / 'data')

    def test_unknown_stocks_have_null_prices_and_correct_denominator(self):
        with preview_source(self.root, True):
            meta = preview_metadata(self.root, 'HOSE', self.day)
        self.assertEqual((meta['eligibleStocks'], meta['validPriceStocks'], meta['unknownStockCount']), (3, 2, 1))
        self.assertEqual(meta['unknownStocks'][0]['symbol'], 'HOSE0')
        self.assertIsNone(meta['unknownStocks'][0]['price'])
        self.assertEqual(meta['unknownStocks'][0]['state'], 'UNKNOWN')

    def test_valid_prices_visible_and_default_view_stays_confirmed(self):
        with preview_source(self.root, True):
            payload = eod_payload(self.root, 'HOSE')
        self.assertEqual(payload['lastUpdated'], self.day)
        self.assertTrue(payload['metadata']['isPreview'])
        self.assertEqual(payload['marketStatus']['regime'], 'Unclassified')
        self.assertEqual(payload['marketStatus']['tradingDate'], self.confirmed)
        self.assertEqual(payload['marketStatus']['confirmationStatus'], 'CONFIRMED')
        self.assertEqual(len(payload['stocks']), 2)
        self.assertNotIn('HOSE0', [r['symbol'] for r in payload['stocks']])
        self.assertTrue(all(row['date'] <= self.day for row in payload['charts']['indexVsBreadth']))
        self.assertEqual(eod_payload(self.root, 'HOSE')['lastUpdated'], self.confirmed)

    def test_missing_latest_candle_is_unknown_without_forward_fill(self):
        with preview_source(self.root, True):
            history = stock_history(self.root, 'HOSE', 'HOSE0')
            prior = stock_history(self.root, 'HOSE', 'HOSE0', self.confirmed)
        tail = history['bars'][-1]
        self.assertEqual(tail['date'], self.day)
        self.assertEqual(tail['reason'], 'UNKNOWN')
        self.assertFalse(tail['valid'])
        for field in ['open', 'close', 'high', 'low', 'volume', 'ma20', 'rsi14']:
            self.assertIsNone(tail[field])
        self.assertEqual(prior['bars'], history['bars'][:-1])
        self.assertEqual(stock_history(self.root, 'HOSE', 'HOSE0')['metadata']['lastDate'], self.confirmed)

    def test_stock_with_no_observations_can_still_be_unknown_in_catalog_and_chart(self):
        with preview_source(self.root, True), patch('src.stock_technical.load_prices', return_value=pd.DataFrame(columns=['board', 'symbol', 'tradingDate', 'open', 'high', 'low', 'close', 'volume'])):
            catalog = stock_catalog(self.root)
            history = stock_history(self.root, 'HOSE', 'HOSE0')
        self.assertIn('HOSE0', [row['symbol'] for row in catalog['items']])
        self.assertEqual(history['bars'][-1]['reason'], 'UNKNOWN')
        self.assertEqual(history['metadata']['sessions'], 0)

    def test_cutoff_has_no_future_prices_or_unknown_rows(self):
        with preview_source(self.root, True):
            payload = eod_payload(self.root, 'HOSE', self.confirmed)
            meta = preview_metadata(self.root, 'HOSE', self.confirmed)
        self.assertEqual(payload['lastUpdated'], self.confirmed)
        self.assertEqual(meta['unknownStocks'], [])
        self.assertTrue(all(row['date'] <= self.confirmed for row in payload['methodology']['history']))

    def test_unfinished_candidates_are_skipped_and_no_candidate_fails_closed(self):
        unfinished = self.root / 'data/eod_sync/candidates/new_unfinished'
        unfinished.mkdir(exist_ok=True)
        self.assertEqual(candidate_preview(self.root).base, self.base)
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError): candidate_preview(folder)

    def test_requested_session_survives_a_newer_single_day_candidate(self):
        import os
        newer = self.root / 'data/eod_sync/candidates/newer_one_day'
        run = self.root / 'data/eod_sync/runs/newer_one_day'
        newer.mkdir(exist_ok=True)
        run.mkdir(exist_ok=True)
        try:
            (newer / 'processed').mkdir(exist_ok=True)
            shutil.copyfile(self.base / 'processed/market_eod_dashboard.csv', newer / 'processed/market_eod_dashboard.csv')
            manifest = json.loads((self.base / 'manifest.json').read_text(encoding='utf-8'))
            manifest['input_run'] = run.relative_to(self.root).as_posix()
            atomic_json(newer / 'manifest.json', manifest)
            pd.DataFrame([{'tradingDate': '2099-01-05'}]).to_csv(run / 'stock_day_audit.csv', index=False)
            os.utime(newer / 'manifest.json', ns=(2_000_000_000_000_000_000, 2_000_000_000_000_000_000))
            self.assertEqual(candidate_preview(self.root).base, newer)
            context = candidate_preview(self.root, self.day)
            self.assertEqual(context.base, self.base)
            self.assertIn('2099-01-05', context.available_dates)
            with preview_source(self.root, True, self.day):
                payload = eod_payload(self.root, 'HOSE', self.day)
                self.assertEqual(payload['lastUpdated'], self.day)
                self.assertEqual(payload['metadata']['validPriceStocks'], 2)
                self.assertIn('2099-01-05', payload['metadata']['availableDates'])
        finally:
            shutil.rmtree(newer)
            shutil.rmtree(run)

    def test_unavailable_requested_preview_date_fails_closed(self):
        with self.assertRaises(ValueError):
            candidate_preview(self.root, '2099-01-05')


if __name__ == '__main__': unittest.main()
