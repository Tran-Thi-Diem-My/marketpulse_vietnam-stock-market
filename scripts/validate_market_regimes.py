"""Validate Layer 2 output and historical feature alignment on actual data."""
from dataclasses import asdict
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.market_regime_classifier import RegimeConfig, REGIMES, prepare_regime_features, classify_market_regimes
from src.eod_active import processed_dir
from src.eod_sync.core import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--report', type=Path, default=ROOT / 'report/market_regime_validation_current.json')
    args = parser.parse_args()
    folder = args.data_dir or processed_dir(ROOT)
    metadata = json.loads((folder / "market_regime_methodology.json").read_text(encoding="utf-8"))
    cfg = RegimeConfig(**metadata["config"])
    daily = pd.read_csv(folder / "market_indicators_daily.csv", parse_dates=["tradingDate"])
    stock = pd.read_csv(folder / "market_stock_daily.csv", parse_dates=["tradingDate"])
    index_path = folder / "market_index_returns.csv"
    index = pd.read_csv(index_path, parse_dates=["tradingDate"]) if index_path.exists() else None
    result = pd.read_csv(folder / "market_regimes_daily.csv", parse_dates=["tradingDate"])
    assert len(result) == len(daily)
    assert not result.duplicated(["board", "tradingDate"]).any()
    assert result.regime.isin([*REGIMES, "UNCLASSIFIED"]).all()
    assert result[result.quality_pass.eq(False)].regime.eq("UNCLASSIFIED").all()
    for row in result.itertuples(index=False):
        if row.regime != "UNCLASSIFIED":
            assert getattr(row, "candidate_" + row.regime.lower()) == "MATCH"
            for earlier in REGIMES[:REGIMES.index(row.regime)]:
                assert getattr(row, "candidate_" + earlier.lower()) == "NO_MATCH"
        if row.regime == "NARROW_RALLY":
            assert row.index_return_pct > 0
    # Exact same past rows must be produced when future data is withheld.
    checked_prefixes = 0
    full = prepare_regime_features(daily, stock, index, cfg)
    full_labels = classify_market_regimes(full, cfg)
    pd.testing.assert_frame_equal(result.sort_values(['board','tradingDate']).reset_index(drop=True)[full_labels.columns],
                                  full_labels.replace('', np.nan), check_dtype=False, rtol=1e-10, atol=1e-10)
    all_dates = sorted(daily.tradingDate.unique())
    if len(all_dates) <= 60:
        prefix_dates = all_dates
    else:
        # Cover warm-up boundaries and distant endpoints without 250 redundant rebuilds.
        positions = {0, cfg.min_history - 1, cfg.min_history, cfg.min_history + 1,
                     len(all_dates) // 2, len(all_dates) - 2, len(all_dates) - 1}
        prefix_dates = [all_dates[i] for i in sorted(positions) if i < len(all_dates)]
    for date in prefix_dates:
        before = prepare_regime_features(daily[daily.tradingDate <= date], stock[stock.tradingDate <= date],
                                         index[index.tradingDate <= date] if index is not None else None, cfg)
        classified = classify_market_regimes(before, cfg)
        pd.testing.assert_frame_equal(classified, full_labels[full_labels.tradingDate <= date].reset_index(drop=True))
        checked_prefixes += 1
    # Independently compare rolling feature values to raw preceding observations.
    for board, group in full.groupby("board"):
        group = group.sort_values("tradingDate").reset_index(drop=True)
        for i, row in group.iterrows():
            past = group.iloc[max(0, i - cfg.history_window):i]
            eligible = past[past.coverage_pct.ge(cfg.min_coverage_pct) & past.n_valid.ge(cfg.min_valid_stocks)]
            for col, prefix in (("net_breadth_pct", "breadth"), ("return_dispersion_pct", "dispersion"),
                                ("avg_absolute_return_pct", "aar")):
                values = eligible[col].dropna()
                expected = values.quantile(cfg.high_quantile) if len(values) >= cfg.min_history else np.nan
                assert np.isclose(row[f"{prefix}_q75"], expected, equal_nan=True)
            prior20 = group.total_trading_value.iloc[max(0, i - 20):i]
            expected = prior20.mean() if len(prior20) == 20 and prior20.notna().all() else np.nan
            assert np.isclose(row.liquidity_ma20_previous, expected, equal_nan=True)
    report = {"rows": len(result), "historical_prefixes_checked": checked_prefixes,
              "validated_data_dir": str(folder.resolve()),
              "regimes_sha256": digest(folder / 'market_regimes_daily.csv'),
              "features_sha256": digest(folder / 'market_regime_features.csv'),
              "total_sessions": len(all_dates), "prefix_check_mode": "all" if len(all_dates) <= 60 else "sampled warm-up/middle/end boundaries",
              "no_future_leakage": True, "priority_and_quality_checks": "passed",
              "independent_rolling_feature_checks": "passed", "config": asdict(cfg),
              "label_counts": result.regime.value_counts().to_dict()}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
