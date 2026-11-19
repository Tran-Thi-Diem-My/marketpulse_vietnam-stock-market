import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from src.dashboard_data import extract_index_levels, enrich_index_returns, explain_unclassified, make_eod_view
from src.dashboard_charts import eod_figures, intraday_figure


def sample():
    indicators = pd.DataFrame({"board": ["HOSE", "ALL"], "tradingDate": ["2026-10-01"] * 2,
                               "net_breadth_pct": [-10., -8.], "ew_return_pct": [-.2, -.1],
                               "ad_line": [-5, -8], "up_value": [1e9, 2e9], "down_value": [2e9, 3e9]})
    regimes = indicators[["board", "tradingDate"]].copy()
    for col, value in {"regime": "UNCLASSIFIED", "classification_reason": "INSUFFICIENT_FEATURES_OR_HISTORY",
                       "total_trading_value": 3e9, "index_return_pct": np.nan,
                       "breadth_history_count": 0, "dispersion_history_count": 0, "aar_history_count": 0,
                       "candidate_narrow_rally": "NOT_EVALUABLE", "candidate_quiet": "NOT_EVALUABLE"}.items():
        regimes[col] = value
    levels = pd.DataFrame({"board": ["HOSE"], "tradingDate": ["2026-10-01"],
                           "index_symbol": ["VNINDEX"], "index_points": [1700.], "source_file": ["HOSE_page1.json"]})
    return indicators, regimes, levels


class EODDataTests(unittest.TestCase):
    def test_exact_date_join_does_not_assign_vnindex_to_all(self):
        indicators, regimes, levels = sample()
        result = make_eod_view(indicators, regimes, levels)
        indexed = result.set_index("board")
        self.assertEqual(indexed.loc["HOSE", "index_points"], 1700)
        self.assertTrue(pd.isna(indexed.loc["ALL", "index_points"]))
        self.assertTrue(result.regime.eq("UNCLASSIFIED").all())
        self.assertTrue(result.data_mode.eq("EOD").all())

    def test_index_enrichment_preserves_return_values(self):
        _, _, levels = sample()
        returns = levels[["board", "tradingDate", "index_symbol"]].assign(index_return_pct=-1.23)
        result = enrich_index_returns(returns, levels)
        self.assertEqual(result.index_return_pct.iloc[0], -1.23)
        self.assertEqual(result.index_points.iloc[0], 1700.)

    def test_no_fill_for_missing_point_date(self):
        _, _, levels = sample()
        returns = levels[["board", "tradingDate", "index_symbol"]].assign(index_return_pct=-1.)
        returns.loc[0, "tradingDate"] = "2026-10-02"
        with self.assertRaises(ValueError):
            enrich_index_returns(returns, levels)

    def test_reason_categories_do_not_change_regimes(self):
        _, regimes, _ = sample()
        row = regimes.iloc[0].to_dict()
        code, _ = explain_unclassified(row)
        self.assertIn("INSUFFICIENT_HISTORY", code)
        self.assertIn("MISSING_INDEX", code)
        row["classification_reason"] = "NO_RULE_MATCH"
        self.assertEqual(explain_unclassified(row)[0], "NO_RULE_MATCH")
        row["classification_reason"] = "DATA_QUALITY"
        self.assertEqual(explain_unclassified(row)[0], "DATA_QUALITY")
        row.update(classification_reason="EARLIER_RULE_NOT_EVALUABLE", breadth_history_count=20,
                   dispersion_history_count=20, aar_history_count=20, liquidity_history_count=20)
        self.assertEqual(explain_unclassified(row)[0], "MISSING_INDEX")
        self.assertEqual(row["regime"], "UNCLASSIFIED")

    def test_raw_points_conflicts_and_wrong_symbols_rejected(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp) / "range"
            folder.mkdir()
            def write(name, close, symbol="VNINDEX"):
                data = {"endpoint": "/api/v3/data/securitiesSummary", "params": {"index": "VNINDEX"},
                        "response": {"data": [{"symbol": symbol, "tradingDate": "2026/10/01", "close": close}]}}
                (folder / name).write_text(json.dumps(data), encoding="utf-8")
            write("HOSE_page1.json", "1700.0")
            self.assertEqual(extract_index_levels(temp).index_points.iloc[0], 1700.)
            write("HOSE_page2.json", "1800.0")
            with self.assertRaises(ValueError):
                extract_index_levels(temp)
            write("HOSE_page2.json", "1700.0", "VN30")
            with self.assertRaises(ValueError):
                extract_index_levels(temp)


class ChartTests(unittest.TestCase):
    def test_two_axes_units_and_unclassified_visible(self):
        data = make_eod_view(*sample())
        charts = eod_figures(data[data.board.eq("HOSE")], "VN-Index")
        self.assertEqual(len(charts), 5)
        self.assertIn("điểm", charts[0].layout.yaxis.title.text)
        self.assertIn("%", charts[0].layout.yaxis2.title.text)
        self.assertEqual(charts[0].data[0].yaxis, "y")
        self.assertEqual(charts[0].data[1].yaxis, "y2")
        self.assertEqual(charts[4].data[0].name, "UNCLASSIFIED")
        self.assertNotIn("Sideways", str(charts[4].to_dict()))

    def test_eod_and_intraday_cannot_be_interchanged(self):
        data = make_eod_view(*sample())
        data["data_mode"] = "INTRADAY"
        with self.assertRaises(ValueError):
            eod_figures(data, "VN-Index")
        with self.assertRaises(ValueError):
            intraday_figure({"source": "SSI_REST_EOD", "series": []})
        chart = intraday_figure({"source": "SSI_WEBSOCKET", "series": []})
        self.assertEqual(chart.layout.meta["data_mode"], "INTRADAY")


if __name__ == "__main__":
    unittest.main()
