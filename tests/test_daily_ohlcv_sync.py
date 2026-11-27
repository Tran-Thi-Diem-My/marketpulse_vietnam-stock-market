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

from src.eod_active import active_base, provisional_base, provisional_pointer_info
from src.eod_preview import candidate_preview
from src.eod_sync.client import DailySSI
from src.eod_history import CachedSSI
from src.eod_sync.core import (
    BOARDS,
    EXPECTED_SOURCES,
    KEYS,
    SESSION_STATUSES,
    VN,
    atomic_json,
    build_session_ledger,
    build_update_plan,
    calendar_day_status,
    exclusive_lock,
    expected_sessions_in_range,
    invalid_ohlcv,
    latest_expected,
    normalize_manifest_dict,
    posix_relpath,
    resolve_eod_timing,
    resolve_manifest_path,
    upsert,
    validate_calendar,
)
from src.eod_sync.pipeline import OHLC, SUMMARY, publish_provisional_release, rollback_provisional_release, validate_pair, validate_and_build
from src.eod_sync.recovery import verify_manifest
from src.eod_sync.bounded_fallback import fallback_pairs
from src.react_dashboard_data import provisional_payload
from scripts.sync_daily_ohlcv import execute_sync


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


class Stage2InfrastructureTests(unittest.TestCase):
    def _make_calendar_for_fixture(self, root: Path, extra_days: int = 5, closed_dates: list[str] | None = None) -> dict:
        ohlcv = pd.read_csv(root / 'data/processed/market_ohlcv_full.csv')
        hist_days = sorted(ohlcv.tradingDate.astype(str).str.slice(0, 10).unique().tolist())
        future_days = [
            str(d.date())
            for d in pd.bdate_range(pd.Timestamp(hist_days[-1]) + pd.Timedelta(days=1), periods=extra_days)
        ]
        closed = sorted(set(closed_dates or []))
        trading = [d for d in (hist_days + future_days) if d not in closed]
        calendar = {
            'valid_from': hist_days[0],
            'valid_through': (pd.Timestamp(future_days[-1]) + pd.Timedelta(days=3)).strftime('%Y-%m-%d'),
            'verified_at': '2026-11-25',
            'timezone': 'Asia/Ho_Chi_Minh',
            'trading_dates': trading,
            'closed_dates': closed,
            'sources': ['https://www.hsx.vn', 'https://hnx.vn', 'https://vsdc.vn'],
        }
        atomic_json(root / 'configs/hose_collection_calendar.json', calendar)
        atomic_json(
            root / 'configs/daily_ohlcv_sync.json',
            {
                'requests_per_second': 1000,
                'workers': 2,
                'session_cutoff_vietnam': '15:05',
                'scheduled_time_vietnam': '16:30',
                'timezone': 'Asia/Ho_Chi_Minh',
                'retry_minutes': 30,
                'retry_count': 4,
                'calendar': 'configs/hose_collection_calendar.json',
            },
        )
        return calendar

    def test_production_calendar_extended_beyond_nov30_and_verifies_nov24_holiday(self):
        repo_root = Path(__file__).resolve().parents[1]
        calendar = json.loads((repo_root / 'configs/hose_collection_calendar.json').read_text(encoding='utf-8'))
        validate_calendar(calendar)
        self.assertLessEqual(calendar['valid_from'], '2026-11-16')
        self.assertGreater(calendar['valid_through'], '2026-11-30')
        self.assertIn('2026-11-24', calendar['closed_dates'])
        self.assertNotIn('2026-11-24', calendar['trading_dates'])
        self.assertEqual(calendar_day_status('2026-11-24', calendar), 'NON_TRADING_DAY')
        self.assertEqual(calendar_day_status('2026-12-01', calendar), 'TRADING_DAY')
        self.assertEqual(calendar_day_status('2026-12-31', calendar), 'TRADING_DAY')
        self.assertEqual(calendar_day_status('2027-01-01', calendar), 'NON_TRADING_DAY')
        with self.assertRaisesRegex(ValueError, 'CALENDAR_COVERAGE_UNKNOWN'):
            calendar_day_status('2027-02-01', calendar)
        with self.assertRaisesRegex(ValueError, 'CALENDAR_COVERAGE_UNKNOWN'):
            expected_sessions_in_range('2026-11-16', '2027-02-01', calendar)

    def test_session_ledger_schema_states_and_incomplete_single_board_detection(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, target_day = fixture(root)
            closed_day = (pd.Timestamp(target_day) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
            if pd.Timestamp(closed_day).weekday() >= 5:
                closed_day = (pd.Timestamp(target_day) + pd.Timedelta(days=3)).strftime('%Y-%m-%d')
            calendar = self._make_calendar_for_fixture(root, extra_days=4, closed_dates=[closed_day])
            # Before validate_and_build: run has raw files + plan, simulate completed collection.json (--collect-only)
            atomic_json(
                run / 'collection.json',
                {'start': target_day, 'end': target_day, 'failures': [], 'symbols': 9, 'unresolved_instrument_types': []},
            )
            ledger = build_session_ledger(root, calendar, through_date=closed_day, persist=True)
            self.assertTrue((root / 'data/eod_sync/session_ledger.json').is_file())
            required_fields = {
                'trading_date',
                'calendar_status',
                'board',
                'session_status',
                'expected_sources',
                'completed_sources',
                'expected_symbols',
                'observed_symbols',
                'coverage',
                'collection_status',
                'validation_status',
                'indicator_status',
                'regime_status',
                'release_id',
                'last_attempt_at',
                'last_success_at',
                'retry_count',
                'error_summary',
            }
            for entry in ledger['board_entries']:
                self.assertTrue(required_fields.issubset(entry.keys()))
                self.assertIn(entry['session_status'], SESSION_STATUSES)
            # Holiday is NON_TRADING_DAY, never MISSING
            self.assertEqual(ledger['sessions'][closed_day]['session_status'], 'NON_TRADING_DAY')
            # Target day was collected (--collect-only) but NOT published yet: must be COLLECTED, never PUBLISHED
            self.assertEqual(ledger['sessions'][target_day]['session_status'], 'COLLECTED')
            self.assertNotEqual(ledger['sessions'][target_day]['session_status'], 'PUBLISHED')

            # Simulate single-board missing data on a historical date in active release (AC-B03)
            ohlcv_path = root / 'data/processed/market_ohlcv_full.csv'
            ohlcv_df = pd.read_csv(ohlcv_path)
            mid_day = sorted(ohlcv_df.tradingDate.unique())[15]
            ohlcv_df = ohlcv_df[~((ohlcv_df.tradingDate == mid_day) & (ohlcv_df.board == 'UPCOM'))]
            ohlcv_df.to_csv(ohlcv_path, index=False)

            ledger2 = build_session_ledger(root, calendar, through_date=target_day, persist=True)
            self.assertEqual(ledger2['sessions'][mid_day]['boards']['HOSE']['session_status'], 'PUBLISHED')
            self.assertEqual(ledger2['sessions'][mid_day]['boards']['HNX']['session_status'], 'PUBLISHED')
            self.assertEqual(ledger2['sessions'][mid_day]['boards']['UPCOM']['session_status'], 'PARTIAL')
            self.assertEqual(ledger2['sessions'][mid_day]['session_status'], 'PARTIAL')

            plan = build_update_plan(
                root,
                calendar,
                now=datetime.fromisoformat(f'{target_day}T17:30:00+07:00'),
            )
            self.assertIn(mid_day, plan['missing_mid_series_sessions'])
            self.assertIn(mid_day, plan['partial_sessions'])
            self.assertEqual(plan['incomplete_board_sessions'].get(mid_day), ['UPCOM'])
            self.assertIn(target_day, plan['unpublished_ready_sessions'])

    def test_0730_scheduled_backfills_prior_session_and_noop_makes_zero_api_calls(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, target_day = fixture(root)
            calendar = self._make_calendar_for_fixture(root, extra_days=3)
            next_trading_day = [d for d in calendar['trading_dates'] if d > target_day][0]

            # Complete collection metadata so run is COLLECTED & replay-ready
            atomic_json(
                run / 'collection.json',
                {'start': target_day, 'end': target_day, 'failures': [], 'symbols': 9, 'unresolved_instrument_types': []},
            )
            # Trigger at 07:30 Vietnam time on next_trading_day with --scheduled=True (AC-B05)
            morning_trigger = datetime.fromisoformat(f'{next_trading_day}T07:30:00+07:00')
            timing = resolve_eod_timing(morning_trigger, calendar, scheduled=True)
            self.assertEqual(timing['expected_eod_trading_date'], target_day)
            self.assertEqual(timing['backfill_eligible_through'], target_day)
            self.assertTrue(timing['backfill_eligible'])

            # Execute sync at 07:30 with scheduled=True; client_factory must NOT be called because run is already COLLECTED
            api_calls = Mock()
            code, status = execute_sync(root, now=morning_trigger, scheduled=True, client_factory=api_calls)
            self.assertEqual(code, 0)
            self.assertEqual(status['status'], 'UP_TO_DATE')
            self.assertEqual(status['latest_synced_trading_date'], target_day)
            self.assertEqual(api_calls.call_count, 0)

            # Re-running at 07:35 when already UP_TO_DATE must be a true NO_OP with 0 API calls (AC-B06)
            code2, status2 = execute_sync(
                root,
                now=datetime.fromisoformat(f'{next_trading_day}T07:35:00+07:00'),
                scheduled=True,
                client_factory=api_calls,
            )
            self.assertEqual(code2, 0)
            self.assertEqual(status2['status'], 'UP_TO_DATE')
            self.assertEqual(status2['update_plan']['action'], 'NO_OP')
            self.assertEqual(api_calls.call_count, 0)

            # Running scheduled=True at 15:30 on next_trading_day (after 15:05 close, before 16:30 EOD readiness)
            # must NOT collect next_trading_day prematurely!
            pre_ready = datetime.fromisoformat(f'{next_trading_day}T15:30:00+07:00')
            code3, status3 = execute_sync(root, now=pre_ready, scheduled=True, client_factory=api_calls)
            self.assertEqual(code3, 0)
            self.assertEqual(status3['update_plan']['action'], 'NOT_DUE')
            self.assertEqual(api_calls.call_count, 0)

    def test_mid_series_missing_session_backfill_preserves_ma5_ad_line_and_regime(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, latest_day = fixture(root)
            calendar = self._make_calendar_for_fixture(root, extra_days=2)
            # First publish full 31-session reference baseline
            ref_result = validate_and_build(root, run)
            self.assertEqual(ref_result['status'], 'UP_TO_DATE')
            ref_ind = pd.read_csv(active_base(root) / 'processed/market_indicators_daily.csv').sort_values(['board', 'tradingDate']).reset_index(drop=True)
            ref_reg = pd.read_csv(active_base(root) / 'processed/market_regimes_daily.csv').sort_values(['board', 'tradingDate']).reset_index(drop=True)

        with TemporaryDirectory() as temp2:
            root2 = Path(temp2)
            run2, latest_day2 = fixture(root2)
            calendar2 = self._make_calendar_for_fixture(root2, extra_days=2)
            # First publish through latest_day2, then create a mid-series hole by removing session index 10 from active release
            validate_and_build(root2, run2)
            base2 = active_base(root2)
            all_days = sorted(pd.read_csv(base2 / 'processed/market_ohlcv_full.csv').tradingDate.unique())
            hole_day = all_days[10]
            for rel_csv in [
                'processed/market_ohlcv_full.csv',
                'processed/securities_summary_full.csv',
                'processed/market_index_returns.csv',
                'processed/market_index_levels_daily.csv',
                'raw/masterdata.csv',
            ]:
                df = pd.read_csv(base2 / rel_csv)
                df[df.tradingDate != hole_day].to_csv(base2 / rel_csv, index=False)

            # Plan at 17:00 on latest_day2 must detect the mid-series hole on hole_day (AC-B02)
            plan = build_update_plan(root2, calendar2, now=datetime.fromisoformat(f'{latest_day2}T17:00:00+07:00'))
            self.assertEqual(plan['missing_mid_series_sessions'], [hole_day])
            self.assertEqual(plan['target_sessions'], [hole_day])
            self.assertEqual(len(plan['fetch_windows']), 1)
            self.assertEqual((plan['fetch_windows'][0]['start'], plan['fetch_windows'][0]['end']), (hole_day, hole_day))

            # Construct the backfill run for hole_day and validate_and_build
            hole_run = root2 / f'data/eod_sync/runs/{hole_day}_{hole_day}'
            shutil.copytree(run2, hole_run, ignore=shutil.ignore_patterns('raw_manifest.json', 'validation.json', 'stock_day_audit.csv', 'coverage.json', 'invalid_history.csv'))
            for relative in ['universe_daily.csv', 'raw/masterdata.csv']:
                frame = pd.read_csv(hole_run / relative)
                frame['tradingDate'] = hole_day
                frame.to_csv(hole_run / relative, index=False)
            for path in (hole_run / 'raw').rglob('*.json'):
                data = json.loads(path.read_text(encoding='utf-8'))
                for row in data['response']['data']:
                    row['tradingDate'] = hole_day
                atomic_json(path, data)
            atomic_json(hole_run / 'plan.json', {'expected_sessions': [hole_day]})

            backfill_res = validate_and_build(root2, hole_run)
            self.assertEqual(backfill_res['status'], 'UP_TO_DATE')
            new_ind = pd.read_csv(active_base(root2) / 'processed/market_indicators_daily.csv').sort_values(['board', 'tradingDate']).reset_index(drop=True)
            new_reg = pd.read_csv(active_base(root2) / 'processed/market_regimes_daily.csv').sort_values(['board', 'tradingDate']).reset_index(drop=True)
            pd.testing.assert_frame_equal(ref_ind, new_ind)
            pd.testing.assert_frame_equal(ref_reg, new_reg)

    def test_linux_compatibility_and_windows_legacy_manifest_normalization(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, _ = fixture(root)
            result = validate_and_build(root, run)
            self.assertEqual(result['status'], 'UP_TO_DATE')

            # 1. All newly emitted paths must be POSIX without Windows backslashes (AC-L01)
            active_info = json.loads((root / 'data/eod_sync/active.json').read_text(encoding='utf-8'))
            self.assertNotIn('\\', active_info['release'])
            rel_manifest = json.loads((active_base(root) / 'manifest.json').read_text(encoding='utf-8'))
            self.assertNotIn('\\', rel_manifest['release'])
            self.assertNotIn('\\', rel_manifest['input_run'])
            self.assertTrue(all('\\' not in k for k in rel_manifest['output_sha256']))
            raw_manifest = json.loads((run / 'raw_manifest.json').read_text(encoding='utf-8'))
            self.assertTrue(all('\\' not in k for k in raw_manifest))

            # 2. Simulate legacy Windows backslashes in active.json and raw_manifest.json (AC-L02)
            legacy_release = active_info['release'].replace('/', '\\')
            atomic_json(root / 'data/eod_sync/active.json', dict(active_info, release=legacy_release))
            self.assertEqual(active_base(root), (root / active_info['release']).resolve())

            legacy_raw_manifest = {k.replace('/', '\\'): v for k, v in raw_manifest.items()}
            atomic_json(run / 'raw_manifest.json', legacy_raw_manifest)
            self.assertEqual(verify_manifest(run)['status'], 'PASS')
            self.assertEqual(validate_and_build(root, run)['status'], 'UP_TO_DATE')

            # 3. Reject absolute Windows drive paths, UNC paths, and parent traversals
            for bad_ref in ['D:\\CKy GPM1\\outside', 'C:/outside', '\\\\server\\share', '/etc/passwd', 'data/eod_sync/releases/../../../outside']:
                with self.assertRaises(ValueError):
                    resolve_manifest_path(root, bad_ref, root / 'data/eod_sync/releases')

    def test_pipeline_integrates_availability_classification_coverage_sidecar_and_scoped_gate(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, day = fixture(root)
            # Make one symbol EMPTY_UNRESOLVED on target day to verify PROVISIONAL single-day vs BLOCKED historical/regime
            for kind in ['ohlcv', 'summary']:
                atomic_json(
                    run / f'raw/{kind}/HOSE0_page1.json',
                    {'params': {'symbol': 'HOSE0'}, 'response': {'code': 204, 'data': []}},
                )
            result = validate_and_build(root, run)
            self.assertEqual(result['status'], 'PARTIAL')
            self.assertEqual(result['operational_status'], 'PARTIAL')
            self.assertEqual(result['publication_status'], 'PROVISIONAL')
            self.assertTrue(result['provisional_eligible'])
            self.assertEqual(result['availability_counts'].get('VALID'), 8)
            self.assertEqual(result['availability_counts'].get('EMPTY_UNRESOLVED'), 1)

            cand = root / result['candidate']
            for artifact in [
                'stock_day_resolution.csv',
                'coverage_sidecar.csv',
                'scoped_readiness.csv',
                'quarantine_registry.json',
                'indicator_dependency_map.json',
            ]:
                self.assertTrue((cand / artifact).is_file(), f'Missing {artifact}')

            res_df = pd.read_csv(run / 'stock_day_resolution.csv')
            hose0 = res_df[res_df.symbol.eq('HOSE0')].iloc[0]
            self.assertEqual(hose0.availability_status, 'EMPTY_UNRESOLVED')
            self.assertEqual(hose0.eligibility_status, 'UNKNOWN')

            sidecar = pd.read_csv(run / 'coverage_sidecar.csv')
            hose_nb = sidecar[sidecar.board.eq('HOSE') & sidecar.indicator.eq('net_breadth_pct')].iloc[0]
            self.assertEqual(hose_nb.expected_count, 3)
            self.assertEqual(hose_nb.valid_count, 2)
            self.assertEqual(hose_nb.unresolved_count, 1)
            self.assertTrue(pd.isna(hose_nb.eligible_count))

            gates = pd.read_csv(run / 'scoped_readiness.csv')
            hose_gates = gates[gates.board.eq('HOSE')].set_index('indicator')
            self.assertEqual(hose_gates.loc['net_breadth_pct', 'publication_status'], 'PROVISIONAL')
            self.assertEqual(hose_gates.loc['market_regime', 'publication_status'], 'BLOCKED')
            self.assertEqual(hose_gates.loc['market_regime', 'result_status'], 'INDETERMINATE')
            self.assertTrue(pd.isna(hose_gates.loc['market_regime', 'official_regime_label']))

    def test_session_ledger_dual_channels_and_bounded_retry_prevents_infinite_loop(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, day = fixture(root)
            calendar = self._make_calendar_for_fixture(root, extra_days=2)
            for kind in ['ohlcv', 'summary']:
                atomic_json(
                    run / f'raw/{kind}/HOSE0_page1.json',
                    {'params': {'symbol': 'HOSE0'}, 'response': {'code': 204, 'data': []}},
                )
            validate_and_build(root, run)
            attempt_time = datetime.fromisoformat(f'{day}T17:00:00+07:00')
            os.utime(run, (attempt_time.timestamp(), attempt_time.timestamp()))
            ledger = build_session_ledger(root, calendar, through_date=day, now=attempt_time, persist=True)
            sess = ledger['sessions'][day]
            self.assertEqual(sess['session_status'], 'VALIDATION_FAILED')
            self.assertEqual(sess['historical_publication_status'], 'NOT_PUBLISHED')
            self.assertEqual(sess['provisional_publication_status'], 'ELIGIBLE_PROVISIONAL')
            self.assertEqual(sess['market_regime_readiness'], 'INDETERMINATE')
            self.assertEqual(sess['policy_version'], 'EOD_QUALITY_1C_V1')
            self.assertIn('net_breadth_pct', sess['indicator_readiness']['provisional'])
            self.assertIsNone(sess['release_ids']['historical_verified'])

            # Within 30-minute cooldown window: build_update_plan defers retry and returns NO_OP (0 API calls)
            cfg = json.loads((root / 'configs/daily_ohlcv_sync.json').read_text(encoding='utf-8'))
            within_cooldown = attempt_time + pd.Timedelta(minutes=10)
            plan_cooldown = build_update_plan(root, calendar, now=within_cooldown, config=cfg)
            self.assertEqual(plan_cooldown['action'], 'NO_OP')
            self.assertIn(day, plan_cooldown['deferred_retry_sessions'])

            # After 35 minutes (cooldown elapsed, retry_count=1 < 4): eligible for retry
            after_cooldown = attempt_time + pd.Timedelta(minutes=35)
            plan_ready = build_update_plan(root, calendar, now=after_cooldown, config=cfg)
            self.assertEqual(plan_ready['action'], 'COLLECT_AND_BUILD')
            self.assertIn(day, plan_ready['target_sessions'])

            # When retry_count reaches max_retries (e.g. retry_count=1 with config retry_count=1): exhausted -> NO_OP
            cfg_exhausted = dict(cfg, retry_count=1)
            plan_exhausted = build_update_plan(root, calendar, now=after_cooldown, config=cfg_exhausted)
            self.assertEqual(plan_exhausted['action'], 'NO_OP')
            self.assertIn(day, plan_exhausted['deferred_retry_sessions'])

            # Explicit force_retry=True or new verified evidence overrides exhaustion
            plan_forced = build_update_plan(root, calendar, now=after_cooldown, config=cfg_exhausted, force_retry=True)
            self.assertEqual(plan_forced['action'], 'COLLECT_AND_BUILD')
            plan_evidence = build_update_plan(
                root,
                calendar,
                now=after_cooldown,
                config=cfg_exhausted,
                latest_evidence_at=(attempt_time + pd.Timedelta(minutes=5)).isoformat(),
            )
            self.assertEqual(plan_evidence['action'], 'COLLECT_AND_BUILD')

            # Also verify bounded_fallback negative checkpoint cooldown/evidence retry preserves prior attempt history
            class FakeClient:
                attempts = 2
                def __init__(self): self.calls = 0
                def pages(self, endpoint, query, folder, prefix):
                    self.calls += 1
                    atomic_json(folder / f'{prefix}_page1.json', {'endpoint': endpoint, 'params': query, 'response': {'data': []}})
                    return []
            fb_client = FakeClient()
            fb_dir = root / 'fallback_test'
            target = [{'board': 'HOSE', 'symbol': 'HOSE0', 'trading_date': day}]
            r1 = fallback_pairs(fb_client, target, fb_dir, 'hyp-1', now=attempt_time)
            self.assertEqual(fb_client.calls, 2)
            self.assertEqual(r1[0]['retry_count'], 1)
            # Re-run without cooldown/evidence -> skipped (0 new calls)
            r2 = fallback_pairs(fb_client, target, fb_dir, 'hyp-1', now=within_cooldown, cooldown_minutes=30)
            self.assertEqual(fb_client.calls, 2)
            self.assertIn('SKIP', r2[0]['decision'])
            # Re-run after cooldown elapsed within max_retries=2 -> controlled retry, prior attempt preserved
            r3 = fallback_pairs(fb_client, target, fb_dir, 'hyp-1', now=after_cooldown, cooldown_minutes=30, max_retries=2)
            self.assertEqual(fb_client.calls, 4)
            self.assertEqual(r3[0]['retry_count'], 2)
            self.assertEqual(len(r3[0]['previous_attempts']), 1)

    def test_provisional_publication_channel_isolation_bnw_policy_and_rollback(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            run, day = fixture(root)
            calendar = self._make_calendar_for_fixture(root, extra_days=2)
            # First establish a confirmed historical release for the prior day
            prior_day = sorted(pd.read_csv(root / 'data/processed/market_ohlcv_full.csv').tradingDate.astype(str).str.slice(0, 10).unique())[-1]
            hist_rel = root / 'data/eod_sync/releases/hist_baseline'
            hist_rel.mkdir(parents=True, exist_ok=True)
            shutil.copytree(root / 'data/processed', hist_rel / 'processed', dirs_exist_ok=True)
            shutil.copytree(root / 'data/raw', hist_rel / 'raw', dirs_exist_ok=True)
            atomic_json(hist_rel / 'manifest.json', {
                'release': 'data/eod_sync/releases/hist_baseline',
                'latest_synced_trading_date': prior_day,
            })
            atomic_json(root / 'data/eod_sync/active.json', {
                'release': 'data/eod_sync/releases/hist_baseline',
                'latest_synced_trading_date': prior_day,
                'committed_at': '2026-10-12T10:00:00+00:00',
            })
            active_before = (root / 'data/eod_sync/active.json').read_text(encoding='utf-8')

            # Simulate an EMPTY_UNRESOLVED stock on day so historical gate rejects but Provisional is eligible
            for kind in ['ohlcv', 'summary']:
                atomic_json(
                    run / f'raw/{kind}/HOSE0_page1.json',
                    {'params': {'symbol': 'HOSE0'}, 'response': {'code': 204, 'data': []}},
                )
            res = validate_and_build(root, run)
            self.assertNotEqual(res['status'], 'UP_TO_DATE')
            attempt_time = datetime.fromisoformat(f'{day}T17:00:00+07:00')
            os.utime(run, (attempt_time.timestamp(), attempt_time.timestamp()))

            # Publish Provisional release #1 from the candidate built by validate_and_build
            cand1 = root / res['candidate']
            p1 = publish_provisional_release(root, candidate=None, run=run)
            self.assertEqual(p1['channel'], 'PROVISIONAL')
            self.assertEqual(p1['publication_status'], 'PROVISIONAL')
            self.assertEqual(p1['confirmed_historical_through'], prior_day)
            self.assertEqual(p1['provisional_sessions'], [day])

            # AC-P02 & AC-P03: Historical active.json must be byte-for-byte untouched
            self.assertEqual((root / 'data/eod_sync/active.json').read_text(encoding='utf-8'), active_before)
            self.assertEqual(provisional_pointer_info(root)['release_id'], p1['release_id'])
            prov_dir1 = provisional_base(root)
            self.assertTrue((prov_dir1 / 'provisional_analytics.csv').is_file())
            self.assertTrue((prov_dir1 / 'quarantine_registry.json').is_file())

            # AC-P05, AC-P06 & TASK-B05: Verify provisional_payload masks blocked indicators to None and Official label = None
            for board in ['HOSE', 'HNX', 'UPCOM', 'ALL']:
                payload = provisional_payload(root, board, day)
                self.assertEqual(payload['channel'], 'PROVISIONAL')
                self.assertEqual(payload['releaseId'], p1['release_id'])
                self.assertEqual(payload['publicationStatus'], 'PROVISIONAL')
                self.assertEqual(payload['confirmedHistoricalThrough'], prior_day)
                self.assertIsNone(payload['marketRegime']['officialLabel'])
                self.assertEqual(payload['marketRegime']['displayStatus'], 'INDETERMINATE')
                self.assertEqual(payload['marketRegime']['publicationStatus'], 'BLOCKED')
                # 7 single-day indicators are PROVISIONAL, 2 historical-chain indicators are BLOCKED (None, never 0)
                ready_keys = [i['key'] for i in payload['indicators'] if i['publicationStatus'] == 'PROVISIONAL']
                blocked_items = [i for i in payload['indicators'] if i['publicationStatus'] == 'BLOCKED']
                self.assertEqual(len(ready_keys), 7)
                self.assertEqual({i['key'] for i in blocked_items}, {'net_breadth_ma5', 'ad_line'})
                for b_item in blocked_items:
                    self.assertIsNone(b_item['value'])
                self.assertFalse(payload['bnwPolicy']['historical_quarantine_applied'])
                self.assertFalse(payload['bnwPolicy']['production_approved'])
                self.assertTrue(payload['bnwPolicy']['blocks_historical_verified_channel'])
                self.assertFalse(payload['bnwPolicy']['blocks_unrelated_single_day_provisional_indicators'])

            # AC-P07: Session ledger reflects PUBLISHED on provisional channel and NOT_PUBLISHED on historical channel
            ledger1 = build_session_ledger(root, calendar, through_date=day, now=attempt_time, persist=True)
            self.assertEqual(ledger1['sessions'][day]['provisional_publication_status'], 'PUBLISHED')
            self.assertEqual(ledger1['sessions'][day]['historical_publication_status'], 'NOT_PUBLISHED')
            self.assertEqual(ledger1['provisional_active_release'], p1['release'])
            self.assertEqual(ledger1['sessions'][day]['release_ids']['provisional'], p1['release'])

            # AC-P09: Create a second candidate and publish Provisional release #2, then rollback to release #1
            cand2 = root / 'data/eod_sync/candidates/test_v2'
            shutil.copytree(cand1, cand2)
            p2 = publish_provisional_release(root, candidate=cand2, run=run)
            self.assertNotEqual(p2['release_id'], p1['release_id'])
            self.assertEqual(p2['previous_release'], p1['release'])
            self.assertEqual(provisional_pointer_info(root)['release_id'], p2['release_id'])

            rb = rollback_provisional_release(root)
            self.assertEqual(rb['release_id'], p1['release_id'])
            self.assertEqual(rb['rolled_back_from'], p2['release'])
            self.assertEqual(provisional_pointer_info(root)['release_id'], p1['release_id'])
            self.assertEqual((root / 'data/eod_sync/active.json').read_text(encoding='utf-8'), active_before)


if __name__ == '__main__': unittest.main()
