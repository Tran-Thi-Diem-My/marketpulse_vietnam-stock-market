"""Synthetic fixtures are isolated in temp directories; no fixtures enter real data."""
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import requests

from src.eod_active import active_base
from src.eod_sync.client import DailySSI
from src.eod_history import CachedSSI
from src.eod_sync.core import BOARDS, KEYS, VN, atomic_json, exclusive_lock, invalid_ohlcv, latest_expected, upsert
from src.eod_sync.pipeline import OHLC, SUMMARY, validate_pair, validate_and_build


def fixture(root):
    processed = root / 'data/processed'
    raw = root / 'data/raw'
    processed.mkdir(parents=True); raw.mkdir(parents=True)
    (root / 'configs').mkdir()
    atomic_json(root / 'configs/market_regime.json', {})
    dates = pd.bdate_range('2026-09-01', periods=31)
    symbols = [(board, board + str(n), ret) for board in BOARDS for n, ret in enumerate([2., -1., 3.])]
    prices, summaries, master, indices, levels = [], [], [], [], []
    for day in dates[:-1]:
        for board, symbol, ret in symbols:
            key = dict(board=board, symbol=symbol, tradingDate=str(day.date()))
            prices.append(dict(key, open=100., high=110., low=90., close=100., volume=10., value=1000., board_source='FIXTURE'))
            summaries.append(dict(key, close=100., priceChange=ret, priceChangePercentage=ret, totalMatch=10., totalMatchValue=1234., board_source='FIXTURE'))
            master.append(dict(key, ceiling=110., floor=90., refPrice=100.))
        for board, code in BOARDS.items():
            key = dict(board=board, tradingDate=str(day.date()), index_symbol=code, index_points=1000.)
            indices.append(dict(key, index_return_pct=1.))
            levels.append(dict(key, source='FIXTURE', source_file='old.json'))
    for name, rows in [('market_ohlcv_full.csv', prices), ('securities_summary_full.csv', summaries),
                       ('market_index_returns.csv', indices), ('market_index_levels_daily.csv', levels)]:
        pd.DataFrame(rows).to_csv(processed / name, index=False)
    pd.DataFrame(master).to_csv(raw / 'masterdata.csv', index=False)
    catalog = pd.DataFrame([dict(board=b, symbol=s, stockType='Stock', icbCode='10', icbName='Test') for b, s, _ in symbols])
    catalog.to_csv(processed / 'stock_universe.csv', index=False)
    run = root / 'data/eod_sync/runs/test'
    run.mkdir(parents=True)
    (run / 'raw').mkdir()
    catalog.to_csv(run / 'raw/catalog.csv', index=False)
    atomic_json(run / 'universe_audit.json', {'unresolved_instrument_types': []})
    day = str(dates[-1].date())
    universe, newmaster = [], []
    for board, symbol, ret in symbols:
        key = dict(board=board, symbol=symbol, tradingDate=day)
        universe.append(key)
        newmaster.append(dict(key, ceiling=110., floor=90., refPrice=100.))
        for kind, row in [('ohlcv', dict(symbol=symbol, tradingDate=day, open=100., high=110., low=90., close=100., volume=10., value=1000.)),
                          ('summary', dict(symbol=symbol, tradingDate=day, close=100., priceChange=ret, priceChangePercentage=ret, totalMatch=10., totalMatchValue=1234.))]:
            atomic_json(run / f'raw/{kind}/{symbol}_page1.json', {'params': {'symbol': symbol}, 'response': {'code': 200, 'pagesCount': 1, 'data': [row]}})
    for board, code in BOARDS.items():
        atomic_json(run / f'raw/indices/{board}_page1.json', {'response': {'code': 200, 'data': [dict(symbol=code, tradingDate=day, close=1000., priceChangePercentage=1.)]}})
    pd.DataFrame(universe).to_csv(run / 'universe_daily.csv', index=False)
    pd.DataFrame(newmaster).to_csv(run / 'raw/masterdata.csv', index=False)
    atomic_json(run / 'plan.json', {'expected_sessions': [day]})
    return run, day


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.o = dict(open=10, high=12, low=9, close=11, volume=100, value=1100)
        self.s = dict(close=11, totalMatch=100, totalMatchValue=1133)

    def test_matched_value_is_not_required_to_equal_ohlc_value(self):
        self.assertEqual(validate_pair([self.o], [self.s]), 'VALID')

    def test_invalid_envelope_negative_nan_and_unpaired_rejected(self):
        for field, value in [('open', 13), ('low', 12), ('volume', -1), ('close', np.nan), ('value', -2)]:
            self.assertNotEqual(validate_pair([dict(self.o, **{field: value})], [self.s]), 'VALID')
        self.assertEqual(validate_pair([], [self.s]), 'UNPAIRED_OR_CONFLICTING')
        self.assertEqual(validate_pair([self.o], [dict(self.s, totalMatch=101)]), 'VOLUME_MISMATCH')

    def test_empty_is_unresolved_explicit_zero_is_separate(self):
        self.assertEqual(validate_pair([], []), 'EMPTY_UNRESOLVED')
        self.assertEqual(validate_pair(None, []), 'REQUEST_FAILED')
        self.assertEqual(validate_pair([{k: 0 for k in OHLC}], [dict(close=0, totalMatch=0, totalMatchValue=0)]), 'EXPLICIT_NO_TRADE')

    def test_upsert_idempotent_duplicates_transfers_and_refresh(self):
        row = dict(board='HOSE', symbol='AAA', tradingDate='2026-11-18', **self.o)
        old = pd.DataFrame([row])
        result, count = upsert(old, pd.DataFrame([row, row]), OHLC)
        self.assertEqual((len(result), count), (1, 0))
        transferred = pd.DataFrame([dict(row, board='HNX', tradingDate='2026-11-19')])
        self.assertEqual(len(upsert(old, transferred, OHLC)[0]), 2)
        changed = pd.DataFrame([dict(row, close=10)])
        with self.assertRaises(ValueError): upsert(old, changed, OHLC)
        self.assertEqual(upsert(old, changed, OHLC, True)[1], 1)
        with self.assertRaises(ValueError): upsert(old, pd.concat([old, changed]), OHLC, True)

    def test_calendar_session_close_weekend_holiday_and_unknown(self):
        calendar = {'valid_from': '2026-11-16', 'valid_through': '2026-11-30',
                    'trading_dates': ['2026-11-16', '2026-11-17', '2026-11-18', '2026-11-19', '2026-11-20', '2026-11-23'], 'closed_dates': ['2026-11-24']}
        def expected(day, hour): return latest_expected(datetime(2026, 11, day, hour, tzinfo=VN), calendar)
        self.assertEqual(expected(19, 14), '2026-11-18')
        self.assertEqual(expected(19, 16), '2026-11-19')
        self.assertEqual(expected(22, 16), '2026-11-20')
        self.assertEqual(expected(24, 16), '2026-11-23')
        with self.assertRaises(ValueError): latest_expected(datetime(2026, 12, 1, 17, tzinfo=VN), calendar)


