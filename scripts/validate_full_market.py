
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

file = (
    ROOT / "data" / "processed"
    / "market_ohlcv_full.csv"
)

df = pd.read_csv(file)

keys = ["board", "symbol", "tradingDate"]

print("=== FULL MARKET VALIDATION ===")

print("Tong dong:", len(df))
print("So ma:", df["symbol"].nunique())
print("So ngay:", df["tradingDate"].nunique())

print("\n=== THEO SAN ===")
print(
    df.groupby("board").agg(
        symbols=("symbol", "nunique"),
        records=("symbol", "size"),
        days=("tradingDate", "nunique")
    )
)

print("\n=== DATA QUALITY ===")
print(
    "Trung khoa:",
    df.duplicated(keys).sum()
)

print(
    "Gia tri thieu:",
    df.isna().sum().to_dict()
)

print(
    "Gia dong cua <= 0:",
    (df["close"] <= 0).sum()
)

print(
    "Khoi luong am:",
    (df["volume"] < 0).sum()
)

print("\n=== RECORDS PER DAY ===")

daily = df.groupby(
    ["tradingDate", "board"]
).size().unstack(fill_value=0)

print(daily.tail(10))

print("\n=== HOAN THANH ===")
