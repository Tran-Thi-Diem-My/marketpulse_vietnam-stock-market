
import json
import time
from pathlib import Path

import pandas as pd
import requests

from src.ssi_api import SSIClient


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

COLUMNS = [
    "board", "symbol", "tradingDate",
    "open", "high", "low", "close",
    "volume", "value"
]

NUMERIC = [
    "open", "high", "low",
    "close", "volume", "value"
]


def atomic_csv(df, path):
    """Luu CSV an toan qua file tam."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    df.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(path)


def atomic_json(data, path):
    """Luu checkpoint an toan."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    temp.replace(path)


class BulkCollector:

    def __init__(
        self,
        start_date="2026-10-01",
        end_date="2026-11-13",
        delay=0.5,
        page_size=100,
        max_pages=100
    ):
        self.start = pd.Timestamp(start_date)
        self.end = pd.Timestamp(end_date)

        if self.start > self.end:
            raise ValueError("Khoang ngay khong hop le")

        self.delay = delay
        self.page_size = page_size
        self.max_pages = max_pages

        self.client = SSIClient()

        range_name = (
            f"{self.start:%Y-%m-%d}_"
            f"{self.end:%Y-%m-%d}"
        )

        self.folder = (
            RAW / "ohlcv_checkpoints" / range_name
        )

        self.folder.mkdir(
            parents=True, exist_ok=True
        )

    def request_page(self, symbol, page):
        """Goi API va thu lai khi gap loi tam thoi."""

        params = {
            "symbol": symbol,
            "from": self.start.strftime(
                "%Y/%m/%d 00:00:00"
            ),
            "to": self.end.strftime(
                "%Y/%m/%d 23:59:59"
            ),
            "timeFrame": "1d",
            "pageIndex": page,
            "pageSize": self.page_size
        }

        for attempt in range(5):
            try:
                result = self.client.get(
                    "/api/v3/data/ohlc",
                    params
                )

                if not isinstance(result, dict):
                    raise ValueError(
                        "Phan hoi OHLC khong phai JSON object"
                    )


                # Kiem tra phan hoi khong co du lieu
                message = str(
                    result.get("msg") or ""
                ).strip().lower()

                data = result.get("data")

                if message == "no content":
                    if data in (None, []):
                        print(
                            f"  {symbol}: SSI khong co du lieu "
                            "trong khoang yeu cau"
                        )

                        return {
                            "data": [],
                            "pagesCount": 0,
                            "no_content": True
                        }

                    raise ValueError(
                        f"{symbol}: No Content nhung data "
                        "khong rong, can kiem tra"
                    )

                # Cac loi API khac van duoc bao loi
                if str(result.get("code", "0")) not in (
                    "0", "200"
                ):
                    raise ValueError(
                        f"SSI API: {result.get('msg')}"
                    )

                return result


            except requests.HTTPError as exc:
                status = (
                    exc.response.status_code
                    if exc.response is not None
                    else None
                )

                if status == 401 and attempt < 4:
                    self.client.authenticate()
                elif status in (429, 500, 502, 503, 504):
                    if attempt == 4:
                        raise
                    time.sleep(min(60, 2 ** attempt + 2))
                else:
                    raise

            except (
                requests.Timeout,
                requests.ConnectionError
            ):
                if attempt == 4:
                    raise
                time.sleep(min(60, 2 ** attempt + 2))

        raise RuntimeError("Vuot so lan retry")

    def download_symbol(self, board, symbol):
        """Lay du lieu theo tung trang."""

        records = []
        expected_pages = None

        for page in range(1, self.max_pages + 1):
            result = self.request_page(symbol, page)

            data = result.get("data", [])

            if not isinstance(data, list):
                raise ValueError(
                    f"{symbol}: data khong phai list"
                )

            if expected_pages is None:
                count = result.get("pagesCount")
                if count is None:
                    count = result.get("pageCount")

                if count is not None:
                    expected_pages = int(count)

                    if expected_pages > self.max_pages:
                        raise RuntimeError(
                            f"{symbol}: can "
                            f"{expected_pages} trang"
                        )

            records.extend(data)

            if expected_pages is not None:
                if page >= expected_pages:
                    break
                if not data:
                    raise RuntimeError(
                        f"{symbol}: trang rong bat thuong"
                    )
            elif len(data) < self.page_size:
                break

            if page == self.max_pages:
                raise RuntimeError(
                    f"{symbol}: cham gioi han trang"
                )

            time.sleep(self.delay)

        if not records:
            return pd.DataFrame(columns=COLUMNS)

        df = pd.DataFrame(records)

        required = [
            "symbol", "tradingDate",
            "open", "high", "low",
            "close", "volume", "value"
        ]

        missing = set(required) - set(df.columns)

        if missing:
            raise ValueError(
                f"{symbol}: thieu cot {sorted(missing)}"
            )

        df = df[required].copy()

        df["board"] = board

        df["symbol"] = (
            df["symbol"].astype("string")
            .str.strip().str.upper()
        )

        if not df["symbol"].eq(symbol).all():
            raise ValueError(
                f"{symbol}: API tra ve sai ma"
            )

        date_text = (
            df["tradingDate"].astype("string")
            .str.replace("/", "-", regex=False)
            .str.slice(0, 10)
        )

        df["tradingDate"] = pd.to_datetime(
            date_text,
            format="%Y-%m-%d",
            errors="coerce"
        )

        if df["tradingDate"].isna().any():
            raise ValueError(
                f"{symbol}: ngay khong hop le"
            )

        if not df["tradingDate"].between(
            self.start, self.end
        ).all():
            raise ValueError(
                f"{symbol}: ngay ngoai khoang"
            )

        for col in NUMERIC:
            df[col] = pd.to_numeric(
                df[col], errors="coerce"
            )

        if df[NUMERIC].isna().any().any():
            raise ValueError(
                f"{symbol}: gia tri so bi thieu"
            )

        if df.duplicated(
            ["board", "symbol", "tradingDate"]
        ).any():
            raise ValueError(
                f"{symbol}: trung ngay giao dich"
            )

        df = df[COLUMNS].sort_values(
            "tradingDate"
        ).reset_index(drop=True)

        return df

    def run(self, limit_per_board=3):
        """Thu thap, checkpoint va resume."""

        universe = pd.read_csv(
            PROCESSED / "stock_universe.csv",
            dtype={"board": str, "symbol": str}
        )

        universe["board"] = (
            universe["board"].str.strip().str.upper()
        )
        universe["symbol"] = (
            universe["symbol"].str.strip().str.upper()
        )

        universe = universe[
            universe["board"].isin(
                ["HOSE", "HNX", "UPCOM"]
            )
        ].drop_duplicates(["board", "symbol"])

        universe = universe.sort_values(
            ["board", "symbol"]
        )

        if limit_per_board is not None:
            universe = universe.groupby(
                "board", group_keys=False
            ).head(limit_per_board)

        success = 0
        failed = 0
        skipped = 0
        empty = 0

        print("Tong ma trong dot:", len(universe))

        for row in universe.itertuples(index=False):
            board = row.board
            symbol = row.symbol

            folder = self.folder / board
            csv_path = folder / f"{symbol}.csv"
            done_path = folder / f"{symbol}.done.json"

            # Chi bo qua khi checkpoint va file hop le
            if done_path.exists():
                try:
                    info = json.loads(
                        done_path.read_text(encoding="utf-8")
                    )

                    if info["status"] == "EMPTY":
                        # Thu lai ma nay o lan chay tiep theo
                        print(
                            f"  Kiem tra lai ma EMPTY: {symbol}"
                        )

                    if (
                        info["status"] == "SUCCESS"
                        and csv_path.exists()
                    ):
                        check = pd.read_csv(csv_path)

                        if (
                            len(check) == info["rows"]
                            and len(check) > 0
                        ):
                            skipped += 1
                            continue
                except (OSError, ValueError, KeyError):
                    pass

            print(f"Dang tai {board} - {symbol}")

            try:
                df = self.download_symbol(
                    board, symbol
                )

                if df.empty:
                    atomic_json(
                        {
                            "status": "EMPTY",
                            "rows": 0
                        },
                        done_path
                    )
                    empty += 1
                    print("  API tra ve 0 dong")
                else:
                    atomic_csv(df, csv_path)

                    atomic_json(
                        {
                            "status": "SUCCESS",
                            "rows": len(df)
                        },
                        done_path
                    )

                    success += 1
                    print(f"  Da luu {len(df)} dong")

            except Exception as exc:
                failed += 1
                print(f"  LOI: {exc}")

                error_path = folder / f"{symbol}.error.txt"
                error_path.parent.mkdir(
                    parents=True, exist_ok=True
                )
                error_path.write_text(
                    str(exc), encoding="utf-8"
                )

            time.sleep(self.delay)

        print("\n=== COLLECTION SUMMARY ===")
        print("Moi thanh cong:", success)
        print("Da bo qua:", skipped)
        print("API khong co du lieu:", empty)
        print("Loi trong lan chay:", failed)

        return universe

    def export(self, universe):
        """Tong hop neu tat ca ma da co checkpoint."""

        frames = []
        incomplete = []

        for row in universe.itertuples(index=False):
            folder = self.folder / row.board
            csv_path = folder / f"{row.symbol}.csv"
            done_path = folder / f"{row.symbol}.done.json"

            if not done_path.exists():
                incomplete.append(row.symbol)
                continue

            info = json.loads(
                done_path.read_text(encoding="utf-8")
            )

            if info["status"] == "EMPTY":
                continue

            if (
                info["status"] != "SUCCESS"
                or not csv_path.exists()
            ):
                incomplete.append(row.symbol)
                continue

            df = pd.read_csv(csv_path)

            if len(df) != info["rows"]:
                incomplete.append(row.symbol)
                continue

            frames.append(df)

        if incomplete:
            print(
                "Chua hoan tat:",
                len(incomplete), "ma"
            )
            print("Vi du:", incomplete[:10])
            return

        if not frames:
            print("Khong co du lieu de xuat")
            return

        result = pd.concat(
            frames, ignore_index=True
        )

        if result.duplicated(
            ["board", "symbol", "tradingDate"]
        ).any():
            raise ValueError(
                "Du lieu tong hop trung khoa"
            )

        result = result.sort_values(
            ["tradingDate", "board", "symbol"]
        )

        output = (
            PROCESSED / "market_ohlcv_full.csv"
        )

        atomic_csv(result, output)

        print("\n=== EXPORT SUCCESS ===")
        print("Tong dong:", len(result))
        print("So ma:", result["symbol"].nunique())
        print("So ngay:", result["tradingDate"].nunique())
        print("File:", output)
