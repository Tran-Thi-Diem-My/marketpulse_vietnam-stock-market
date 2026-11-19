
from pathlib import Path
import sys
import json
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.collect_masterdata import normalize_masterdata

DAILY_DIR = ROOT / "data" / "raw" / "masterdata_daily"
OUTPUT = ROOT / "data" / "raw" / "masterdata.csv"


def main():
    print("=== REBUILD MASTER DATA ===")

    active_path = ROOT / "configs/eod_history.json"
    if active_path.exists():
        active = json.loads(active_path.read_text(encoding="utf-8"))
        snapshot = ROOT / active.get("staging_run", "") / "raw/masterdata.csv"
        if active.get("status") == "ACTIVE" and snapshot.exists():
            master = normalize_masterdata(pd.read_csv(snapshot))
            if master["tradingDate"].nunique() != active["sessions"]:
                raise ValueError("Active historical masterdata does not cover requested sessions")
            temporary = OUTPUT.with_suffix(".tmp")
            master.sort_values(["tradingDate", "board", "symbol"]).to_csv(temporary, index=False, encoding="utf-8-sig")
            temporary.replace(OUTPUT)
            print("Rebuilt from verified active history snapshot:", snapshot)
            print("Sessions:", master["tradingDate"].nunique(), "Rows:", len(master))
            return

    files = sorted(DAILY_DIR.glob("*.csv"))

    if not files:
        raise FileNotFoundError(
            "Khong tim thay file Master Data theo ngay."
        )

    print("So file theo ngay:", len(files))

    all_data = []

    for file in files:
        print(f"Dang xu ly: {file.name}")

        df = pd.read_csv(file)

        # Chuan hoa ngay va cac cot du lieu
        df = normalize_masterdata(df)

        # Kiem tra ngay co khop ten file khong
        expected_date = pd.Timestamp(file.stem)

        if not df["tradingDate"].eq(expected_date).all():
            raise ValueError(
                f"Ngay giao dich khong khop: {file.name}"
            )

        all_data.append(df)

    # Ghep du lieu
    master = pd.concat(
        all_data, ignore_index=True
    )

    # Kiem tra trung khoa tren toan bo du lieu
    master = normalize_masterdata(master)

    master = master.sort_values(
        ["tradingDate", "board", "symbol"]
    )

    # Chi ghi de file cu sau khi da kiem tra
    temp_output = OUTPUT.with_suffix(".tmp")

    master.to_csv(
        temp_output,
        index=False,
        encoding="utf-8-sig"
    )

    temp_output.replace(OUTPUT)

    print("\n=== REBUILD RESULT ===")
    print("Tong ban ghi:", len(master))
    print("So ngay:", master["tradingDate"].nunique())
    print("So ma:", master["symbol"].nunique())
    print(
        "So ngay bi thieu:",
        master["tradingDate"].isna().sum()
    )

    print("\n5 dong dau:")
    print(master.head().to_string(index=False))

    print("\nDa luu:", OUTPUT)


if __name__ == "__main__":
    main()
