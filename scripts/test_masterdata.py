
from pathlib import Path
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ssi_api import SSIClient


def main():
    client = SSIClient()
    client.authenticate()

    # Chỉ lấy 5 bản ghi Master Data
    result = client.get(
        "/api/v3/data/masterdata",
        {
            "from": "2026/11/13",
            "to": "2026/11/13",
            "pageIndex": 1,
            "pageSize": 100
        }
    )

    # Kiểm tra cấu trúc phản hồi
    print("\n=== CAC TRUONG JSON ===")
    print(list(result.keys()))

    data = result.get("data", [])

    if not data:
        print("API khong tra ve du lieu.")
        return

    df = pd.DataFrame(data)
    print("\n=== KIEM TRA NGAY GIAO DICH ===")

    print("Tong ban ghi:", len(df))

    print(
        "So ban ghi thieu ngay:",
        df["tradingDate"].isna().sum()
    )

    print("\nCac ban ghi thieu ngay:")
    print(
        df[df["tradingDate"].isna()][
            ["board", "symbol", "tradingDate"]
        ].head(20).to_string(index=False)
    )

    print("\n=== TEN CAC COT ===")
    print(df.columns.tolist())

    print("\n=== 5 DONG DU LIEU DAU ===")
    print(df.head().to_string(index=False))

    print("\n=== THONG TIN PHAN TRANG ===")
    print("pagesCount:", result.get("pagesCount"))
    print("itemsCount:", result.get("itemsCount"))


if __name__ == "__main__":
    main()