class PipelineTests(unittest.TestCase):
    def test_real_pipeline_replay_idempotence_all_indicators_and_continuity(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, day = fixture(root)
            original = (root / 'data/processed/market_ohlcv_full.csv').read_bytes()
            result = validate_and_build(root, run)
            self.assertEqual(result['status'], 'UP_TO_DATE')
            base = active_base(root)
            daily = pd.read_csv(base / 'processed/market_indicators_daily.csv')
            hose = daily[daily.board.eq('HOSE')].sort_values('tradingDate')
            self.assertAlmostEqual(hose.iloc[-1].net_breadth_pct, 100/3)
            self.assertAlmostEqual(hose.iloc[-1].ew_return_pct, 4/3)
            self.assertEqual(hose.iloc[-1].median_return_pct, 2)
            self.assertAlmostEqual(hose.iloc[-1].net_breadth_ma5, 100/3)
            self.assertEqual(hose.iloc[-1].ad_line, 31)
            panel = pd.read_csv(base / 'processed/market_stock_daily.csv')
            self.assertTrue(panel.totalMatchValue.eq(1234).all())
            self.assertEqual((root / 'data/processed/market_ohlcv_full.csv').read_bytes(), original)
            self.assertEqual(validate_and_build(root, run)['status'], 'UP_TO_DATE')
            pd.testing.assert_frame_equal(daily, pd.read_csv(active_base(root) / 'processed/market_indicators_daily.csv'))
            self.assertEqual(len(pd.read_csv(active_base(root) / 'processed/market_ohlcv_full.csv')), 31 * 9)

    def test_missing_symbol_does_not_publish_or_create_price(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, day = fixture(root)
            for kind in ['ohlcv', 'summary']:
                atomic_json(run / f'raw/{kind}/HOSE0_page1.json', {'params': {'symbol': 'HOSE0'}, 'response': {'code': 204, 'data': []}})
            result = validate_and_build(root, run)
            self.assertEqual(result['status'], 'PARTIAL')
            self.assertFalse((root / 'data/eod_sync/active.json').exists())
            panel = pd.read_csv(root / result['candidate'] / 'processed/market_stock_daily.csv')
            self.assertEqual(len(panel[panel.tradingDate.eq(day)]), 8)
            self.assertIn('UNRESOLVED_STOCK_DAYS', result['reasons'])

    def test_delayed_missing_session_or_board_never_passes(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, _ = fixture(root)
            atomic_json(run / 'plan.json', {'expected_sessions': ['2026-12-01']})
            self.assertIn('MISSING_EXPECTED_MASTERDATA_DATES', validate_and_build(root, run)['reasons'])

    def test_no_trade_revision_does_not_silently_retain_a_contradicted_price(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, _ = fixture(root)
            validate_and_build(root, run)
            correction = run.parent / 'no_trade_correction'
            shutil.copytree(run, correction, ignore=shutil.ignore_patterns('raw_manifest.json'))
            for kind in ['ohlcv', 'summary']:
                path = correction / f'raw/{kind}/HOSE0_page1.json'
                data = json.loads(path.read_text())
                row = data['response']['data'][0]
                for field in (OHLC if kind == 'ohlcv' else SUMMARY): row[field] = 0
                atomic_json(path, data)
            result = validate_and_build(root, correction, allow_refresh=True)
            self.assertIn('NO_TRADE_CONFLICTS_WITH_RETAINED_PRICE', result['reasons'])

    def test_crash_before_commit_retains_old_active(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, _ = fixture(root)
            validate_and_build(root, run)
            pointer = (root / 'data/eod_sync/active.json').read_bytes()
            with patch('src.eod_sync.pipeline.recalculate', side_effect=RuntimeError('interrupted')):
                with self.assertRaises(RuntimeError): validate_and_build(root, run)
            self.assertEqual((root / 'data/eod_sync/active.json').read_bytes(), pointer)
            self.assertEqual(validate_and_build(root, run)['status'], 'UP_TO_DATE')

    def test_historical_refresh_recomputes_downstream_ad_and_keeps_latest_session(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, latest = fixture(root)
            validate_and_build(root, run)
            correction = run.parent / 'correction'
            shutil.copytree(run, correction, ignore=shutil.ignore_patterns('raw_manifest.json', 'validation.json', 'stock_day_audit.csv', 'coverage.json', 'invalid_history.csv'))
            old_date = pd.read_csv(root / 'data/processed/market_ohlcv_full.csv').tradingDate.min()
            for relative in ['universe_daily.csv', 'raw/masterdata.csv']:
                frame = pd.read_csv(correction / relative); frame['tradingDate'] = old_date
                frame.to_csv(correction / relative, index=False)
            for path in (correction / 'raw').rglob('*.json'):
                data = json.loads(path.read_text())
                for row in data['response']['data']:
                    row['tradingDate'] = old_date
                    if 'summary' in str(path) and row.get('symbol') == 'HOSE0':
                        row.update(priceChange=-2., priceChangePercentage=-2.)
                atomic_json(path, data)
            atomic_json(correction / 'plan.json', {'expected_sessions': [old_date]})
            with self.assertRaises(ValueError): validate_and_build(root, correction)
            result = validate_and_build(root, correction, allow_refresh=True)
            self.assertEqual(result['latest_synced_trading_date'], latest)
            daily = pd.read_csv(active_base(root) / 'processed/market_indicators_daily.csv')
            hose = daily[daily.board.eq('HOSE')].sort_values('tradingDate')
            self.assertEqual(hose.iloc[-1].ad_line, 29)
            self.assertAlmostEqual(hose.iloc[4].net_breadth_ma5, 20.)

    def test_modified_raw_evidence_is_not_replayed(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, _ = fixture(root)
            validate_and_build(root, run)
            path = run / 'raw/ohlcv/HOSE0_page1.json'
            data = json.loads(path.read_text()); data['response']['data'][0]['close'] = 101
            atomic_json(path, data)
            with self.assertRaisesRegex(ValueError, 'integrity'): validate_and_build(root, run)

    def test_three_missed_sessions_backfill_in_one_run(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, day = fixture(root)
            dates = pd.bdate_range(day, periods=3).strftime('%Y-%m-%d').tolist()
            for name in ['universe_daily.csv', 'raw/masterdata.csv']:
                frame = pd.read_csv(run / name)
                pd.concat([frame.assign(tradingDate=d) for d in dates], ignore_index=True).to_csv(run / name, index=False)
            for path in (run / 'raw').rglob('*.json'):
                data = json.loads(path.read_text())
                row = data['response']['data'][0]
                data['response']['data'] = [dict(row, tradingDate=d) for d in dates]
                atomic_json(path, data)
            atomic_json(run / 'plan.json', {'expected_sessions': dates})
            result = validate_and_build(root, run)
            self.assertEqual(result['status'], 'UP_TO_DATE')
            self.assertEqual(result['latest_synced_trading_date'], dates[-1])
            self.assertEqual(len(pd.read_csv(active_base(root) / 'processed/market_ohlcv_full.csv')), 33 * 9)

    def test_invalid_retained_history_is_audited_not_deleted(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); run, _ = fixture(root)
            path = root / 'data/processed/market_ohlcv_full.csv'
            old = pd.read_csv(path); old.loc[0, 'high'] = 1; old.to_csv(path, index=False)
            result = validate_and_build(root, run)
            self.assertIn('INVALID_RETAINED_HISTORY_REQUIRES_REFRESH', result['reasons'])
            self.assertEqual(len(pd.read_csv(run / 'invalid_history.csv')), 1)

    def test_pointer_path_traversal_rejected(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            atomic_json(root / 'data/eod_sync/active.json', {'release': '../outside'})
            with self.assertRaises(ValueError): active_base(root)

    def test_os_lock_concurrent_process_and_crash_recovery(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'sync.lock'
            code = 'from src.eod_sync.core import exclusive_lock; import sys;\nwith exclusive_lock(sys.argv[1]):\n print("LOCKED",flush=True);sys.stdin.read()'
            child = subprocess.Popen([sys.executable, '-c', code, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), 'LOCKED')
                with self.assertRaises(BlockingIOError):
                    with exclusive_lock(path): pass
                child.kill(); child.wait(timeout=10)
                for attempt in range(20):
                    try:
                        with exclusive_lock(path): pass
                        break
                    except BlockingIOError:
                        if attempt == 19: raise
                        time.sleep(.05)  # Windows may release a terminated process's handles asynchronously.
            finally:
                if child.poll() is None: child.kill(); child.wait()
                child.stdin.close(); child.stdout.close()


class ClientTests(unittest.TestCase):
    def test_auth_rate_limit_retries_but_forbidden_does_not(self):
        response = self.response(429)
        error = requests.HTTPError(response=response)
        client = DailySSI(4)
        with patch.object(CachedSSI, 'authenticate', side_effect=[error, 'TOKEN']) as auth, patch('src.eod_sync.client.time.sleep'):
            self.assertEqual(client.authenticate(), 'TOKEN')
            self.assertEqual(auth.call_count, 2)
        with patch.object(CachedSSI, 'authenticate', side_effect=requests.HTTPError(response=self.response(403))) as auth:
            with self.assertRaises(requests.HTTPError): client.authenticate()
            self.assertEqual(auth.call_count, 1)

    def client(self, events):
        client = DailySSI(4)
        client.authenticate = Mock(return_value='SECRET_TEST_TOKEN')
        client.throttle = Mock()
        client.local.session = Mock()
        client.local.session.get.side_effect = events
        return client

    def response(self, status, data=None):
        response = Mock(status_code=status, headers={'Retry-After': '0'})
        response.json.return_value = {'code': 200, 'data': data or []}
        response.raise_for_status.side_effect = requests.HTTPError() if status >= 400 else None
        return response

    def test_429_5xx_timeout_retry_and_cached_replay(self):
        with TemporaryDirectory() as temp, patch('src.eod_sync.client.time.sleep'):
            path = Path(temp) / 'checkpoint.json'
            client = self.client([self.response(429), requests.Timeout(), self.response(503), self.response(200, [{'symbol': 'FPT'}])])
            data = client.request('/api/v3/data/ohlc', {'symbol': 'FPT'}, path)
            self.assertEqual(client.local.session.get.call_count, 4)
            self.assertEqual(client.request('/api/v3/data/ohlc', {'symbol': 'FPT'}, path), data)
            self.assertNotIn('SECRET_TEST_TOKEN', path.read_text())
            with self.assertRaises(ValueError): client.request('/api/v3/data/ohlc', {'symbol': 'HPG'}, path)

    def test_401_refresh_and_403_no_retry(self):
        with TemporaryDirectory() as temp:
            client = self.client([self.response(401), self.response(200)])
            client.request('/data', {}, Path(temp) / 'a.json')
            self.assertTrue(any(call.kwargs.get('rejected_token') for call in client.authenticate.call_args_list))
            client = self.client([self.response(403)])
            with self.assertRaises(requests.HTTPError): client.request('/data', {}, Path(temp) / 'b.json')
            self.assertEqual(client.local.session.get.call_count, 1)

    def test_retry_exhaustion_is_not_empty_success(self):
        with TemporaryDirectory() as temp, patch('src.eod_sync.client.time.sleep'):
            path = Path(temp) / 'a.json'
            client = self.client([requests.Timeout()] * 4)
            with self.assertRaises(RuntimeError): client.request('/data', {}, path)
            self.assertFalse(path.exists())


if __name__ == '__main__': unittest.main()
