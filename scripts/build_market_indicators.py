
from pathlib import Path
import json
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.market_indicators import (
    OFFICIAL_RETURN_METHOD,
    prepare_market_data,
    calculate_market_indicators
)

RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
PROCESSED.mkdir(parents=True, exist_ok=True)

ohlcv_path = PROCESSED / "market_ohlcv_full.csv"
summary_path = PROCESSED / "securities_summary_full.csv"

# 1. Đọc dữ liệu SSI
ohlcv = pd.read_csv(ohlcv_path)
summary = pd.read_csv(summary_path)
masterdata = pd.read_csv(RAW / "masterdata.csv")

print("OHLCV:", ohlcv.shape)
print("SUMMARY:", summary.shape)
print("Official return method:", OFFICIAL_RETURN_METHOD)

# 2. Chuẩn hóa và ghép
stock_data = prepare_market_data(ohlcv, summary, masterdata)

# 3. Tính 9 chỉ báo Tầng 1, gồm Return Dispersion
indicators = calculate_market_indicators(stock_data)

# 4. Xuất dữ liệu
stock_data.to_csv(
    PROCESSED / "market_stock_daily.csv",
    index=False,
    encoding="utf-8-sig"
)

indicators.to_csv(
    PROCESSED / "market_indicators_daily.csv",
    index=False,
    encoding="utf-8-sig"
)

# Coverage theo số bản ghi trong toàn kỳ; khác trung bình coverage theo phiên.
coverage = stock_data.groupby("board").agg(
    n_total=("symbol", "size"), n_valid=("return_pct", "count")
)
coverage.loc["ALL"] = [len(stock_data), stock_data["return_pct"].notna().sum()]
coverage["n_unknown"] = coverage["n_total"] - coverage["n_valid"]
coverage["coverage_pct"] = coverage["n_valid"] / coverage["n_total"] * 100
coverage["return_method"] = OFFICIAL_RETURN_METHOD
coverage.to_csv(PROCESSED / "market_return_coverage.csv", encoding="utf-8-sig")

metadata = {
    "official_return_method": OFFICIAL_RETURN_METHOD,
    "primary_source": "securitiesSummary.priceChangePercentage",
    "fallback": "priceChange / refPrice * 100",
    "fallback_conditions": ["SSI percentage missing or nonfinite",
                            "finite priceChange", "finite positive same-key masterdata refPrice",
                            "finite calculated percentage"],
    "missing_policy": "MISSING/UNKNOWN; excluded from valid-change denominator; report coverage",
    "close_usage": "diagnostics only; never used to fill missing returns",
    "interpretation": "SSI price-change percentage; not assumed to be dividend-adjusted total return",
    "known_limitation": "Daily close and intraday/reference prices have different bases in audited samples; exact adjustment semantics remain unconfirmed",
    "rows": len(stock_data),
    "unknown_rows": int(stock_data["return_pct"].isna().sum()),
    "indicator_count": 9,
    "return_dispersion": {
        "column": "return_dispersion_pct", "definition": "cross-sectional population standard deviation",
        "ddof": 0, "unit": "percentage points", "weighting": "equal per valid stock",
        "empty_group": "missing", "single_valid_stock": 0,
        "ALL": "pooled stock observations, not average of exchange dispersions",
    },
}
(PROCESSED / "market_indicator_methodology.json").write_text(
    json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
)

# 5. Kiểm tra kết quả
print("\n=== DATA QUALITY ===")
print("Stock rows:", len(stock_data))
print("Missing return:", stock_data["return_pct"].isna().sum())
print("Return sources:")
print(stock_data["return_source"].value_counts())
print("\n=== FULL-PERIOD RECORD COVERAGE ===")
print(coverage.to_string())

print("\n=== INDICATOR COVERAGE ===")
print(
    indicators.groupby("board").agg(
        sessions=("tradingDate", "nunique"),
        avg_coverage=("coverage_pct", "mean"),
        latest_date=("tradingDate", "max")
    )
)

print("\n=== LATEST MARKET INDICATORS ===")
latest = (
    indicators[indicators["board"] == "ALL"]
    .sort_values("tradingDate")
    .tail(5)
)

columns = [
    "tradingDate",
    "net_breadth_pct",
    "median_return_pct",
    "ew_return_pct",
    "ad_ratio",
    "avg_absolute_return_pct",
    "return_dispersion_pct",
    "net_breadth_ma5",
    "ad_line"
]

print(latest[columns].to_string(index=False))

print("\n=== VALIDATION ===")
assert (
    indicators["n_up"]
    + indicators["n_down"]
    + indicators["n_flat"]
    == indicators["n_valid"]
).all()

assert (
    indicators["n_valid"] <= indicators["n_total"]
).all()

assert (
    indicators["net_breadth_pct"].dropna().between(-100, 100)
).all()

print("Basic validation passed.")
print("Output:", PROCESSED / "market_indicators_daily.csv")
