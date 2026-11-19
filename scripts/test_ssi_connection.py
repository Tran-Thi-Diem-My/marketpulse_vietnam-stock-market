from pathlib import Path
import sys
import pandas as pd

# Đưa thư mục gốc của dự án vào Python path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ssi_api import SSIClient

def main():
    client = SSIClient()

    # Bước 1: Xác thực
    client.authenticate()

    # Bước 2: Lấy danh sách mã HOSE
    securities = client.get_securities("HOSE")

    if isinstance(securities, list):
        items = securities
    else:
        items = securities.get("data", [])

    print(f"So ma chung khoan HOSE: {len(items)}")
    print(pd.DataFrame(items).head())


    # Bước 3: Lấy dữ liệu lịch sử cổ phiếu SSI
    print("\nDang lay du lieu OHLCV...", flush=True)

    result = client.get_ohlc(
        symbol="SSI",
        from_date="2026/11/02 00:00:00",
        to_date="2026/11/13 23:59:59"
    )

    # Kiểm tra cấu trúc dữ liệu SSI trả về
    print("Kieu du lieu:", type(result).__name__)

    if isinstance(result, dict):
        print("Cac truong JSON:", list(result.keys()))
        data = result.get("data", [])

        if isinstance(data, dict):
            print("Cac truong trong data:", list(data.keys()))
            data = data.get("items", data.get("data", []))
    elif isinstance(result, list):
        data = result
    else:
        data = []

    df = pd.DataFrame(data)

    print("So dong OHLCV:", len(df))
    print(df.head())

    # Bước 4: Lưu dữ liệu vào CSV
    if df.empty:
        print("API khong tra ve du lieu OHLCV.")
        return

    output_dir = ROOT / "data" / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "SSI_ohlc.csv"

    df.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print(f"\nDa luu file: {output_path}")


if __name__ == "__main__":
    main()
