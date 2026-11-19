import unittest

import numpy as np
import pandas as pd

from src.money_flow import ICB_LEVEL1_CURRENT, ICB_LEVEL1_LEGACY, attach_legacy_icb_level1, normalize_foreign, aggregate_flows
from scripts.build_money_flow import validate_reconciliation


class MoneyFlowTests(unittest.TestCase):
    def stocks(self):
        frame = pd.DataFrame({
            "board": ["HOSE", "HNX", "UPCOM"], "symbol": ["A", "B", "C"],
            "tradingDate": ["2026-11-17"] * 3, "totalMatchValue": [100., 200., 0.],
            "totalForeignBuyValue": [30., 10., 0.], "totalForeignSellValue": [10., 40., 0.],
            "totalForeignBuy": [3, 1, 0], "totalForeignSell": [1, 4, 0]})
        universe = pd.DataFrame({"symbol": ["A", "B", "C"],
            "icbCode": ["0533", "8355", "8633"], "icbName": ["Oil", "Banks", "Real estate"]})
        return attach_legacy_icb_level1(normalize_foreign(frame), universe)

    def test_current_taxonomy_has_eleven_and_is_separate_from_legacy(self):
        self.assertEqual(len(ICB_LEVEL1_CURRENT), 11)
        self.assertEqual(len(ICB_LEVEL1_LEGACY), 10)
        self.assertEqual(ICB_LEVEL1_CURRENT["35"][0], "Real Estate")
        self.assertEqual(ICB_LEVEL1_CURRENT["30"][0], "Financials")
        self.assertEqual(ICB_LEVEL1_CURRENT["40"][0], "Consumer Discretionary")
        self.assertEqual(ICB_LEVEL1_CURRENT["45"][0], "Consumer Staples")
        self.assertTrue(self.stocks().icb_schema.eq("LEGACY_10_INDUSTRIES").all())

    def test_legacy_level1_keeps_leading_zero_and_financial_real_estate_group(self):
        stocks = self.stocks()
        self.assertEqual(stocks.icb_level1_code.tolist(), ["0001", "8000", "8000"])
        self.assertEqual(stocks.foreign_net_value.tolist(), [20., -30., 0.])

    def test_reconciles_industries_boards_and_shares(self):
        stocks = self.stocks()
        market = aggregate_flows(stocks)
        sectors = aggregate_flows(stocks, True)
        self.assertTrue(validate_reconciliation(stocks, market, sectors))
        all_market = market[market.board.eq("ALL")].iloc[0]
        self.assertEqual(all_market.foreign_net_value, -10.)
        all_sectors = sectors[sectors.board.eq("ALL")]
        self.assertAlmostEqual(all_sectors.turnover_share_pct.sum(), 100.)
        # No turnover on UPCOM: its share must be missing, not an invented zero ratio.
        self.assertTrue(sectors[sectors.board.eq("UPCOM")].turnover_share_pct.isna().all())

    def test_missing_side_excludes_both_sides_from_observed_pair_totals(self):
        stocks = self.stocks()
        stocks.loc[1, "foreign_sell_value"] = np.nan
        market = aggregate_flows(stocks)
        row = market[market.board.eq("ALL")].iloc[0]
        self.assertTrue(pd.isna(row.foreign_net_value))
        self.assertEqual(row.observed_foreign_net_value, 20.)
        self.assertEqual(row.observed_foreign_buy_value, 30.)
        self.assertEqual(row.n_foreign_value_valid, 2)

    def test_invalid_and_missing_values_distinguished_from_real_zero(self):
        frame = pd.DataFrame({"totalForeignBuyValue": [None, "", "garbage", "inf", "-1", "0"],
                              "totalForeignBuy": [0, 0, 0, 0, 1.5, 0]})
        normalized = normalize_foreign(frame)
        self.assertEqual(normalized.foreign_buy_value_status.tolist(),
                         ["MISSING", "MISSING", "INVALID", "INVALID", "INVALID", "VALID"])
        self.assertTrue(pd.isna(normalized.foreign_buy_volume.iloc[4]))
        self.assertTrue(normalized.foreign_net_value.isna().all())

    def test_unknown_sector_kept_in_denominator(self):
        stocks = self.stocks()
        stocks.loc[1, ["icb_level1_code", "icb_level1_name"]] = ["UNKNOWN", "Chưa xác định"]
        sectors = aggregate_flows(stocks, True)
        oil = sectors[sectors.board.eq("ALL") & sectors.icb_level1_code.eq("0001")].iloc[0]
        self.assertAlmostEqual(oil.turnover_share_pct, 100 / 3)
        self.assertTrue(validate_reconciliation(stocks, aggregate_flows(stocks), sectors))

    def test_duplicate_stock_keys_fail(self):
        stocks = self.stocks()
        with self.assertRaises(ValueError):
            aggregate_flows(pd.concat([stocks, stocks.iloc[:1]]))

    def test_partial_turnover_does_not_publish_complete_share(self):
        stocks = self.stocks()
        stocks.loc[0, "totalMatchValue"] = np.nan
        sectors = aggregate_flows(stocks, True)
        self.assertTrue(sectors[sectors.board.eq("ALL")].turnover_share_pct.isna().all())


if __name__ == "__main__":
    unittest.main()
