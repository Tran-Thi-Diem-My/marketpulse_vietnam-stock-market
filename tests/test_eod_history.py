import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from src.eod_history import CachedSSI, active_period, response_records, select_sessions, deduplicate_analysis_records


class EODHistoryTests(unittest.TestCase):
    def test_exact_financial_copies_collapsed_but_conflicts_rejected(self):
        frame = pd.DataFrame({"symbol": ["ABC", "ABC"], "tradingDate": ["2026-01-01"] * 2,
                              "change": [float("nan")] * 2, "value": [100., 100.]})
        result, audit = deduplicate_analysis_records(frame, ["symbol", "tradingDate"], ["change", "value"])
        self.assertEqual(len(result), 1)
        self.assertEqual(audit.removed_copies.sum(), 1)
        frame.loc[1, "value"] = 200.
        with self.assertRaises(ValueError):
            deduplicate_analysis_records(frame, ["symbol", "tradingDate"], ["change", "value"])

    def test_select_actual_sessions_not_calendar_weekdays(self):
        rows = [{"symbol": "VNINDEX", "tradingDate": d} for d in
                ["2026/01/01", "2026/01/05", "2026/01/08", "2026/01/09"]]
        selected = select_sessions(rows, 3, "2026-01-08")
        self.assertEqual([str(d.date()) for d in selected], ["2026-01-01", "2026-01-05", "2026-01-08"])

    def test_insufficient_or_duplicate_index_history_rejected(self):
        row = {"symbol": "VNINDEX", "tradingDate": "2026/01/05"}
        with self.assertRaises(ValueError):
            select_sessions([row], 250, "2026-01-05")
        with self.assertRaises(ValueError):
            select_sessions([row, row], 2, "2026-01-05")

    def test_response_empty_is_distinct_from_api_failure(self):
        self.assertEqual(response_records({"code": 204}), [])
        self.assertEqual(response_records({"code": 200, "msg": "No Content", "data": None}), [])
        with self.assertRaises(ValueError):
            response_records({"code": 403, "msg": "denied"})

    def test_cached_query_cannot_be_reused_for_another_range(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "cached.json"
            envelope = {"endpoint": "/api/v3/data/securitiesSummary", "params": {"from": "2026/01/01"},
                        "response": {"code": 200, "data": []}}
            path.write_text(json.dumps(envelope), encoding="utf-8")
            client = CachedSSI()
            self.assertEqual(client.request(envelope["endpoint"], envelope["params"], path)["data"], [])
            with self.assertRaises(ValueError):
                client.request(envelope["endpoint"], {"from": "2025/01/01"}, path)

    def test_all_declared_pages_collected_and_empty_middle_rejected(self):
        class Fake(CachedSSI):
            def request(self, endpoint, params, path):
                return {"pagesCount": 3, "data": [{"page": params["pageIndex"]}]}
        client = Fake()
        records = client.pages("/example", {}, Path("unused"), "sample", workers=2)
        self.assertEqual([r["page"] for r in records], [1, 2, 3])
        class EmptyMiddle(Fake):
            def request(self, endpoint, params, path):
                return {"pagesCount": 3, "data": [] if params["pageIndex"] == 2 else [{"page": params["pageIndex"]}]}
        with self.assertRaises(ValueError):
            EmptyMiddle().pages("/example", {}, Path("unused"), "sample", workers=2)

    def test_promoted_period_used_by_legacy_entry_points(self):
        with TemporaryDirectory() as temp:
            config = Path(temp) / "configs/eod_history.json"
            self.assertEqual(active_period(temp), ("2026-10-01", "2026-11-13"))
            config.parent.mkdir()
            config.write_text(json.dumps({"status": "ACTIVE", "start_date": "2025-11-14", "end_date": "2026-11-17"}))
            self.assertEqual(active_period(temp), ("2025-11-14", "2026-11-17"))

    def test_staging_pipeline_does_not_require_production_overwrite(self):
        from scripts.expand_eod_history import process
        dates = pd.date_range("2026-10-01", periods=3)
        universe = pd.DataFrame({"board": ["HOSE", "HNX", "UPCOM"], "symbol": ["AAA", "BBB", "CCC"]})
        keys = pd.DataFrame([{**row, "tradingDate": date} for row in universe.to_dict("records") for date in dates])
        prices = keys.assign(open=100., high=101., low=99., close=100., volume=10, value=1000., board_source="SSI_MASTERDATA_SAME_DATE")
        summary = keys.assign(priceChange=1., priceChangePercentage=1., close=100., totalMatch=10, totalMatchValue=1000.)
        master = keys.assign(refPrice=100., ceiling=110., floor=90.)
        indices = {board: [{"symbol": code, "tradingDate": str(d.date()), "priceChangePercentage": "1", "close": "1000"} for d in dates]
                   for board, code in {"HOSE": "VNINDEX", "HNX": "HNXINDEX", "UPCOM": "UPCOMINDEX"}.items()}
        with TemporaryDirectory() as temp, patch("scripts.expand_eod_history.load_stock_frames", return_value=(prices, summary)):
            result = process(Path(temp), universe, dates, indices, master)
            self.assertEqual(result["stock_rows"], 9)
            self.assertEqual(result["indicator_rows"], 12)
            self.assertEqual(result["unknown_rows"], 0)
            self.assertTrue((Path(temp) / "processed/market_eod_dashboard.csv").exists())


if __name__ == "__main__":
    unittest.main()
