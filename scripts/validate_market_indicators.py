
from pathlib import Path
import sys
import pandas as pd
import numpy as np

# =====================================================
# 0. ĐỌC DỮ LIỆU ĐÃ XỬ LÝ
# =====================================================

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.market_indicators import add_return_diagnostics

PROCESSED = ROOT / "data" / "processed"

stock_path = PROCESSED / "market_stock_daily.csv"
indicators_path = PROCESSED / "market_indicators_daily.csv"

stock_data = pd.read_csv(
    stock_path,
    parse_dates=["tradingDate"]
)

indicators = pd.read_csv(
    indicators_path,
    parse_dates=["tradingDate"]
)

print("=" * 60)
print("MARKET INDICATORS - VALIDATION REPORT")
print("=" * 60)

print("\nStock records:", len(stock_data))
print("Indicator records:", len(indicators))


# =====================================================
# 1. KIỂM TRA BẢN GHI THIẾU LỢI SUẤT
# =====================================================

print("\n" + "=" * 60)
print("CHECK 1 - MISSING RETURNS")
print("=" * 60)

missing = stock_data[
    stock_data["return_source"] == "MISSING"
].copy()

columns = [
    "board",
    "symbol",
    "tradingDate",
    "close",
    "priceChangePercentage"
]

print("\nTotal missing:", len(missing))

print("\nMissing records:")
print(missing[columns].to_string(index=False))

print("\nMissing by board:")
print(missing.groupby("board").size())

print("\nMissing by trading date:")
print(missing.groupby("tradingDate").size())

print("\nReturn source distribution:")
print(stock_data["return_source"].value_counts())


# =====================================================
# 2. SO SÁNH LỢI SUẤT SSI VỚI LỢI SUẤT TỰ TÍNH
# =====================================================

print("\n" + "=" * 60)
print("CHECK 2 - RETURN CONSISTENCY")
print("=" * 60)

threshold = 0.1
df_check = add_return_diagnostics(stock_data, threshold=threshold)

print("\nSSI consistency: priceChange / official refPrice * 100")
print("This is internal consistency, not independent price verification.")
print(df_check.groupby(["board", "return_validation_status"]).size().to_string())
print("\nSeparate price-basis diagnostics (not automatic data errors):")
for name in ("close_to_close_difference", "close_reference_difference"):
    print("\n" + name)
    print(df_check.groupby("board")[name].agg(
        checked="count", above_threshold=lambda s: s.gt(threshold).sum()
    ).to_string())

valid_check = df_check.dropna(
    subset=["return_difference"]
)

print("\nReturn difference statistics:")
print(valid_check["return_difference"].describe())

high_diff = valid_check[
    valid_check["return_difference"] > threshold
].copy()

print("\nNumber of records with difference > 0.1 pp:")
print(len(high_diff))

print("\nPercentage of records with large difference:")

if len(valid_check) > 0:
    print(
        round(len(high_diff) / len(valid_check) * 100, 4),
        "%"
    )

print("\nTop 20 largest differences:")

top_diff = valid_check.nlargest(
    20, "return_difference"
)

print(
    top_diff[
        [
            "board",
            "symbol",
            "tradingDate",
            "priceChangePercentage",
            "refPrice",
            "priceChange",
            "reference_return_pct",
            "return_difference"
        ]
    ].to_string(index=False)
)


# =====================================================
# 3. KIỂM ĐỊNH UP/DOWN TRADING VALUE
# =====================================================

print("\n" + "=" * 60)
print("CHECK 3 - LIQUIDITY INDICATORS")
print("=" * 60)

liquidity_cols = [
    "tradingDate",
    "board",
    "up_value",
    "down_value",
    "flat_value",
    "up_down_value_ratio",
    "net_trading_value_share",
    "value_coverage_pct"
]

latest_liquidity = (
    indicators[indicators["board"] == "ALL"]
    .sort_values("tradingDate")
    .tail(5)
)

print("\nLatest liquidity indicators:")

print(
    latest_liquidity[
        liquidity_cols
    ].to_string(index=False)
)

# Kiểm tra giá trị âm
value_cols = [
    "up_value",
    "down_value",
    "flat_value"
]

negative_values = (
    indicators[value_cols] < 0
).any(axis=1)

print("\nRows with negative trading value:")
print(negative_values.sum())

# Kiểm tra tỷ lệ bao phủ
print("\nTrading value coverage statistics:")

print(
    indicators.groupby("board")[
        "value_coverage_pct"
    ].agg(["min", "mean", "max"])
)

# Kiểm tra tỷ trọng giá trị giao dịch
invalid_share = (
    indicators["net_trading_value_share"]
    .dropna()
    .abs() > 100
)

