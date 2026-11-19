
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"

summary = pd.read_csv(
    PROCESSED / "securities_summary_full.csv"
)

ohlcv = pd.read_csv(
    PROCESSED / "market_ohlcv_full.csv"
)

keys = ["board", "symbol", "tradingDate"]

print("=== SUMMARY DATA QUALITY ===")
print("Tong ban ghi:", len(summary))
print("So ma:", summary["symbol"].nunique())
print("So ngay:", summary["tradingDate"].nunique())
print("Trung khoa:", summary.duplicated(keys).sum())

print("\n=== MISSING VALUES ===")
print(summary.isna().sum())

missing_change = summary[
    summary["priceChange"].isna()
    | summary["priceChangePercentage"].isna()
]

print("\n=== MISSING PRICE CHANGE ===")
print("So dong thieu:", len(missing_change))
print("So ma bi anh huong:", missing_change["symbol"].nunique())

print("\nTheo san:")
print(
    missing_change.groupby("board").size()
)

print("\n=== OHLCV VS SUMMARY ===")

ohlcv_keys = ohlcv[keys].drop_duplicates()
summary_keys = summary[keys].drop_duplicates()

comparison = ohlcv_keys.merge(
    summary_keys,
    on=keys,
    how="outer",
    indicator=True,
    validate="one_to_one"
)

print(
    comparison["_merge"].value_counts()
)

print("\n=== STATUS COVERAGE ===")

summary["valid_change"] = (
    summary["priceChange"].notna()
    & summary["priceChangePercentage"].notna()
)

coverage = summary.groupby(
    ["tradingDate", "board"]
).agg(
    records=("symbol", "size"),
    valid_change=("valid_change", "sum")
).reset_index()

coverage["coverage_pct"] = (
    coverage["valid_change"]
    / coverage["records"]
    * 100
)

print(coverage.tail(10).to_string(index=False))

output = (
    PROCESSED / "summary_missing_change.csv"
)

missing_change.to_csv(
    output,
    index=False,
    encoding="utf-8-sig"
)

print("\nDa luu:", output)
