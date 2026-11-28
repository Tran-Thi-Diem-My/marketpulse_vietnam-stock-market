import unittest

import numpy as np
import pandas as pd

from src.market_regime_classifier import (
    RegimeConfig, classify_one, prepare_regime_features, classify_market_regimes,
)


def feature(**updates):
    result = dict(net_breadth_pct=0., median_return_pct=0., ew_return_pct=0.,
                  ad_ratio=1., avg_absolute_return_pct=2., return_dispersion_pct=3.,
                  up_value=100., down_value=100., net_breadth_ma5=0., ad_line_change_5=0.,
                  coverage_pct=100., n_valid=100, index_return_pct=-0.5,
                  breadth_q25=-10., breadth_q75=10., dispersion_q25=1., dispersion_q75=4.,
                  aar_q25=1., aar_q75=3., liquidity_ratio_20=1., breadth_sign_changes_5=0.)
    result.update(updates)
    return result


def history(count=26):
    dates = pd.bdate_range("2026-10-01", periods=count)
    rows, stocks = [], []
    for board, offset in (("HOSE", 0), ("UPCOM", 100)):
        for i, date in enumerate(dates):
            rows.append(dict(board=board, tradingDate=date, net_breadth_pct=float(i + offset),
                             median_return_pct=.2, ew_return_pct=.3, ad_ratio=2.,
                             avg_absolute_return_pct=2. + i / 100, return_dispersion_pct=3. + i / 100,
                             up_value=100., down_value=50., net_breadth_ma5=2., ad_line=i * 10.,
                             coverage_pct=100., n_valid=100))
            stocks.append(dict(board=board, tradingDate=date, symbol="ABC", return_pct=np.nan,
                               totalMatchValue=100. + i))
    return pd.DataFrame(rows), pd.DataFrame(stocks)


