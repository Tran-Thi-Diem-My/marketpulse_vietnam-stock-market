
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"

df = pd.read_csv(
    PROCESSED / "market_enriched.csv"
)

issues = df[
    df["market_status"].isin([
        "INVALID_PRICE",
        "MISSING_REF"
    ])
].copy()

# Xác định từng loại vi phạm
issues["invalid_close"] = (
    issues["close"].le(0)
)

issues["invalid_ref"] = (
    issues["refPrice"].le(0)
    | issues["refPrice"].isna()
)

issues["close_below_floor"] = (
    issues["close"] < issues["floor"]
)

issues["close_above_ceiling"] = (
    issues["close"] > issues["ceiling"]
)

issues["ref_outside_band"] = (
    (issues["refPrice"] < issues["floor"])
    | (issues["refPrice"] > issues["ceiling"])
)

issues["invalid_band"] = (
    issues["ceiling"] < issues["floor"]
)

flags = [
    "invalid_close",
    "invalid_ref",
    "close_below_floor",
    "close_above_ceiling",
    "ref_outside_band",
    "invalid_band"
]

print("=== MERGE ISSUE DIAGNOSTICS ===")
print("Tong ban ghi can kiem tra:", len(issues))

print("\n=== NGUYEN NHAN ===")
for flag in flags:
    print(flag, ":", int(issues[flag].sum()))

print("\n=== THEO SAN ===")
print(
    issues.groupby(
        ["board", "market_status"]
    ).size()
)

print("\n=== 20 BAN GHI DAU ===")
display_cols = [
    "board", "symbol", "tradingDate",
    "close", "refPrice", "floor",
    "ceiling", "market_status"
]

print(
    issues[display_cols]
    .head(20)
    .to_string(index=False)
)

# Lưu chi tiết để kiểm tra trong Excel
output = PROCESSED / "merge_issues_detailed.csv"

issues.to_csv(
    output,
    index=False,
    encoding="utf-8-sig"
)

print("\nDa luu:", output)

# Kiem tra chenh lech giua OHLC va Master Data

price_issues = issues[
    issues["market_status"] == "INVALID_PRICE"
].copy()

price_issues["close_floor_ratio"] = (
    price_issues["close"] / price_issues["floor"]
)

price_issues["close_ref_ratio"] = (
    price_issues["close"] / price_issues["refPrice"]
)

price_issues["price_gap_pct"] = (
    (
        price_issues["close"]
        / price_issues["floor"] - 1
    ) * 100
)

print("\n=== PRICE BASIS DIAGNOSTICS ===")

print("\nChenh lech gia dong cua so voi gia san (%):")
print(price_issues["price_gap_pct"].describe())

print("\nCac ma co nhieu ban ghi khong khop:")
print(
    price_issues.groupby(["board", "symbol"])
    .size()
    .sort_values(ascending=False)
    .head(20)
)

output = (
    PROCESSED / "price_basis_diagnostics.csv"
)

price_issues.to_csv(
    output,
    index=False,
    encoding="utf-8-sig"
)

print("\nDa luu:", output)
