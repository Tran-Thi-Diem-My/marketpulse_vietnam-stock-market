"""Independent arithmetic checks for the daily cross-sectional dispersion."""
from pathlib import Path
import json

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data/processed"
OUT = PROCESSED / "dispersion_research"


def main():
    stock = pd.read_csv(PROCESSED / "market_stock_daily.csv", parse_dates=["tradingDate"])
    daily = pd.read_csv(PROCESSED / "market_indicators_daily.csv", parse_dates=["tradingDate"])
    assert not daily.duplicated(["board", "tradingDate"]).any()
    rows = []
    for item in daily.itertuples(index=False):
        subset = stock[stock.tradingDate.eq(item.tradingDate)]
        if item.board != "ALL":
            subset = subset[subset.board.eq(item.board)]
        values = subset.return_pct.to_numpy(dtype=float)
        values = values[np.isfinite(values)]
        n = len(values)
        # Compute from the definition, without using pandas.std.
        mean = sum(values) / n if n else np.nan
        variance = sum((value - mean) ** 2 for value in values) / n if n else np.nan
        expected = np.sqrt(variance)
        second_moment = sum(value ** 2 for value in values) / n if n else np.nan
        assert n == item.n_valid
        assert np.isclose(item.return_dispersion_pct, expected, rtol=1e-10, atol=1e-10, equal_nan=True)
        assert np.isclose(item.return_dispersion_pct ** 2 + item.ew_return_pct ** 2,
                          second_moment, rtol=1e-10, atol=1e-10, equal_nan=True)
        if n:
            assert np.isfinite(item.return_dispersion_pct) and item.return_dispersion_pct >= 0
            assert item.avg_absolute_return_pct ** 2 <= second_moment + 1e-10
        rows.append({"board": item.board, "tradingDate": item.tradingDate, "n_valid": n,
                     "expected_dispersion": expected, "actual_dispersion": item.return_dispersion_pct,
                     "absolute_error": abs(item.return_dispersion_pct - expected),
                     "second_moment_identity_error": abs(item.return_dispersion_pct ** 2 + item.ew_return_pct ** 2 - second_moment)})
    OUT.mkdir(parents=True, exist_ok=True)
    checks = pd.DataFrame(rows)
    checks.to_csv(OUT / "formula_validation.csv", index=False, encoding="utf-8-sig")
    baseline_path = OUT / "market_indicators_before_dispersion.csv"
    baseline_status = "not available"
    if baseline_path.exists():
        baseline = pd.read_csv(baseline_path, parse_dates=["tradingDate"])
        order = ["board", "tradingDate"]
        original_keys = baseline[order].sort_values(order).reset_index(drop=True)
        current_keys = daily[order].sort_values(order).reset_index(drop=True)
        if original_keys.equals(current_keys):
            pd.testing.assert_frame_equal(
                baseline.sort_values(order).reset_index(drop=True),
                daily[baseline.columns].sort_values(order).reset_index(drop=True),
                check_dtype=False, check_exact=False, rtol=1e-10, atol=1e-10)
            baseline_status = "all previous columns unchanged"
        else:
            baseline_status = "not comparable: history scope changed; original baseline retained"
    result = {"validated_rows": len(checks), "max_absolute_error": float(checks.absolute_error.max()),
              "max_second_moment_identity_error": float(checks.second_moment_identity_error.max()),
              "baseline_comparison": baseline_status, "unknown_stock_rows": int(stock.return_pct.isna().sum())}
    (OUT / "formula_validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
