import unittest

import numpy as np
import pandas as pd

from src.market_indicators import calculate_one_day, calculate_market_indicators


def panel(values, boards=None):
    values = np.asarray(values, dtype=float)
    return pd.DataFrame({
        "board": boards if boards is not None else ["HOSE"] * len(values),
        "tradingDate": pd.Timestamp("2026-10-01"),
        "return_pct": values,
        "direction": np.select([values > 0, values < 0, values == 0],
                               ["UP", "DOWN", "FLAT"], default="UNKNOWN"),
        "totalMatchValue": 100.,
    })


class DispersionTests(unittest.TestCase):
    def test_known_population_dispersion(self):
        # {-2, 0, 2}: mean=0, population variance=8/3, not sample variance=4.
        result = calculate_one_day(panel([-2, 0, 2]))
        self.assertAlmostEqual(result.return_dispersion_pct, np.sqrt(8 / 3))
        self.assertAlmostEqual(result.avg_absolute_return_pct, 4 / 3)

    def test_same_aar_can_have_different_dispersion(self):
        same_direction = calculate_one_day(panel([2, 2]))
        opposite_directions = calculate_one_day(panel([-2, 2]))
        self.assertEqual(same_direction.avg_absolute_return_pct, 2)
        self.assertEqual(opposite_directions.avg_absolute_return_pct, 2)
        self.assertEqual(same_direction.return_dispersion_pct, 0)
        self.assertEqual(opposite_directions.return_dispersion_pct, 2)

    def test_shift_invariance_and_scale(self):
        original = calculate_one_day(panel([-2, 0, 2])).return_dispersion_pct
        self.assertAlmostEqual(calculate_one_day(panel([8, 10, 12])).return_dispersion_pct, original)
        self.assertAlmostEqual(calculate_one_day(panel([-6, 0, 6])).return_dispersion_pct, 3 * original)

    def test_missing_and_nonfinite_excluded(self):
        result = calculate_one_day(panel([-2, 2, np.nan, np.inf]))
        self.assertEqual(result.n_valid, 2)
        self.assertEqual(result.return_dispersion_pct, 2)
        self.assertEqual(result.coverage_pct, 50)

    def test_single_and_no_valid_stock(self):
        self.assertEqual(calculate_one_day(panel([3])).return_dispersion_pct, 0)
        self.assertTrue(pd.isna(calculate_one_day(panel([np.nan])).return_dispersion_pct))

    def test_all_is_pooled_not_average_of_boards(self):
        daily = calculate_market_indicators(panel([-2, -2, 2, 2], ["HOSE", "HOSE", "UPCOM", "UPCOM"]))
        values = daily.set_index("board").return_dispersion_pct
        self.assertEqual(values["HOSE"], 0)
        self.assertEqual(values["UPCOM"], 0)
        self.assertEqual(values["ALL"], 2)


if __name__ == "__main__":
    unittest.main()
