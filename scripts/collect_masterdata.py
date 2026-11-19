
from pathlib import Path
import sys
import time
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ssi_api import SSIClient

RAW_DIR = ROOT / "data" / "raw"
DAILY_DIR = RAW_DIR / "masterdata_daily"
OUTPUT = RAW_DIR / "masterdata.csv"

DAILY_DIR.mkdir(parents=True, exist_ok=True)

REQUIRED = [
    "board", "symbol", "tradingDate",
    "ceiling", "floor", "refPrice"
]


def fetch_one_day(client, date, page_size=100):
    """Lay Master Data cua mot ngay, day du cac trang."""

    all_records = []
    page = 1
    total_pages = None

    while True:
        params = {
            "from": date,
            "to": date,
            "pageIndex": page,
            "pageSize": page_size
        }

        for attempt in range(5):
            try:
                result = client.get(
                    "/api/v3/data/masterdata",
                    params
                )
                break

            except requests.RequestException as exc:
                if attempt == 4:
                    raise

                print(f"Loi API: {exc}")

                time.sleep(2 ** attempt)

        if not isinstance(result, dict):
            raise ValueError("JSON khong hop le")

        if result.get("code") not in (0, 200, None):
            raise ValueError(
                f"SSI API error: {result.get('msg')}"
            )

        records = result.get("data", [])

        if not isinstance(records, list):
            raise ValueError("Truong data khong phai list")

        if total_pages is None:
            total_pages = int(
                result.get("pagesCount") or 0
            )

            print(
                f"  So trang: {total_pages}"
            )

        if not records:
            if page == 1 and total_pages == 0:
                break

            raise ValueError(
                f"Trang {page} rong bat thuong"
            )

        all_records.extend(records)

        if page >= total_pages:
            break

        page += 1
        time.sleep(0.5)

    return pd.DataFrame(all_records)



def normalize_masterdata(df):
    """Kiem tra va chuan hoa Master Data."""

    missing = set(REQUIRED) - set(df.columns)

    if missing:
        raise ValueError(
            f"Thieu cot: {sorted(missing)}"
        )

    df = df[REQUIRED].copy()

    df["board"] = (
        df["board"].astype("string")
        .str.strip().str.upper()
    )

    df["symbol"] = (
        df["symbol"].astype("string")
        .str.strip().str.upper()
    )

    # Ho tro YYYY/MM/DD va YYYY-MM-DD
    raw_dates = (
        df["tradingDate"]
        .astype("string")
        .str.strip()
        .str.replace("/", "-", regex=False)
        .str.slice(0, 10)
    )

    df["tradingDate"] = pd.to_datetime(
        raw_dates,
        format="%Y-%m-%d",
        errors="coerce"
    )

    # Khong cho phep luu ngay bi thieu
    if df["tradingDate"].isna().any():
        raise ValueError(
            "Master Data co tradingDate khong hop le. "
            "Dung xu ly de tranh mat du lieu."
        )

    for col in ["ceiling", "floor", "refPrice"]:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

    # Kiem tra gia tham chieu
    if df["refPrice"].isna().any():
        print(
            "Canh bao: Co ban ghi thieu refPrice."
        )

    # Kiem tra trung khoa truoc khi xu ly
    keys = ["board", "symbol", "tradingDate"]

    duplicates = df.duplicated(
        subset=keys, keep=False
    )

    if duplicates.any():
        raise ValueError(
            f"Phat hien {duplicates.sum()} "
            "dong trung khoa trong Master Data."
        )

    return df


def collect_masterdata(
    from_date="2026-11-13",
    to_date="2026-11-13"
):
    client = SSIClient()
    client.authenticate()

    dates = pd.bdate_range(
        start=from_date,
        end=to_date
    )

    for date in dates:
        date_str = date.strftime("%Y/%m/%d")
        filename = date.strftime("%Y-%m-%d") + ".csv"
        daily_file = DAILY_DIR / filename

        if daily_file.exists():
            print(f"Bo qua ngay da tai: {date_str}")
            continue

        print(f"\nDang tai ngay {date_str}")

        df = fetch_one_day(
            client, date_str
        )

        if df.empty:
            print("Khong co du lieu trong ngay")
            continue

        df = normalize_masterdata(df)

        if (
            df["tradingDate"].isna().any()
            or not df["tradingDate"].eq(date).all()
        ):
            raise ValueError(
                f"Ngay giao dich khong hop le: {date_str}"
            )

        # Ghi file tam, sau do doi ten khi hoan tat
        temp_file = daily_file.with_suffix(".tmp")

        df.to_csv(
            temp_file,
            index=False,
            encoding="utf-8-sig"
        )

        temp_file.replace(daily_file)

        print(f"Da luu {len(df)} ban ghi")

    # Ghep tat ca cac ngay da tai
    files = sorted(DAILY_DIR.glob("*.csv"))

    if not files:
        print("Chua co du lieu de tong hop.")
        return

    master = pd.concat(
        [pd.read_csv(f) for f in files],
        ignore_index=True
    )

    master = normalize_masterdata(master)

    master = master.sort_values(
        ["tradingDate", "board", "symbol"]
    )

    master.to_csv(
        OUTPUT,
        index=False,
        encoding="utf-8-sig"
    )

    print("\n=== MASTER DATA RESULT ===")
    print("Tong ban ghi:", len(master))
    print("So ma:", master["symbol"].nunique())
    print("So ngay:", master["tradingDate"].nunique())
    print(
        "Gia tham chieu bi thieu:",
        master["refPrice"].isna().sum()
    )

    print("\nDa luu:", OUTPUT)


if __name__ == "__main__":
    import argparse
    from src.eod_history import active_period
    default_start, default_end = active_period(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", default=default_start)
    parser.add_argument("--end-date", default=default_end)
    args = parser.parse_args()
    collect_masterdata(
        from_date=args.start_date,
        to_date=args.end_date
    )
