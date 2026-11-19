import unittest
import io
from contextlib import redirect_stdout

import numpy as np
import pandas as pd

from src.market_indicators import prepare_market_data


class ReferenceReturnTests(unittest.TestCase):
    def prepare(self, board="UPCOM", percentage=(10., 0.), change=(1000., 0.),
                reference=(10000., 12000.)):
        keys = pd.DataFrame({
            "board": [board, board], "symbol": ["ABC", "ABC"],
            "tradingDate": ["2026-10-01", "2026-10-02"],
        })
        # close is deliberately on a different basis from official priceChange.
        ohlcv = keys.assign(close=[5500., 6000.])
        summary = keys.assign(priceChange=change, priceChangePercentage=percentage,
                              totalMatchValue=[100000., 200000.])
        master = keys.assign(refPrice=reference)
        with redirect_stdout(io.StringIO()):
            return prepare_market_data(ohlcv, summary, master)

    def test_official_reference_for_all_boards(self):
        for board in ("HOSE", "HNX", "UPCOM"):
            with self.subTest(board=board):
                result = self.prepare(board=board)
                self.assertEqual(result.return_validation_status.tolist(), ["MATCH", "MATCH"])
                self.assertEqual(result.direction.tolist(), ["UP", "FLAT"])
                self.assertGreater(result.close_reference_difference.iloc[0], 50)
                self.assertGreater(result.close_to_close_difference.iloc[1], 8)

    def test_missing_changes_are_not_filled_from_close(self):
        result = self.prepare(percentage=(np.nan, np.nan), change=(np.nan, np.nan))
        self.assertTrue(result.return_pct.isna().all())
        self.assertEqual(result.direction.tolist(), ["UNKNOWN", "UNKNOWN"])
        self.assertEqual(result.return_source.tolist(), ["MISSING", "MISSING"])

    def test_fallback_uses_official_change_and_reference(self):
        result = self.prepare(percentage=(np.nan, np.nan), change=(1000., -1200.))
        self.assertEqual(result.return_pct.tolist(), [10., -10.])
        self.assertEqual(result.return_source.tolist(), ["SSI_CHANGE_REFERENCE"] * 2)

    def test_invalid_reference_is_unverified_not_match(self):
        result = self.prepare(reference=(0., np.inf))
        self.assertTrue(result.reference_return_pct.isna().all())
        self.assertEqual(result.return_validation_status.tolist(), ["MISSING_REFERENCE"] * 2)
        self.assertEqual(result.return_source.tolist(), ["SSI", "SSI"])

    def test_missing_percentage_with_invalid_reference_stays_unknown(self):
        result = self.prepare(percentage=(np.nan, np.nan), reference=(0., np.inf))
        self.assertTrue(result.return_pct.isna().all())
        self.assertEqual(result.direction.tolist(), ["UNKNOWN", "UNKNOWN"])
        self.assertEqual(result.return_source.tolist(), ["MISSING", "MISSING"])

    def test_actual_inconsistency_is_flagged(self):
        result = self.prepare(percentage=(11., 0.))
        self.assertEqual(result.return_validation_status.iloc[0], "MISMATCH")

    def test_duplicate_reference_rejected(self):
        keys = pd.DataFrame({"board": ["UPCOM"], "symbol": ["ABC"],
                             "tradingDate": ["2026-10-01"]})
        master = pd.concat([keys.assign(refPrice=10000.)] * 2)
        with self.assertRaises(ValueError):
            prepare_market_data(keys.assign(close=11000.),
                                keys.assign(priceChange=1000., priceChangePercentage=10.,
                                            totalMatchValue=100.), master)


if __name__ == "__main__":
    unittest.main()
