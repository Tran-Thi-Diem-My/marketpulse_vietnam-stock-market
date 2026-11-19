
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_quality import (
    run_quality_checks,
    run_breadth_eligibility
)


def main():
    print("=== MARKET PULSE QUALITY CHECK ===")

    # Bước 1: Data Quality
    df, summary = run_quality_checks()

    # Bước 2: Market Breadth Eligibility
    results, breadth = run_breadth_eligibility(df)

    print("\n=== KET QUA TONG HOP ===")
    print("Tong so ma:", len(summary))
    print("Tong ban ghi:", len(df))
    print("So ban ghi du dieu kien:",
          int(results["eligible"].sum()))

    print("\n5 dong breadth dau tien:")
    print(breadth.head())

    print("\nHoan thanh kiem tra du lieu!")


if __name__ == "__main__":
    main()