class RuleTests(unittest.TestCase):
    def test_broad_rally_even_with_high_dispersion(self):
        row = feature(net_breadth_pct=30, median_return_pct=.5, ew_return_pct=.6, return_dispersion_pct=9)
        self.assertEqual(classify_one(row)["regime"], "BROAD_RALLY")

    def test_broad_sell_even_with_low_aar_dispersion(self):
        row = feature(net_breadth_pct=-30, median_return_pct=-.5, ew_return_pct=-.6,
                      avg_absolute_return_pct=.5, return_dispersion_pct=.6)
        self.assertEqual(classify_one(row)["regime"], "BROAD_SELL_OFF")

    def test_narrow_priority_over_sell(self):
        row = feature(index_return_pct=1, net_breadth_pct=-30, median_return_pct=-.5, ew_return_pct=-.6)
        result = classify_one(row)
        self.assertEqual(result["regime"], "NARROW_RALLY")
        self.assertIn("BROAD_SELL_OFF", result["matched_rules"])

    def test_narrow_without_quantile_history(self):
        row = feature(index_return_pct=1, net_breadth_pct=-2, breadth_q25=np.nan, breadth_q75=np.nan)
        self.assertEqual(classify_one(row)["regime"], "NARROW_RALLY")

    def test_choppy_single_day_and_temporal_evidence(self):
        row = feature(return_dispersion_pct=5, breadth_sign_changes_5=0)
        self.assertEqual(classify_one(row)["regime"], "CHOPPY")
        self.assertFalse(classify_one(row)["choppy_temporal_confirmed"])
        row["breadth_sign_changes_5"] = 2
        self.assertTrue(classify_one(row)["choppy_temporal_confirmed"])

    def test_choppy_direction_conflict(self):
        row = feature(net_breadth_pct=8, ew_return_pct=-.3, return_dispersion_pct=5)
        self.assertEqual(classify_one(row)["regime"], "CHOPPY")

    def test_quiet_primary(self):
        row = feature(avg_absolute_return_pct=.5, return_dispersion_pct=.5, liquidity_ratio_20=.7)
        self.assertEqual(classify_one(row)["regime"], "QUIET")

    def test_strict_quantile_and_liquidity_boundaries(self):
        self.assertEqual(classify_one(feature(net_breadth_pct=10, median_return_pct=.2, ew_return_pct=.3))["regime"], "UNCLASSIFIED")
        row = feature(avg_absolute_return_pct=.5, return_dispersion_pct=.5, liquidity_ratio_20=.8)
        self.assertEqual(classify_one(row)["regime"], "UNCLASSIFIED")

    def test_sign_guard_when_all_history_positive(self):
        row = feature(net_breadth_pct=1, median_return_pct=-.1, ew_return_pct=-.2, breadth_q25=5)
        self.assertNotEqual(classify_one(row)["regime"], "BROAD_SELL_OFF")

    def test_quality_gate(self):
        for cov in (94, 101, np.nan):
            self.assertEqual(classify_one(feature(coverage_pct=cov))["classification_reason"], "DATA_QUALITY")

    def test_missing_index_does_not_silently_exclude_narrow(self):
        row = feature(index_return_pct=np.nan, return_dispersion_pct=5)
        result = classify_one(row)
        self.assertEqual(result["regime"], "UNCLASSIFIED")
        self.assertEqual(result["candidate_narrow_rally"], "NOT_EVALUABLE")
        self.assertEqual(result["candidate_choppy"], "MATCH")

    def test_missing_index_can_rule_out_narrow_with_broad_positive_signals(self):
        row = feature(index_return_pct=np.nan, net_breadth_pct=30, median_return_pct=.5, ew_return_pct=.6)
        self.assertEqual(classify_one(row)["regime"], "BROAD_RALLY")

    def test_no_equal_weight_probability_or_forced_label(self):
        result = classify_one(feature())
        self.assertEqual(result["regime"], "UNCLASSIFIED")
        self.assertNotIn("confidence_probability", result)

    def test_missing_optional_confirmation_is_not_failure(self):
        row = feature(net_breadth_pct=30, median_return_pct=.5, ew_return_pct=.6, ad_ratio=np.nan)
        result = classify_one(row)
        self.assertEqual(result["regime"], "BROAD_RALLY")
        self.assertIn("ad_ratio_above_one", result["unavailable_confirmation_signals"])
        self.assertNotIn("ad_ratio", result["contradicting_signals"])


