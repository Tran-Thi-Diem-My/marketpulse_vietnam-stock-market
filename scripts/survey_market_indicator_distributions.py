"""Describe daily indicators in the available history; does not calibrate regime rules."""
import os
import argparse
from pathlib import Path
import itertools

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed/dispersion_research"
OUT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(OUT / "matplotlib_cache"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

METRICS = {"return_dispersion_pct": "Return Dispersion (pp)",
           "avg_absolute_return_pct": "Average Absolute Return (%)",
           "net_breadth_pct": "Net Breadth (%)"}
BOARDS = ["ALL", "HOSE", "HNX", "UPCOM"]


def save(frame, filename):
    frame.to_csv(OUT / filename, index=False, encoding="utf-8-sig")


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    daily = pd.read_csv(ROOT / "data/processed/market_indicators_daily.csv", parse_dates=["tradingDate"])
    sessions = daily.tradingDate.nunique()
    if args.output_dir:
        OUT = args.output_dir
    elif sessions > 32:
        OUT = OUT / f"{sessions}_sessions"
    OUT.mkdir(parents=True, exist_ok=True)
    assert not daily.duplicated(["board", "tradingDate"]).any()
    statistics, extremes, correlations, ranks, outliers = [], [], [], [], []
    for board in BOARDS:
        group = daily[daily.board.eq(board)].sort_values("tradingDate")
        for metric in METRICS:
            values = group[metric].dropna()
            q = values.quantile([.05, .1, .25, .5, .75, .9, .95], interpolation="linear")
            iqr = q.loc[.75] - q.loc[.25]
            statistics.append({"board": board, "indicator": metric, "sessions": len(group),
                               "valid_sessions": len(values), "missing_sessions": int(group[metric].isna().sum()),
                               "mean": values.mean(), "temporal_sample_std": values.std(ddof=1),
                               "min": values.min(), **{f"p{round(p * 100):02d}": v for p, v in q.items()},
                               "max": values.max(), "iqr": iqr, "skewness": values.skew(),
                               "excess_kurtosis": values.kurt(), "start": group.tradingDate.min(),
                               "end": group.tradingDate.max(), "min_stock_coverage_pct": group.coverage_pct.min(),
                               "min_n_valid": group.n_valid.min(), "max_n_valid": group.n_valid.max()})
            for side, picked in [("low", group.nsmallest(3, metric)), ("high", group.nlargest(3, metric))]:
                for row in picked.itertuples(index=False):
                    extremes.append({"board": board, "indicator": metric, "side": side,
                                     "tradingDate": row.tradingDate, "value": getattr(row, metric),
                                     "n_valid": row.n_valid, "coverage_pct": row.coverage_pct})
            ranked = group[["board", "tradingDate", metric]].rename(columns={metric: "value"}).copy()
            ranked["indicator"] = metric
            ranked["in_sample_percentile_rank"] = group[metric].rank(method="average", pct=True) * 100
            ranks.append(ranked)
            flagged = group[(group[metric] < q.loc[.25] - 1.5 * iqr)
                            | (group[metric] > q.loc[.75] + 1.5 * iqr)]
            for row in flagged.itertuples(index=False):
                outliers.append({"board": board, "indicator": metric, "tradingDate": row.tradingDate,
                                 "value": getattr(row, metric), "lower_fence": q.loc[.25] - 1.5 * iqr,
                                 "upper_fence": q.loc[.75] + 1.5 * iqr})
        for left, right in itertools.combinations(METRICS, 2):
            pair = group[[left, right]].dropna()
            correlations.append({"board": board, "left": left, "right": right, "n_pairs": len(pair),
                                 "pearson": pair[left].corr(pair[right]),
                                 "spearman": pair[left].rank().corr(pair[right].rank())})
    stats = pd.DataFrame(statistics)
    save(stats, "distribution_summary.csv")
    save(pd.DataFrame(extremes), "extreme_sessions.csv")
    save(pd.DataFrame(correlations), "correlations.csv")
    save(pd.concat(ranks, ignore_index=True), "in_sample_percentile_ranks.csv")
    save(pd.DataFrame(outliers, columns=["board", "indicator", "tradingDate", "value", "lower_fence", "upper_fence"]), "iqr_flags.csv")
    save(daily[["board", "tradingDate", "n_total", "n_valid", "coverage_pct", *METRICS]], "daily_survey_input.csv")

    # Never pool ALL with exchange observations as independent dates.
    fig, axes = plt.subplots(4, 3, figsize=(15, 13), constrained_layout=True)
    for i, board in enumerate(BOARDS):
        group = daily[daily.board.eq(board)]
        for j, (metric, label) in enumerate(METRICS.items()):
            ax = axes[i, j]
            values = group[metric].dropna()
            ax.hist(values, bins="fd", color="#247ba0", alpha=.8, edgecolor="white")
            ax.axvline(values.median(), color="#b23a48", label="Median")
            ax.set(title=f"{board} | n={len(values)}", xlabel=label, ylabel="Sessions")
            ax.grid(axis="y", alpha=.2)
    fig.suptitle("Available-history distributions | descriptive, not regime thresholds")
    fig.savefig(OUT / "distributions.png", dpi=160)
    fig.savefig(OUT / "distributions.svg")
    plt.close(fig)

    fig, axes = plt.subplots(4, 3, figsize=(15, 13), constrained_layout=True)
    for i, board in enumerate(BOARDS):
        group = daily[daily.board.eq(board)].sort_values("tradingDate")
        for j, (metric, label) in enumerate(METRICS.items()):
            axes[i, j].plot(group.tradingDate, group[metric], marker=".", color="#247ba0")
            axes[i, j].set(title=board, ylabel=label)
            axes[i, j].tick_params(axis="x", labelrotation=35, labelsize=8)
            axes[i, j].grid(alpha=.2)
    fig.suptitle("Daily indicators | current_reference_fallback")
    fig.savefig(OUT / "time_series.png", dpi=160)
    plt.close(fig)

    fig, axes = plt.subplots(1, 4, figsize=(16, 4), constrained_layout=True)
    for ax, board in zip(axes, BOARDS):
        group = daily[daily.board.eq(board)]
        scatter = ax.scatter(group.avg_absolute_return_pct, group.return_dispersion_pct,
                             c=group.net_breadth_pct, cmap="RdYlGn", vmin=-100, vmax=100,
                             edgecolors="#333333", linewidths=.3)
        ax.set(title=board, xlabel="AAR (%)", ylabel="Dispersion (pp)")
        ax.grid(alpha=.2)
    fig.colorbar(scatter, ax=axes, label="Net Breadth (%)", shrink=.8)
    fig.savefig(OUT / "aar_dispersion_scatter.png", dpi=160)
    plt.close(fig)
    print(stats[["board", "indicator", "valid_sessions", "min", "p25", "p50", "p75", "max"]].to_string(index=False))
    print("\nCorrelations:\n", pd.DataFrame(correlations).to_string(index=False))
    print("\nOutputs:", OUT)


if __name__ == "__main__":
    main()
