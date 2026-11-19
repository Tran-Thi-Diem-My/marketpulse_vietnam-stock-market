
from pathlib import Path
from datetime import timedelta
import sys
import time

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ssi_api import SSIClient

RAW = ROOT / "data" / "raw"
CHUNKS = RAW / "corporate_actions_chunks"
CHUNKS.mkdir(parents=True, exist_ok=True)

COLUMNS = [
    "board", "symbol", "eventTitle",
    "exrightDate", "recordDate", "issueDate", "ratio"
]


def fetch_chunk(client, start, end):
    """Thu thap mot khoang toi da 5 ngay."""

    records = []
    page = 1

    while True:
        params = {
            "from": start.strftime("%Y/%m/%d"),
            "to": end.strftime("%Y/%m/%d"),
            "language": "vn",
            "pageIndex": page,
            "pageSize": 100
        }

        for attempt in range(4):
            response = client.session.get(
                "https://api.ssi.com.vn/api/v3/data/corporateActions",
                params=params,
                timeout=30
            )

            if response.status_code in [429, 500, 502, 503, 504]:
                if attempt == 3:
                    response.raise_for_status()
                time.sleep(2 ** attempt)
                continue

            response.raise_for_status()
            break

        # HTTP 204: khong co su kien
        if response.status_code == 204:
            break

        result = response.json()
        data = result.get("data") or []

        if not isinstance(data, list):
            raise ValueError("Corporate Actions data khong hop le")

        records.extend(data)

        total_pages = int(result.get("pagesCount") or 1)

        if page >= total_pages:
            break

        page += 1
        time.sleep(0.5)

    if not records:
        return pd.DataFrame(columns=COLUMNS)

    df = pd.DataFrame(records)

    # Corporate Actions dung exchange, Master Data dung board
    df = df.rename(columns={"exchange": "board"})

    for col in COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA

    return df[COLUMNS].drop_duplicates()


def collect(start_date, end_date):
    client = SSIClient()
    client.authenticate()

    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)

    if start > end:
        raise ValueError("Ngay bat dau lon hon ngay ket thuc")

    current = start
    completed = []

    while current <= end:
        chunk_end = min(
            current + timedelta(days=4), end
        )

        filename = (
            f"{current:%Y-%m-%d}_"
            f"{chunk_end:%Y-%m-%d}.csv"
        )
        output = CHUNKS / filename

        if not output.exists():
            print(f"Dang lay {current.date()} -> {chunk_end.date()}")

            df = fetch_chunk(
                client, current, chunk_end
            )

            temp = output.with_suffix(".tmp")
            df.to_csv(temp, index=False, encoding="utf-8-sig")
            temp.replace(output)

            print("So su kien:", len(df))
        else:
            print("Da tai:", filename)

        completed.append((current, chunk_end))
        current = chunk_end + timedelta(days=1)

    # Tong hop chi cac khoang da yeu cau
    frames = []
    for left, right in completed:
        path = CHUNKS / (
            f"{left:%Y-%m-%d}_{right:%Y-%m-%d}.csv"
        )
        frames.append(pd.read_csv(path, dtype="string"))

    actions = pd.concat(frames, ignore_index=True)
    actions = actions.drop_duplicates()

    actions.to_csv(
        RAW / "corporate_actions.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # Ghi nhan cac ngay da kiem tra thanh cong
    checked_dates = pd.date_range(start, end)
    coverage = pd.DataFrame({
        "tradingDate": checked_dates,
        "action_api_checked": True
    })

    coverage.to_csv(
        RAW / "corporate_action_coverage.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n=== CORPORATE ACTIONS RESULT ===")
    print("Tong su kien:", len(actions))
    print("So ngay da kiem tra:", len(checked_dates))


if __name__ == "__main__":
    # Thu nghiem 5 ngay truoc
    collect("2026-10-01", "2026-11-13")
