
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

MASTER_FILE = RAW / "masterdata.csv"
DAILY_DIR = RAW / "masterdata_daily"


def inspect_csv(path):
    print(f"\n=== KIEM TRA: {path.name} ===")

    if not path.exists():
        print("File khong ton tai")
        return

    df = pd.read_csv(path)

    print("So dong:", len(df))
    print("Ten cot:", df.columns.tolist())

    if "tradingDate" not in df.columns:
        print("Khong co cot tradingDate")
        return

    print(
        "So ngay bi thieu:",
        df["tradingDate"].isna().sum()
    )

    print(
        "Ngay khong rong dau tien:",
        df["tradingDate"].dropna().head(5).tolist()
    )

    print("\n5 dong dau:")
    print(df.head().to_string(index=False))


def main():
    # Kiem tra file tong hop
    inspect_csv(MASTER_FILE)

    # Kiem tra cac file theo ngay
    if DAILY_DIR.exists():
        files = sorted(DAILY_DIR.glob("*.csv"))

        print("\n=== DANH SACH FILE THEO NGAY ===")
        print("So file:", len(files))
        print("Ten file:", [p.name for p in files[:10]])

        for path in files[:3]:
            inspect_csv(path)
    else:
        print("\nChua co thu muc masterdata_daily")


if __name__ == "__main__":
    main()
