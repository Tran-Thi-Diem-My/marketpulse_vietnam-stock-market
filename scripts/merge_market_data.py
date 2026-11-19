
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.market_data_merger import merge_market_data


def main():
    merged, coverage = merge_market_data()

    print("\n=== FINAL CHECK ===")

    print("So ma:", merged["symbol"].nunique())
    print("So ngay:", merged["tradingDate"].nunique())

    print(
        "So dong co return:",
        merged["return_pct"].notna().sum()
    )

    print("\nHoan thanh ghep du lieu!")


if __name__ == "__main__":
    main()
