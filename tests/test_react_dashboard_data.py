"""Synthetic adapter fixtures; actual CSV/API integration is tested separately."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.react_dashboard_data import eod_payload, intraday_payload, number


class ReactDashboardDataTests(unittest.TestCase):
    def setUp(self):
        dates = pd.bdate_range("2026-10-01", periods=21).strftime("%Y-%m-%d").tolist()
        self.dates = dates
        rows, panel, summary = [], [], []
        for index, day in enumerate(dates):
            for board in ("HOSE", "HNX", "UPCOM", "ALL"):
                row = {"board": board, "tradingDate": day, "index_points": np.nan if board == "ALL" else 100. + index,
                    "index_return_pct": np.nan if board == "ALL" else 1., "total_trading_value": 1000. * (index + 1),
                    "regime": "UNCLASSIFIED" if index < 20 or board == "ALL" else "CHOPPY",
                    "regime_explanation": "Chưa đủ lịch sử" if index < 20 else "Không thỏa quy tắc",
                    "classification_reason": "INSUFFICIENT_FEATURES_OR_HISTORY", "unclassified_reason_codes": "INSUFFICIENT_HISTORY",
                    "n_total": 2., "n_valid": 1., "coverage_pct": 50., "net_breadth_pct": 10., "ad_line": 100 + index * 20,
                    "up_value": 500., "down_value": 100., "median_return_pct": 0., "ew_return_pct": .5,
                    "ad_ratio": np.inf, "avg_absolute_return_pct": 1., "return_dispersion_pct": .5,
                    "up_down_value_ratio": 5., "net_breadth_ma5": np.nan if index < 4 else 10.}
                rows.append(row)
            for symbol, board, value in (("TEST_A", "HOSE", 2.), ("TEST_B", "HOSE", np.nan),
                                          ("TEST_C", "HNX", -1.), ("TEST_D", "UPCOM", 0.)):
                record = {"board": board, "symbol": symbol, "tradingDate": day,
                          "return_pct": value, "close": 999999., "priceChange": np.nan if symbol == "TEST_B" else 5.,
                          "refPrice": 100., "totalMatchValue": 1000.}
                panel.append(record)
                summary.append({**record, "totalMatch": 100.})
        self.tables = {"market_eod_dashboard.csv": pd.DataFrame(rows), "market_stock_daily.csv": pd.DataFrame(panel),
                       "securities_summary_full.csv": pd.DataFrame(summary)}
        self.universe = pd.DataFrame({"symbol": ["TEST_A", "TEST_B", "TEST_C", "TEST_D"],
            "symbolNameVi": ["Test A", "Test B", "Test C", "Test D"],
            "icbCode": ["8355", "8633", "9537", "7535"], "icbName": ["Banks", "Real estate", "Software", "Electricity"]})

    def payload(self, board="HOSE", date=None):
        with patch("src.react_dashboard_data.read_daily", side_effect=lambda p: self.tables[p.name].copy()), \
             patch("src.react_dashboard_data.pd.read_csv", return_value=self.universe.copy()), \
             patch.object(Path, "exists", return_value=False):
            return eod_payload(Path("."), board, date)

    def test_unknown_return_and_missing_foreign_not_zero_filled(self):
        payload = self.payload()
        stock = next(s for s in payload["stocks"] if s["symbol"] == "TEST_B")
        self.assertIsNone(stock["changePercent"])
        self.assertNotIn("foreignNetBillion", stock)
        self.assertEqual(stock["price"], 999999.)  # Stored close, never ref+change or a return fallback.
        self.assertEqual(payload["metadata"]["foreignCoveragePct"], 0.)
        self.assertIsNone(payload["metadata"]["observedForeignNetBillion"])

    def test_scope_date_index_and_legacy_industry_labels(self):
        payload = self.payload("HNX", self.dates[0])
        self.assertEqual(payload["lastUpdated"], self.dates[0])
        self.assertEqual(payload["metadata"]["benchmarkLabel"], "HNX-Index")
        self.assertTrue(all(s["exchange"] == "HNX" for s in payload["stocks"]))
        self.assertEqual(len(payload["charts"]["regimeHistory"]), 1)
        self.assertIn("10 ngành", payload["metadata"]["industrySchema"])
        hose = self.payload()
        self.assertEqual(len(hose["sectors"]), 1)  # Legacy banks + property stay in Financials.

    def test_all_market_uses_real_vnindex_without_narrowing_indicator_scope(self):
        table = self.tables['market_eod_dashboard.csv']
        table.loc[table.board.eq('ALL'), ['net_breadth_pct', 'ew_return_pct']] = [77., -2.]
        payload = self.payload("ALL")
        self.assertEqual(payload['metadata']['benchmarkLabel'], 'VN-Index')
        self.assertEqual(payload['metadata']['benchmarkBoard'], 'HOSE')
        self.assertEqual(payload['metadata']['indicatorBoards'], ['HOSE', 'HNX', 'UPCOM'])
        self.assertEqual(payload['charts']['indexVsBreadth'][-1], {'date': self.dates[-1], 'vnIndex': 120., 'netBreadth': 77.})
        self.assertEqual(payload['charts']['equalWeightVsIndex'][-1], {'date': self.dates[-1], 'vnIndexReturnPct': 1., 'equalWeightReturnPct': -2.})
        self.assertEqual({row['exchange'] for row in payload['stocks']}, {'HSX', 'HNX', 'UPCOM'})
        self.assertTrue(table.loc[table.board.eq('ALL'), 'index_points'].isna().all())
        self.assertEqual(payload['marketStatus']['regime'], 'Unclassified')

    def test_all_comparisons_skip_missing_same_day_benchmark_and_respect_cutoff(self):
        table = self.tables['market_eod_dashboard.csv']
        missing = self.dates[1]
        self.tables['market_eod_dashboard.csv'] = table[~(table.board.eq('HOSE') & table.tradingDate.eq(missing))]
        payload = self.payload('ALL', self.dates[2])
        for name in ['indexVsBreadth', 'equalWeightVsIndex']:
            self.assertEqual([row['date'] for row in payload['charts'][name]], [self.dates[0], self.dates[2]])
        self.assertEqual(len(payload['charts']['cumulativeAdLine']), 3)

    def test_current_status_uses_latest_confirmed_session_for_every_scope_despite_chart_cutoff(self):
        for board in ['HOSE', 'HNX', 'UPCOM', 'ALL']:
            payload = self.payload(board, self.dates[0])
            self.assertEqual(payload['lastUpdated'], self.dates[0])
            self.assertEqual(payload['marketStatus']['tradingDate'], self.dates[-1])
            self.assertEqual(payload['marketStatus']['board'], board)
            self.assertEqual(payload['marketStatus']['confirmationStatus'], 'CONFIRMED')

    def test_latest_unclassified_is_not_replaced_with_an_older_classified_session(self):
        table = self.tables['market_eod_dashboard.csv']
        mask = table.board.eq('HOSE') & table.tradingDate.eq(self.dates[-1])
        table.loc[mask, 'regime'] = 'UNCLASSIFIED'
        self.assertEqual(self.payload()['marketStatus']['regime'], 'Unclassified')
        self.assertEqual(self.payload()['marketStatus']['tradingDate'], self.dates[-1])

    def test_official_regimes_reasons_and_cumulative_line_preserved(self):
        payload = self.payload()
        history = payload["charts"]["regimeHistory"]
        self.assertTrue(all(r["regime"] == "Unclassified" for r in history[:20]))
        self.assertEqual(history[-1]["regime"], "Choppy")
        self.assertEqual(history[0]["reasonCodes"], "INSUFFICIENT_HISTORY")
        self.assertEqual(payload["charts"]["cumulativeAdLine"][0]["cumulativeAd"], 100.)

    def test_ma20_warmup_and_finite_json(self):
        payload = self.payload()
        rows = payload["charts"]["marketTradingValue"]
        self.assertTrue(all(r["ma20Billion"] is None for r in rows[:19]))
        self.assertAlmostEqual(rows[19]["ma20Billion"], 10500. / 1e9)
        self.assertEqual(payload["metadata"]["indicatorSpecialValues"]["ad_ratio"], "INFINITY")
        json.dumps(payload, allow_nan=False)

    def test_no_fabricated_news_market_cap_or_vn30_membership(self):
        payload = self.payload()
        self.assertEqual(payload["news"], [])
        self.assertTrue(all(row["marketCapBillion"] is None and "isVn30" not in row for row in payload["heatmap"]))

    def test_observed_vn30_filter_never_changes_historical_regimes(self):
        baseline = self.payload()
        snapshot = {'symbols': ['TEST_A'], 'observedAt': '2026-11-18T20:00:00+07:00',
                    'sourceUrl': 'https://banggia.vietstock.vn/bang-gia/vn30'}
        with patch('src.react_dashboard_data.load_vn30_reference', return_value=snapshot):
            payload = self.payload()
        self.assertEqual([row['symbol'] for row in payload['heatmap'] if row['isVn30']], ['TEST_A'])
        self.assertTrue(all(row['vn30SnapshotDate'] == '2026-11-18' for row in payload['heatmap']))
        self.assertEqual(payload['charts'], baseline['charts'])
        self.assertEqual(payload['stocks'], baseline['stocks'])

    def test_invalid_scope_and_pre_history_date_fail(self):
        with self.assertRaises(ValueError):
            self.payload("INVALID")
        with self.assertRaises(ValueError):
            self.payload(date="2000-01-01")

    def test_intraday_never_includes_eod_breadth_or_regime(self):
        tick = {"received_at": "2026-11-18T09:15:01+07:00", "event_time": None, "index_value": 1000.}
        snapshot = {"series": [tick], "latest": tick, "seconds_since_last_receive": 1., "session_report": {}}
        with patch("src.react_dashboard_data.intraday_snapshot", return_value=snapshot):
            result = intraday_payload(Path("."), "2026-11-18")
        self.assertIsNone(result["regime"])
        self.assertIsNone(result["breadth"])
        self.assertEqual(result["recordCount"], 1)
        self.assertEqual(result["latest"], tick)

    def test_non_finite_numbers_serialize_as_missing(self):
        for value in (np.inf, -np.inf, np.nan, None, "not a number"):
            self.assertIsNone(number(value))

    def test_methodology_evidence_matches_each_historical_date(self):
        payload = self.payload()
        history = payload["methodology"]["history"]
        self.assertEqual(len(history), 21)
        self.assertEqual(history[0]["date"], self.dates[0])
        self.assertEqual(history[0]["indicators"]["ad_line"], 100.)
        self.assertIsNone(history[0]["indicators"]["net_breadth_ma5"])
        self.assertEqual(history[-1]["indicators"]["net_breadth_ma5"], 10.)
        self.assertEqual(len(history[0]["indicators"]), 9)
        self.assertIsNone(history[0]["thresholds"]["breadth_q75"])
        self.assertEqual(history[0]["regime"], "Unclassified")
        self.assertEqual(history[-1]["regime"], "Choppy")
        self.assertEqual(payload["methodology"]["regimeConfig"], {})  # Never invent a config snapshot.
        self.assertEqual(len(self.payload(date=self.dates[0])["methodology"]["history"]), 1)


    def test_sector_history_is_turnover_not_net_flow(self):
        payload = self.payload("ALL")
        history = payload["sectorHistory"]
        self.assertEqual({row["date"] for row in history}, set(self.dates))
        last = [row for row in history if row["date"] == self.dates[-1]]
        by_sector = {row["sector"]: row for row in last}
        financials = by_sector["Tài chính"]  # TEST_A (+2%) and TEST_B (unknown) stay in legacy Financials.
        self.assertEqual(financials["stockCount"], 2)
        self.assertEqual(financials["unknownReturns"], 1)
        self.assertAlmostEqual(financials["ewReturnPct"], 2.)
        self.assertAlmostEqual(financials["upValueBillion"], 1000. / 1e9)
        self.assertEqual(financials["downValueBillion"], 0.)
        self.assertAlmostEqual(financials["turnoverSharePct"], 50.)
        self.assertAlmostEqual(sum(row["turnoverSharePct"] for row in last), 100.)
        self.assertIsNone(financials["observedForeignNetBillion"])  # Missing foreign data is never zero-filled.
        self.assertNotIn("netFlowBillion", financials)
        self.assertEqual(len(self.payload("ALL", self.dates[0])["sectorHistory"]), len(by_sector))
        json.dumps(payload, allow_nan=False)

    def test_sector_history_incomplete_value_has_no_share(self):
        self.tables["market_stock_daily.csv"].loc[0, "totalMatchValue"] = np.nan
        payload = self.payload("HOSE", self.dates[0])
        row = next(r for r in payload["sectorHistory"] if r["sector"] == "Tài chính")
        self.assertIsNone(row["tradingValueBillion"])
        self.assertIsNone(row["turnoverSharePct"])
        self.assertAlmostEqual(row["observedTradingValueBillion"], 1000. / 1e9)

    def test_provisional_payload_combines_active_and_verified_previous_provisional_releases(self):
        from tempfile import TemporaryDirectory
        from src.eod_sync.core import atomic_json, digest
        from src.react_dashboard_data import provisional_payload

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def make_prov_release(rel_dir: Path, rel_id: str, day: str, net_breadth: float, published_at: str):
                (rel_dir / "processed").mkdir(parents=True, exist_ok=True)
                pd.DataFrame([{
                    "board": "HOSE", "tradingDate": day, "n_up": 200, "n_down": 100, "n_flat": 50,
                    "net_breadth_pct": net_breadth, "median_return_pct": 0.2, "ew_return_pct": 0.3,
                    "ad_ratio": 2.0, "avg_absolute_return_pct": 1.1, "up_down_value_ratio": 2.5,
                    "return_dispersion_pct": 1.8, "net_breadth_ma5": np.nan, "ad_line": np.nan,
                }]).to_csv(rel_dir / "processed/market_indicators_daily.csv", index=False)
                pd.DataFrame([{
                    "board": "HOSE", "tradingDate": day, "indicator": "net_breadth_pct",
                    "expected_count": 400, "eligible_count": np.nan, "valid_count": 350,
                    "observed_count": 350, "unresolved_count": 50, "verified_no_trade_count": 0,
                    "invalid_count": 0, "quarantined_count": 0, "indicator_valid_count": 350,
                    "observed_coverage": 0.875, "indicator_specific_coverage": 0.875,
                    "coverage_denominator_type": "EXPECTED_MASTERDATA",
                }]).to_csv(rel_dir / "coverage_sidecar.csv", index=False)
                pd.DataFrame([
                    {"board": "HOSE", "tradingDate": day, "indicator": "net_breadth_pct", "publication_status": "PROVISIONAL", "result_status": "PROVISIONAL", "reason_code": "OBSERVED_SUBSET_ONLY", "official_regime_label": np.nan},
                    {"board": "HOSE", "tradingDate": day, "indicator": "market_regime", "publication_status": "BLOCKED", "result_status": "INDETERMINATE", "reason_code": "HISTORY_BLOCKED", "official_regime_label": np.nan},
                ]).to_csv(rel_dir / "scoped_readiness.csv", index=False)
                out_files = ["processed/market_indicators_daily.csv", "coverage_sidecar.csv", "scoped_readiness.csv"]
                atomic_json(rel_dir / "manifest.json", {
                    "channel": "PROVISIONAL", "publication_status": "PROVISIONAL", "release_id": rel_id,
                    "release": rel_dir.relative_to(root).as_posix(),
                    "confirmed_historical_through": "2026-11-17",
                    "provisional_sessions": [day], "published_at": published_at,
                    "output_sha256": {name: digest(rel_dir / name) for name in out_files},
                })

            prev_dir = root / "data/eod_sync/provisional/releases/prov_prev_2026-11-27"
            curr_dir = root / "data/eod_sync/provisional/releases/prov_curr_2026-11-30"
            make_prov_release(prev_dir, "prov_prev_2026-11-27", "2026-11-27", 28.5, "2026-11-27T16:00:00+00:00")
            make_prov_release(curr_dir, "prov_curr_2026-11-30", "2026-11-30", 13.6, "2026-11-30T23:51:00+00:00")
            atomic_json(root / "data/eod_sync/provisional_active.json", {
                "channel": "PROVISIONAL", "release_id": "prov_curr_2026-11-30",
                "release": "data/eod_sync/provisional/releases/prov_curr_2026-11-30",
                "previous_release": "data/eod_sync/provisional/releases/prov_prev_2026-11-27",
                "latest_provisional_trading_date": "2026-11-30",
                "provisional_sessions": ["2026-11-30"],
            })

            latest = provisional_payload(root, "HOSE")
            self.assertEqual(latest["tradingDate"], "2026-11-30")
            self.assertEqual(latest["availableDates"], ["2026-11-27", "2026-11-30"])
            self.assertEqual(latest["releaseId"], "prov_curr_2026-11-30")

            earlier = provisional_payload(root, "HOSE", "2026-11-27")
            self.assertEqual(earlier["tradingDate"], "2026-11-27")
            self.assertEqual(earlier["releaseId"], "prov_prev_2026-11-27")
            self.assertAlmostEqual(earlier["indicatorValues"]["net_breadth_pct"], 28.5)
            self.assertEqual(earlier["availableDates"], ["2026-11-27", "2026-11-30"])


if __name__ == "__main__":
    unittest.main()