print("\nRows with invalid net value share:")
print(invalid_share.sum())

# Kiểm tra nhóm tăng + giảm + đứng giá
indicators["calculated_total_value"] = (
    indicators["up_value"]
    + indicators["down_value"]
    + indicators["flat_value"]
)

print("\nLatest total trading values:")

print(
    indicators[indicators["board"] == "ALL"]
    .sort_values("tradingDate")
    .tail(5)[
        ["tradingDate", "calculated_total_value"]
    ].to_string(index=False)
)

# =====================================================
# 3B. PHÂN TÍCH NGUYÊN NHÂN SAI LỆCH LỢI SUẤT
# =====================================================

print("\n" + "=" * 60)
print("CHECK 3B - RETURN DISCREPANCY DIAGNOSIS")
print("=" * 60)

# 1. Phân tích sai lệch theo sàn
df_check["large_difference"] = (
    df_check["return_difference"] > 0.1
)

print("\nDiscrepancy by board:")

print(
    df_check.dropna(subset=["return_difference"])
    .groupby("board")["large_difference"]
    .agg(["sum", "count", "mean"])
    .to_string()
)

# 2. Kiểm tra khối lượng/giá trị giao dịch
# totalMatchValue = 0 có thể gợi ý phiên không có khớp lệnh
print("\nDiscrepancy by trading activity:")

df_check["no_matched_value"] = (
    df_check["totalMatchValue"] == 0
)

print(
    df_check.dropna(subset=["return_difference"])
    .groupby("no_matched_value")["large_difference"]
    .agg(["sum", "count", "mean"])
    .to_string()
)

# 3. Kiểm tra độ gián đoạn của chuỗi quan sát
df_check["previous_date"] = (
    df_check.groupby(["board", "symbol"])["tradingDate"]
    .shift(1)
)

df_check["calendar_gap"] = (
    df_check["tradingDate"] - df_check["previous_date"]
).dt.days

print("\nDiscrepancy by observation gap:")

df_check["gap_group"] = pd.cut(
    df_check["calendar_gap"],
    bins=[0, 1, 3, 7, float("inf")],
    labels=["1 day", "2-3 days", "4-7 days", ">7 days"]
)

print(
    df_check.dropna(subset=["return_difference"])
    .groupby("gap_group", observed=True)["large_difference"]
    .agg(["sum", "count", "mean"])
    .to_string()
)

# 4. Kiểm tra lợi suất được khôi phục từ biến động và tham chiếu chính thức
fallback = df_check[
    df_check["return_source"] == "SSI_CHANGE_REFERENCE"
].copy()

print("\nFallback records:", len(fallback))

print(
    fallback[
        [
            "board",
            "symbol",
            "tradingDate",
            "calendar_gap",
            "close",
            "return_pct",
            "totalMatchValue"
        ]
    ].to_string(index=False)
)

# 5. Kiểm tra giá trị giao dịch chưa được phân loại
unknown = df_check[
    df_check["direction"] == "UNKNOWN"
]

unknown_value = unknown["totalMatchValue"].sum()
all_value = df_check["totalMatchValue"].sum()

print("\nUnclassified trading value:", unknown_value)

print(
    "Unclassified value share (%):",
    round(unknown_value / all_value * 100, 6)
    if all_value > 0 else np.nan
)

# 6. Lưu danh sách sai lệch lớn để đối chiếu
output_path = PROCESSED / "return_discrepancies.csv"

df_check[
    df_check["large_difference"]
].to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig"
)

print("\nDiscrepancy file saved:", output_path)

# Lưu toàn bộ trạng thái, kể cả các trường hợp chưa đủ dữ liệu đối chiếu.
df_check.to_csv(
    PROCESSED / "return_reference_validation.csv",
    index=False,
    encoding="utf-8-sig"
)
df_check[
    df_check["close_to_close_difference"].gt(threshold)
    | df_check["close_reference_difference"].gt(threshold)
].to_csv(
    PROCESSED / "return_price_basis_diagnostics.csv",
    index=False,
    encoding="utf-8-sig"
)


# =====================================================
# 4. TỔNG KẾT KIỂM ĐỊNH
# =====================================================

print("\n" + "=" * 60)
print("VALIDATION SUMMARY")
print("=" * 60)

print("Missing returns:", len(missing))
print("SSI/reference inconsistencies:", len(high_diff))
print("Not checked:", int(df_check["return_difference"].isna().sum()))
print("Negative trading value rows:", negative_values.sum())
print("Invalid net value share rows:", invalid_share.sum())

from scripts.validate_return_dispersion import main as validate_return_dispersion
validate_return_dispersion()

print("\nValidation script completed.")
