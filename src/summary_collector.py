
import json
import time
from pathlib import Path

import pandas as pd
import requests

from src.ssi_api import SSIClient


ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
RAW = ROOT / "data" / "raw"

KEYS = ["board", "symbol", "tradingDate"]

FIELDS = [
    "board", "symbol", "tradingDate",
    "priceChange", "priceChangePercentage",
    "close", "totalMatch", "totalMatchValue"
]

NUMERIC = [
    "priceChange", "priceChangePercentage",
    "close", "totalMatch", "totalMatchValue"
]


def save_csv(df, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    df.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(path)


def save_json(obj, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(obj, indent=2),
        encoding="utf-8"
    )
    temp.replace(path)


class SummaryCollector:

    def __init__(
        self,
        start_date="2026-10-01",
        end_date="2026-11-13",
        delay=0.5,
        page_size=100
    ):
        self.start = pd.Timestamp(start_date)
        self.end = pd.Timestamp(end_date)

        if self.start > self.end:
            raise ValueError("Ngay bat dau > ngay ket thuc")

        self.delay = delay
        self.page_size = page_size
        self.client = SSIClient()

        range_name = (
            f"{self.start:%Y-%m-%d}_"
            f"{self.end:%Y-%m-%d}"
        )

        self.folder = (
            RAW / "summary_checkpoints" / range_name
        )
        self.folder.mkdir(parents=True, exist_ok=True)

    def request_page(self, symbol, page):
        params = {
            "symbol": symbol,
            "from": self.start.strftime("%Y/%m/%d"),
            "to": self.end.strftime("%Y/%m/%d"),
            "pageIndex": page,
            "pageSize": self.page_size
        }

        for attempt in range(5):
            try:
                result = self.client.get(
                    "/api/v3/data/securitiesSummary",
                    params
                )

                if not isinstance(result, dict):
                    raise ValueError("JSON khong hop le")

                msg = str(
                    result.get("msg") or ""
                ).strip().lower()

                data = result.get("data")

                if msg == "no content" and data in (None, []):
                    return {
                        "data": [],
                        "pagesCount": 0,
                        "no_content": True
                    }

                code = str(result.get("code", "0"))

                if code not in ("0", "200"):
                    raise ValueError(
                        f"{symbol}: SSI API {code}: "
                        f"{result.get('msg')}"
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
                    continue

                if status not in (429, 500, 502, 503, 504):
                    raise

                if attempt == 4:
                    raise

                time.sleep(min(60, 2 ** attempt + 2))

            except (
                requests.Timeout,
                requests.ConnectionError
            ):
                if attempt == 4:
                    raise

                time.sleep(min(60, 2 ** attempt + 2))

        raise RuntimeError("Vuot gioi han retry")

    def download_symbol(self, board, symbol):
        records = []
        page = 1
        max_pages = 100

        while page <= max_pages:
            result = self.request_page(symbol, page)

            data = result.get("data") or []

            if not isinstance(data, list):
                raise ValueError(
                    f"{symbol}: data khong phai list"
                )

            pages = result.get(
                "pagesCount",
                result.get("pageCount")
            )

            if pages is not None:
                pages = int(pages)

                if pages > max_pages:
                    raise ValueError(
                        f"{symbol}: vuot {max_pages} trang"
                    )

                if not data and pages > 0:
                    raise ValueError(
                        f"{symbol}: trang {page} rong bat thuong"
                    )

            records.extend(data)

            if pages is not None:
                if page >= pages:
                    break
            elif len(data) < self.page_size:
                break

            page += 1
            time.sleep(self.delay)

        if page > max_pages:
            raise RuntimeError("Chua tai het trang")

        if not records:
            return pd.DataFrame(columns=FIELDS)

        df = pd.DataFrame(records)

        # Mot so SDK dung ten truong khac
        aliases = {
            "priceChangePercent": "priceChangePercentage",
            "closePrice": "close"
        }

        for old, new in aliases.items():
            if old in df.columns and new not in df.columns:
                df = df.rename(columns={old: new})

        required = [c for c in FIELDS if c != "board"]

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
                f"{symbol}: sai ma chung khoan"
            )

        date_text = (
            df["tradingDate"].astype("string")
            .str.strip()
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


        # Chuyen cac truong so sang numeric
        for col in NUMERIC:
            df[col] = pd.to_numeric(
                df[col], errors="coerce"
            )

        # Cac truong bat buoc phai co gia tri
        required_numeric = [
            "close",
            "totalMatch",
            "totalMatchValue"
        ]

        missing_required = (
            df[required_numeric].isna().sum()
        )

        missing_required = missing_required[
            missing_required > 0
        ]

        if not missing_required.empty:
            raise ValueError(
                f"{symbol}: thieu truong bat buoc: "
                f"{missing_required.to_dict()}"
            )

        # Hai truong bien dong gia duoc phep thieu
        missing_change = df[
            ["priceChange", "priceChangePercentage"]
        ].isna()

        # Kiem tra truong hop chi thieu mot trong hai
        partial_missing = (
            missing_change["priceChange"]
            != missing_change["priceChangePercentage"]
        )

        if partial_missing.any():
            print(
                f"  CANH BAO {symbol}: "
                f"{int(partial_missing.sum())} dong "
                "chi thieu mot truong bien dong gia"
            )

        # Khong thay NaN bang 0
        missing_both = missing_change.all(axis=1)

        if missing_both.any():
            print(
                f"  {symbol}: "
                f"{int(missing_both.sum())} dong "
                "MISSING_PRICE_CHANGE"
            )

        # Du lieu thieu duoc giu nguyen
        # Market Breadth Engine se phan loai sau

        if (
            df["totalMatch"].lt(0).any()
            or df["totalMatchValue"].lt(0).any()
        ):
            raise ValueError(
                f"{symbol}: khoi luong/gia tri am"
            )

        if df.duplicated(KEYS).any():
            raise ValueError(
                f"{symbol}: trung ngay giao dich"
            )

        return df[FIELDS].sort_values(
            "tradingDate"
        ).reset_index(drop=True)

    def get_universe(self, limit_per_board):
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
        ][["board", "symbol"]]

        universe = universe.drop_duplicates()
        universe = universe.sort_values(
            ["board", "symbol"]
        )

        if limit_per_board is not None:
            universe = universe.groupby(
                "board", group_keys=False
            ).head(limit_per_board)

        return universe.reset_index(drop=True)

    def paths(self, board, symbol):
        folder = self.folder / board

        return (
            folder / f"{symbol}.csv",
            folder / f"{symbol}.done.json"
        )

    def checkpoint_valid(self, board, symbol):
        csv_path, done_path = self.paths(
            board, symbol
        )

        if not done_path.exists():
            return False

        try:
            info = json.loads(
                done_path.read_text(encoding="utf-8")
            )

            if info.get("status") != "SUCCESS":
                return False

            if not csv_path.exists():
                return False

            df = pd.read_csv(csv_path)

            return (
                len(df) > 0
                and len(df) == info.get("rows")
                and set(FIELDS).issubset(df.columns)
                and df["symbol"].astype(str).eq(symbol).all()
                and df["board"].astype(str).eq(board).all()
                and not df.duplicated(KEYS).any()
            )

        except (OSError, ValueError, KeyError, TypeError):
            return False

    def run(self, limit_per_board=3):
        universe = self.get_universe(limit_per_board)

        success = 0
        skipped = 0
        empty = 0
        failed = 0

        print("=== SUMMARY COLLECTION ===")
        print("Tong ma:", len(universe))

        for row in universe.itertuples(index=False):
            board = row.board
            symbol = row.symbol

            csv_path, done_path = self.paths(
                board, symbol
            )

            if self.checkpoint_valid(board, symbol):
                skipped += 1
                continue

            print(f"Dang lay {board} - {symbol}")

            try:
                df = self.download_symbol(
                    board, symbol
                )

                if df.empty:
                    empty += 1

                    save_json({
                        "status": "EMPTY",
                        "rows": 0,
                        "reason": "NO_API_DATA"
                    }, done_path)

                    print("  API khong co du lieu")
                else:
                    save_csv(df, csv_path)

                    save_json({
                        "status": "SUCCESS",
                        "rows": len(df)
                    }, done_path)

                    success += 1
                    print(f"  Thanh cong: {len(df)} dong")

            except Exception as exc:
                failed += 1
                print(f"  LOI {symbol}: {exc}")

                error_file = (
                    self.folder / board
                    / f"{symbol}.error.txt"
                )

                error_file.parent.mkdir(
                    parents=True, exist_ok=True
                )

                error_file.write_text(
                    str(exc), encoding="utf-8"
                )

            time.sleep(self.delay)

        print("\n=== COLLECTION SUMMARY ===")
        print("Moi thanh cong:", success)
        print("Da bo qua:", skipped)
        print("API khong co du lieu:", empty)
        print("Loi:", failed)

        return universe

    def export(self, universe):
        frames = []
        empty_symbols = []
        incomplete = []

        for row in universe.itertuples(index=False):
            board = row.board
            symbol = row.symbol

            csv_path, done_path = self.paths(
                board, symbol
            )

            if self.checkpoint_valid(board, symbol):
                frames.append(pd.read_csv(csv_path))
                continue

            if done_path.exists():
                info = json.loads(
                    done_path.read_text(encoding="utf-8")
                )

                if info.get("status") == "EMPTY":
                    empty_symbols.append((board, symbol))
                    continue

            incomplete.append((board, symbol))

        if incomplete:
            print(
                "\nChua hoan tat:",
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

        if result.duplicated(KEYS).any():
            raise ValueError(
                "Summary trung khoa khi tong hop"
            )

        output = (
            PROCESSED / "securities_summary_full.csv"
        )

        save_csv(
            result.sort_values(KEYS),
            output
        )

        print("\n=== EXPORT SUCCESS ===")
        print("Tong dong:", len(result))
        print("So ma co du lieu:", result["symbol"].nunique())
        print("So ngay:", result["tradingDate"].nunique())
        print("Ma EMPTY:", len(empty_symbols))
        print("File:", output)