class FeatureTests(unittest.TestCase):
    def test_lagged_thresholds_no_future_leakage(self):
        daily, stock = history()
        cfg = RegimeConfig(history_window=3, min_history=3)
        full = prepare_regime_features(daily, stock, config=cfg)
        cut = daily.tradingDate.sort_values().unique()[21]
        prefix = prepare_regime_features(daily[daily.tradingDate <= cut], stock[stock.tradingDate <= cut], config=cfg)
        pd.testing.assert_frame_equal(full[full.tradingDate <= cut].reset_index(drop=True), prefix)
        hose = full[full.board.eq("HOSE")].reset_index(drop=True)
        self.assertTrue(pd.isna(hose.breadth_q75.iloc[2]))
        self.assertEqual(hose.breadth_q75.iloc[3], 1.5)  # previous {0,1,2}, excluding current=3
        self.assertAlmostEqual(hose.liquidity_ratio_20.iloc[20], 120 / 109.5)
        self.assertTrue(pd.isna(hose.liquidity_ratio_20.iloc[19]))
        self.assertEqual(hose.ad_line_change_5.iloc[5], 50)

    def test_all_value_includes_unknown_returns_and_board_isolation(self):
        daily, stock = history()
        # ALL is optional in this synthetic daily input; production includes it.
        extra = daily[daily.board.eq("HOSE")].copy()
        extra["board"] = "ALL"
        result = prepare_regime_features(pd.concat([daily, extra]), stock)
        first = result[result.tradingDate.eq(result.tradingDate.min())].set_index("board")
        self.assertEqual(first.loc["ALL", "total_trading_value"], 200)
        self.assertEqual(first.loc["HOSE", "total_trading_value"], 100)
        self.assertTrue(result.index_return_pct.isna().all())

    def test_missing_value_not_filled_with_zero(self):
        daily, stock = history()
        stock.loc[0, "totalMatchValue"] = np.nan
        result = prepare_regime_features(daily, stock)
        self.assertTrue(pd.isna(result.loc[0, "total_trading_value"]))

    def test_all_benchmark_is_same_day_hose_reference_and_keeps_all_indicators(self):
        daily, stock = history()
        extra = daily[daily.board.eq('HOSE')].copy()
        extra['board'] = 'ALL'
        extra['net_breadth_pct'] = -17.
        combined = pd.concat([daily, extra], ignore_index=True)
        dates = sorted(daily.tradingDate.unique())
        index = pd.DataFrame({'board': 'HOSE', 'tradingDate': dates, 'index_symbol': 'VNINDEX',
                              'index_return_pct': [float(i) for i in range(len(dates))]})
        index = index[index.tradingDate.ne(dates[2])]
        before = combined.copy(deep=True)
        result = prepare_regime_features(combined, stock, index)
        all_rows = result[result.board.eq('ALL')].sort_values('tradingDate')
        self.assertTrue(all_rows.net_breadth_pct.eq(-17).all())
        self.assertEqual(all_rows.iloc[-1].index_return_pct, 25.)
        self.assertTrue(pd.isna(all_rows.iloc[2].index_return_pct))
        self.assertTrue(all_rows.benchmark_board.eq('HOSE').all())
        self.assertTrue(all_rows.indicator_scope.eq('HOSE+HNX+UPCOM').all())
        pd.testing.assert_frame_equal(before, combined)

    def test_conflicting_or_wrong_all_reference_is_rejected(self):
        daily, stock = history()
        extra = daily[daily.board.eq('HOSE')].assign(board='ALL')
        daily = pd.concat([daily, extra], ignore_index=True)
        index = pd.DataFrame([{'board': 'HOSE', 'tradingDate': daily.tradingDate.min(), 'index_symbol': 'VNINDEX', 'index_return_pct': 1.},
                              {'board': 'ALL', 'tradingDate': daily.tradingDate.min(), 'index_symbol': 'VNINDEX', 'index_return_pct': 2.}])
        with self.assertRaisesRegex(ValueError, 'Conflicting ALL'): prepare_regime_features(daily, stock, index)
        index = index[index.board.eq('HOSE')].assign(index_symbol='HNXINDEX')
        with self.assertRaisesRegex(ValueError, 'requires HOSE VNINDEX'): prepare_regime_features(daily, stock, index)

    def test_sign_reversals_five_observations(self):
        daily, stock = history()
        daily.loc[daily.board.eq("HOSE"), "net_breadth_pct"] = [-1, 1, -1, 0, 1] + [1] * 21
        result = prepare_regime_features(daily, stock)
        hose = result[result.board.eq("HOSE")].reset_index(drop=True)
        self.assertTrue(pd.isna(hose.breadth_sign_changes_5.iloc[3]))
        self.assertEqual(hose.breadth_sign_changes_5.iloc[4], 2)

    def test_duplicate_inputs_rejected(self):
        daily, stock = history()
        with self.assertRaises(ValueError):
            prepare_regime_features(pd.concat([daily, daily.iloc[:1]]), stock)

    def test_low_coverage_not_used_to_calibrate(self):
        daily, stock = history()
        daily.loc[daily.board.eq("HOSE") & daily.tradingDate.eq(daily.tradingDate.min()), "coverage_pct"] = 50
        cfg = RegimeConfig(history_window=3, min_history=3)
        result = prepare_regime_features(daily, stock, config=cfg)
        hose = result[result.board.eq("HOSE")].reset_index(drop=True)
        self.assertTrue(pd.isna(hose.breadth_q75.iloc[3]))


if __name__ == "__main__":
    unittest.main()
