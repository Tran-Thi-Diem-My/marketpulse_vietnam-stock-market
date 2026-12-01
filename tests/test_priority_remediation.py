"""Unit & integration tests for Priorities 1-6 (BNW Quarantine, Instrument Types, No-Trade Verification, Quality Gate Retest, Laptop-off, and Parallel Eligible Universe)."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from src.eod_sync.collect import resolve_instrument_types
from src.eod_sync.core import atomic_json, digest
from src.eod_sync.remediation_pipeline import (
    apply_dual_endpoint_and_lifecycle_verification,
    build_eligible_universe_analytics,
    compare_before_after_bnw,
    verify_laptop_off_capability,
)
from src.eod_sync.scoped_quality import (
    apply_quarantine,
    coverage_sidecar,
    registry_event,
    scoped_gates,
)
from src.market_indicators import calculate_market_indicators
from src.market_regime_classifier import classify_market_regimes, prepare_regime_features


class PriorityRemediationTests(unittest.TestCase):
    def test_priority1_bnw_quarantine_removes_invalid_candle_and_preserves_source(self):
        frame = pd.DataFrame([
            {'board': 'UPCOM', 'symbol': 'BNW', 'tradingDate': '2026-04-14', 'open': 17295.6, 'high': 17089.862, 'low': 16705.82, 'close': 16897.841, 'volume': 200, 'value': 3379568.2},
            {'board': 'UPCOM', 'symbol': 'ACV', 'tradingDate': '2026-04-14', 'open': 80000.0, 'high': 82000.0, 'low': 79000.0, 'close': 81000.0, 'volume': 1000, 'value': 81000000.0},
        ])
        ev = registry_event(
            {'board': 'UPCOM', 'symbol': 'BNW', 'trading_date': '2026-04-14'},
            'STOCK_DAY',
            ['open', 'high', 'low', 'close', 'volume', 'value'],
            {'open': 17295.6, 'high': 17089.862},
            'source.csv',
            'hash',
            'INVALID_OHLC_ENVELOPE',
            '2026-11-28T00:00:00+00:00',
        )
        ev['approval_status'] = 'USER_APPROVED'
        before = frame.copy()
        cleaned = apply_quarantine(frame, [ev], context='APPROVED_HISTORICAL_REMEDIATION')
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned.iloc[0]['symbol'], 'ACV')
        pd.testing.assert_frame_equal(frame, before)

        before_d = pd.DataFrame([
            {'board': 'UPCOM', 'tradingDate': '2026-04-14', 'n_up': 162, 'n_valid': 320, 'net_breadth_pct': 10.5, 'ad_line': 500},
        ])
        after_d = pd.DataFrame([
            {'board': 'UPCOM', 'tradingDate': '2026-04-14', 'n_up': 161, 'n_valid': 319, 'net_breadth_pct': 10.3448, 'ad_line': 499},
        ])
        regimes = pd.DataFrame([
            {'board': 'UPCOM', 'tradingDate': '2026-04-14', 'regime': 'UNCLASSIFIED', 'classification_reason': 'NO_RULE_MATCH'},
        ])
        comp = compare_before_after_bnw(before_d, after_d, regimes, regimes)
        self.assertEqual(comp['metric_differences'], 4)
        self.assertEqual(comp['regime_label_changes'], 0)

    def test_priority2_resolve_instrument_types_handles_missing_stocktype_and_all_asset_classes(self):
        catalog = pd.DataFrame([
            {'symbol': 'AAA', 'board': 'HOSE', 'stockType': np.nan, 'icbCode': '1353', 'cwUnderlyingSymbol': np.nan, 'symbolNameVi': 'Công ty Cổ phần Nhựa An Phát Xanh'},
            {'symbol': 'FUEVCDIV', 'board': 'HOSE', 'stockType': np.nan, 'icbCode': '8985', 'cwUnderlyingSymbol': np.nan, 'symbolNameVi': 'Quỹ ETF VCAM'},
            {'symbol': 'CACB2501', 'board': 'HOSE', 'stockType': np.nan, 'icbCode': np.nan, 'cwUnderlyingSymbol': 'ACB', 'symbolNameVi': 'Chứng quyền ACB'},
        ])
        master = pd.DataFrame([
            {'symbol': 'AAA', 'board': 'HOSE'},
            {'symbol': 'FUEVCDIV', 'board': 'HOSE'},
            {'symbol': 'FUEKIVFS', 'board': 'HOSE'},
            {'symbol': 'CACB2501', 'board': 'HOSE'},
            {'symbol': 'CFPT2502', 'board': 'HOSE'},
            {'symbol': 'BAB124016', 'board': 'HNX'},
            {'symbol': 'ASSC12601', 'board': 'HNX'},
        ])
        old_universe = pd.DataFrame([{'symbol': 'FPT', 'board': 'HOSE'}])
        known, nonstocks, unresolved, resolutions = resolve_instrument_types(catalog, master, old_universe)
        self.assertEqual(unresolved, [])
        self.assertIn('AAA', known)
        self.assertIn('FPT', known)
        self.assertEqual(resolutions['FUEKIVFS']['stockType'], 'ETF Product')
        self.assertEqual(resolutions['CFPT2502']['stockType'], 'CW Product')
        self.assertEqual(resolutions['BAB124016']['stockType'], 'Bond')
        self.assertEqual(resolutions['ASSC12601']['stockType'], 'Bond')
        self.assertTrue({'FUEVCDIV', 'FUEKIVFS', 'CACB2501', 'CFPT2502', 'BAB124016', 'ASSC12601'}.issubset(nonstocks))

    def test_priority3_and_4_dual_endpoint_no_trade_and_lifecycle_unlocks_scoped_quality_gate(self):
        days = pd.bdate_range('2026-10-01', periods=23).strftime('%Y-%m-%d').tolist()
        res_rows, panel_rows, master_rows, index_rows = [], [], [], []
        for board, idx_sym in [('HOSE', 'VNINDEX'), ('HNX', 'HNXINDEX'), ('UPCOM', 'UPCOMINDEX')]:
            for day in days:
                index_rows.append({'board': board, 'tradingDate': day, 'index_symbol': idx_sym, 'index_return_pct': 0.25})
                for sym, ret in [('A', 1.5), ('B', -0.8)]:
                    res_rows.append({
                        'board': board, 'symbol': sym, 'tradingDate': day,
                        'availability_status': 'VALID', 'eligibility_status': 'UNKNOWN',
                        'raw_status': 'VALID', 'evidence_source': 'NATIVE', 'evidence_reference': 'ref',
                        'evidence_sha256': 'sha', 'reason_code': 'OK',
                    })
                    panel_rows.append({
                        'board': board, 'symbol': sym, 'tradingDate': day,
                        'return_pct': ret, 'direction': 'UP' if ret > 0 else 'DOWN', 'totalMatchValue': 100.0,
                    })
                    master_rows.append({'board': board, 'symbol': sym, 'tradingDate': day, 'refPrice': 20.0})
                # Add a zero-match stock Z confirmed by MasterData + dual-endpoint empty
                res_rows.append({
                    'board': board, 'symbol': 'Z', 'tradingDate': day,
                    'availability_status': 'EMPTY_UNRESOLVED', 'eligibility_status': 'UNKNOWN',
                    'raw_status': 'EMPTY_UNRESOLVED', 'evidence_source': 'NATIVE', 'evidence_reference': 'ref',
                    'evidence_sha256': 'sha', 'reason_code': 'INSUFFICIENT_DAY_SPECIFIC_EVIDENCE',
                })
                master_rows.append({'board': board, 'symbol': 'Z', 'tradingDate': day, 'refPrice': 15.0})
            # Add suspended DRH on HOSE last day
            if board == 'HOSE':
                res_rows.append({
                    'board': 'HOSE', 'symbol': 'DRH', 'tradingDate': days[-1],
                    'availability_status': 'EMPTY_UNRESOLVED', 'eligibility_status': 'UNKNOWN',
                    'raw_status': 'EMPTY_UNRESOLVED', 'evidence_source': 'NATIVE', 'evidence_reference': 'ref',
                    'evidence_sha256': 'sha', 'reason_code': 'INSUFFICIENT_DAY_SPECIFIC_EVIDENCE',
                })
                master_rows.append({'board': 'HOSE', 'symbol': 'DRH', 'tradingDate': days[-1], 'refPrice': 2.1})

        res_df = pd.DataFrame(res_rows)
        panel_df = pd.DataFrame(panel_rows)
        master_df = pd.DataFrame(master_rows)
        index_df = pd.DataFrame(index_rows)

        with TemporaryDirectory() as tmp:
            verified_res, summary = apply_dual_endpoint_and_lifecycle_verification(
                Path(tmp), res_df, master_df, pd.DataFrame(), pd.DataFrame(), [], '2026-11-28T00:00:00+00:00'
            )
        self.assertEqual(verified_res['availability_status'].eq('EMPTY_UNRESOLVED').sum(), 0)
        self.assertEqual(
            verified_res.loc[verified_res['symbol'].eq('DRH'), 'availability_status'].iloc[0],
            'INELIGIBLE',
        )
        self.assertTrue(verified_res.loc[verified_res['symbol'].eq('Z'), 'availability_status'].eq('VERIFIED_NO_TRADE').all())
        self.assertTrue(summary['zero_return_imputation_invariant'])

        sidecar = coverage_sidecar(verified_res, panel_df, listed_verified=True)
        self.assertTrue(sidecar['coverage_status'].eq('COMPLETE').all())
        daily = calculate_market_indicators(panel_df)
        regimes = classify_market_regimes(prepare_regime_features(daily, panel_df, index_df))
        gates = scoped_gates(sidecar, daily, regimes, allow_approved_quarantine=True)
        last_gates = gates[gates['tradingDate'].eq(days[-1])]
        self.assertTrue(last_gates['publication_status'].eq('VERIFIED').all())

    def test_priority5_and_6_laptop_off_and_parallel_eligible_universe(self):
        with TemporaryDirectory() as tmp:
            laptop_res = verify_laptop_off_capability(Path(tmp))
            self.assertEqual(laptop_res['status'], 'PASS')
            self.assertIn(laptop_res['simulated_laptop_off_to_wakeup_cycle']['laptop_wakeup_sync_status'], ('SYNCED', 'PARTIAL_SYNC_RETAINED_LOCAL'))
            self.assertEqual(laptop_res['simulated_laptop_off_to_wakeup_cycle']['laptop_provisional_action'], 'SWITCHED_TO_NEW_RELEASE')

        days = ['2026-11-18', '2026-11-19', '2026-11-20']
        res_rows, panel_rows = [], []
        for day in days:
            # Active stock A trades every day
            res_rows.append({'board': 'UPCOM', 'symbol': 'A', 'tradingDate': day, 'availability_status': 'VALID', 'eligibility_status': 'ELIGIBLE'})
            panel_rows.append({'board': 'UPCOM', 'symbol': 'A', 'tradingDate': day, 'return_pct': 2.0, 'direction': 'UP', 'totalMatchValue': 50.0})
            # Active stock B trades on day 1, no-trade on days 2 & 3 (still within 20-session window!)
            if day == '2026-11-18':
                res_rows.append({'board': 'UPCOM', 'symbol': 'B', 'tradingDate': day, 'availability_status': 'VALID', 'eligibility_status': 'ELIGIBLE'})
                panel_rows.append({'board': 'UPCOM', 'symbol': 'B', 'tradingDate': day, 'return_pct': -1.0, 'direction': 'DOWN', 'totalMatchValue': 30.0})
            else:
                res_rows.append({'board': 'UPCOM', 'symbol': 'B', 'tradingDate': day, 'availability_status': 'VERIFIED_NO_TRADE', 'eligibility_status': 'ELIGIBLE'})
            # Frozen stock F never trades in window
            res_rows.append({'board': 'UPCOM', 'symbol': 'F', 'tradingDate': day, 'availability_status': 'VERIFIED_NO_TRADE', 'eligibility_status': 'ELIGIBLE'})

        res_df = pd.DataFrame(res_rows)
        panel_df = pd.DataFrame(panel_rows)
        full_daily = calculate_market_indicators(panel_df)
        elig_members, elig_daily, comp_df, summary = build_eligible_universe_analytics(
            res_df, panel_df, full_daily, lookback_sessions=20
        )
        self.assertEqual(summary['market_regime_recalibration_status'], 'DEFERRED_POST_THESIS_PER_USER_PRIORITY')
        upcom_last = comp_df[(comp_df['board'] == 'UPCOM') & (comp_df['tradingDate'] == '2026-11-20')].iloc[0]
        # Full market has 3 stocks (A, B, F), Eligible Universe has 2 active stocks (A, B), frozen excluded = 1 (F)
        self.assertEqual(upcom_last['full_market_expected_count'], 3)
        self.assertEqual(upcom_last['active_eligible_universe_count'], 2)
        self.assertEqual(upcom_last['frozen_illiquid_excluded_count'], 1)
        self.assertGreater(upcom_last['eligible_universe_coverage_pct'], upcom_last['full_market_observed_coverage_pct'])

    def test_auto_activated_validate_and_build_promotes_verified_and_keeps_fail_closed(self):
        from src.eod_sync.pipeline import validate_and_build

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Minimal valid historical release containing the approved BNW 2026-04-14 invalid candle
            rel = root / 'data/eod_sync/releases/hist_base'
            (rel / 'processed').mkdir(parents=True)
            (rel / 'raw').mkdir(parents=True)
            (root / 'configs').mkdir(parents=True)

            # Copy production market_regime.json and approved_remediation_policy.json
            repo_root = Path(__file__).resolve().parents[1]
            (root / 'configs/market_regime.json').write_text(
                (repo_root / 'configs/market_regime.json').read_text(encoding='utf-8'), encoding='utf-8'
            )
            (root / 'configs/approved_remediation_policy.json').write_text(
                (repo_root / 'configs/approved_remediation_policy.json').read_text(encoding='utf-8'), encoding='utf-8'
            )

            day0, day1 = '2026-04-14', '2026-11-30'
            base_ohlcv = pd.DataFrame([
                {'board': 'HOSE', 'symbol': 'FPT', 'tradingDate': day0, 'open': 100.0, 'high': 102.0, 'low': 99.0, 'close': 101.0, 'volume': 1000.0, 'value': 101000.0, 'board_source': 'SSI'},
                {'board': 'HNX', 'symbol': 'SHS', 'tradingDate': day0, 'open': 15.0, 'high': 16.0, 'low': 14.5, 'close': 15.5, 'volume': 500.0, 'value': 7750.0, 'board_source': 'SSI'},
                {'board': 'UPCOM', 'symbol': 'ACV', 'tradingDate': day0, 'open': 80.0, 'high': 82.0, 'low': 79.0, 'close': 81.0, 'volume': 300.0, 'value': 24300.0, 'board_source': 'SSI'},
                # Invalid BNW candle approved for quarantine
                {'board': 'UPCOM', 'symbol': 'BNW', 'tradingDate': day0, 'open': 17295.6, 'high': 17089.862, 'low': 16705.82, 'close': 16897.841, 'volume': 200.0, 'value': 3379568.2, 'board_source': 'SSI'},
            ])
            base_summary = pd.DataFrame([
                {'board': 'HOSE', 'symbol': 'FPT', 'tradingDate': day0, 'close': 101.0, 'priceChange': 1.0, 'priceChangePercentage': 1.0, 'totalMatch': 1000.0, 'totalMatchValue': 101000.0, 'board_source': 'SSI'},
                {'board': 'HNX', 'symbol': 'SHS', 'tradingDate': day0, 'close': 15.5, 'priceChange': 0.5, 'priceChangePercentage': 3.3, 'totalMatch': 500.0, 'totalMatchValue': 7750.0, 'board_source': 'SSI'},
                {'board': 'UPCOM', 'symbol': 'ACV', 'tradingDate': day0, 'close': 81.0, 'priceChange': 1.0, 'priceChangePercentage': 1.25, 'totalMatch': 300.0, 'totalMatchValue': 24300.0, 'board_source': 'SSI'},
                {'board': 'UPCOM', 'symbol': 'BNW', 'tradingDate': day0, 'close': 16897.841, 'priceChange': 400.0, 'priceChangePercentage': 2.3, 'totalMatch': 200.0, 'totalMatchValue': 3520000.0, 'board_source': 'SSI'},
            ])
            base_master = pd.DataFrame([
                {'board': 'HOSE', 'symbol': 'FPT', 'tradingDate': day0, 'refPrice': 100.0, 'ceiling': 107.0, 'floor': 93.0},
                {'board': 'HNX', 'symbol': 'SHS', 'tradingDate': day0, 'refPrice': 15.0, 'ceiling': 16.5, 'floor': 13.5},
                {'board': 'UPCOM', 'symbol': 'ACV', 'tradingDate': day0, 'refPrice': 80.0, 'ceiling': 92.0, 'floor': 68.0},
                {'board': 'UPCOM', 'symbol': 'BNW', 'tradingDate': day0, 'refPrice': 17400.0, 'ceiling': 20000.0, 'floor': 14800.0},
            ])
            base_idx = pd.DataFrame([
                {'board': 'HOSE', 'tradingDate': day0, 'index_symbol': 'VNINDEX', 'index_points': 1700.0, 'index_return_pct': 0.5},
                {'board': 'HNX', 'tradingDate': day0, 'index_symbol': 'HNXINDEX', 'index_points': 250.0, 'index_return_pct': 0.4},
                {'board': 'UPCOM', 'tradingDate': day0, 'index_symbol': 'UPCOMINDEX', 'index_points': 120.0, 'index_return_pct': 0.2},
            ])
            base_levels = base_idx[['board', 'tradingDate', 'index_symbol', 'index_points']].assign(source='SSI', source_file='init.json')
            base_uni = pd.DataFrame([
                {'board': 'HOSE', 'symbol': 'FPT', 'stockType': 'Stock'},
                {'board': 'HOSE', 'symbol': 'DRH', 'stockType': 'Stock'},
                {'board': 'HNX', 'symbol': 'SHS', 'stockType': 'Stock'},
                {'board': 'UPCOM', 'symbol': 'ACV', 'stockType': 'Stock'},
                {'board': 'UPCOM', 'symbol': 'NOTRADE', 'stockType': 'Stock'},
            ])
            base_ohlcv.to_csv(rel / 'processed/market_ohlcv_full.csv', index=False)
            base_summary.to_csv(rel / 'processed/securities_summary_full.csv', index=False)
            base_master.to_csv(rel / 'raw/masterdata.csv', index=False)
            base_idx.to_csv(rel / 'processed/market_index_returns.csv', index=False)
            base_levels.to_csv(rel / 'processed/market_index_levels_daily.csv', index=False)
            base_uni.to_csv(rel / 'processed/stock_universe.csv', index=False)
            atomic_json(rel / 'manifest.json', {'status': 'PASS', 'output_sha256': {}})
            atomic_json(root / 'data/eod_sync/active.json', {'release': 'data/eod_sync/releases/hist_base', 'latest_synced_trading_date': day0})

            # Build run for day1: FPT, SHS, ACV trade validly; NOTRADE has 0 trades (dual-endpoint empty + MasterData); DRH is suspended
            run = root / 'data/eod_sync/runs/run_day1'
            for sub in ('raw/ohlcv', 'raw/summary', 'raw/indices'):
                (run / sub).mkdir(parents=True)
            base_uni.to_csv(run / 'raw/catalog.csv', index=False)
            pd.DataFrame([
                {'board': 'HOSE', 'symbol': 'FPT', 'tradingDate': day1, 'refPrice': 101.0, 'ceiling': 108.0, 'floor': 94.0},
                {'board': 'HOSE', 'symbol': 'DRH', 'tradingDate': day1, 'refPrice': 2.1, 'ceiling': 2.24, 'floor': 1.96},
                {'board': 'HNX', 'symbol': 'SHS', 'tradingDate': day1, 'refPrice': 15.5, 'ceiling': 17.0, 'floor': 14.0},
                {'board': 'UPCOM', 'symbol': 'ACV', 'tradingDate': day1, 'refPrice': 81.0, 'ceiling': 93.0, 'floor': 69.0},
                {'board': 'UPCOM', 'symbol': 'NOTRADE', 'tradingDate': day1, 'refPrice': 10.0, 'ceiling': 11.5, 'floor': 8.5},
            ]).to_csv(run / 'raw/masterdata.csv', index=False)
            pd.DataFrame([
                {'board': 'HOSE', 'symbol': 'FPT', 'tradingDate': day1},
                {'board': 'HOSE', 'symbol': 'DRH', 'tradingDate': day1},
                {'board': 'HNX', 'symbol': 'SHS', 'tradingDate': day1},
                {'board': 'UPCOM', 'symbol': 'ACV', 'tradingDate': day1},
                {'board': 'UPCOM', 'symbol': 'NOTRADE', 'tradingDate': day1},
            ]).to_csv(run / 'universe_daily.csv', index=False)
            atomic_json(run / 'universe_audit.json', {'unresolved_instrument_types': []})

            for sym, price, vol in [('FPT', 102.0, 1200.0), ('SHS', 16.0, 600.0), ('ACV', 82.0, 400.0)]:
                atomic_json(run / f'raw/ohlcv/{sym}_page1.json', {'params': {'symbol': sym}, 'response': {'data': [
                    {'symbol': sym, 'tradingDate': day1.replace('-', '/'), 'open': price, 'high': price + 1, 'low': price - 1, 'close': price, 'volume': vol, 'value': price * vol}
                ]}})
                atomic_json(run / f'raw/summary/{sym}_page1.json', {'params': {'symbol': sym}, 'response': {'data': [
                    {'symbol': sym, 'tradingDate': day1.replace('-', '/'), 'close': price, 'priceChange': 1.0, 'priceChangePercentage': 1.0, 'totalMatch': vol, 'totalMatchValue': price * vol}
                ]}})
            for sym in ('DRH', 'NOTRADE'):
                atomic_json(run / f'raw/ohlcv/{sym}_page1.json', {'params': {'symbol': sym}, 'response': {'data': []}})
                atomic_json(run / f'raw/summary/{sym}_page1.json', {'params': {'symbol': sym}, 'response': {'data': []}})
            for board, code in [('HOSE', 'VNINDEX'), ('HNX', 'HNXINDEX'), ('UPCOM', 'UPCOMINDEX')]:
                atomic_json(run / f'raw/indices/{board}_page1.json', {'params': {'index': code}, 'response': {'data': [
                    {'symbol': code, 'tradingDate': day1.replace('-', '/'), 'close': 1000.0, 'priceChangePercentage': 0.5}
                ]}})

            # Case 1: With approved remediation policy -> automatically promotes to Historical/Verified!
            res = validate_and_build(root, run)
            self.assertEqual(res['status'], 'UP_TO_DATE')
            self.assertEqual(res['publication_status'], 'VERIFIED')
            self.assertEqual(res['latest_synced_trading_date'], day1)
            new_active = json.loads((root / 'data/eod_sync/active.json').read_text(encoding='utf-8'))
            self.assertEqual(new_active['latest_synced_trading_date'], day1)
            new_ohlcv = pd.read_csv(root / new_active['release'] / 'processed/market_ohlcv_full.csv')
            # BNW 2026-04-14 removed from analytical copy, NOTRADE never fabricated
            self.assertFalse(((new_ohlcv['symbol'] == 'BNW') & (new_ohlcv['tradingDate'] == day0)).any())
            self.assertFalse((new_ohlcv['symbol'] == 'NOTRADE').any())

            # Case 2: Fail-closed preserved when an UNAPPROVED invalid candle exists in history
            bad_ohlcv = pd.read_csv(root / new_active['release'] / 'processed/market_ohlcv_full.csv')
            bad_ohlcv.loc[0, 'open'] = 999999.0  # Unapproved invalid candle on FPT
            bad_ohlcv.to_csv(root / new_active['release'] / 'processed/market_ohlcv_full.csv', index=False)
            run2 = root / 'data/eod_sync/runs/run_fail_closed'
            import shutil
            shutil.copytree(run, run2)
            (run2 / 'raw_manifest.json').unlink(missing_ok=True)
            res2 = validate_and_build(root, run2)
            self.assertEqual(res2['status'], 'PARTIAL')
            self.assertIn('INVALID_RETAINED_HISTORY_REQUIRES_REFRESH', res2['reasons'])


if __name__ == '__main__':
    unittest.main()
