
import time
from pathlib import Path

import pandas as pd

from src.ssi_api import SSIClient


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"

BOARDS = ["HOSE", "HNX", "UPCOM"]

RAW_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


class MarketDataCollector:

    def __init__(self, delay=1.0):
        self.client = SSIClient()
        self.delay = delay

    def get_stock_universe(self):
        """Lấy danh sách cổ phiếu trên ba sàn."""

        all_securities = []

        for board in BOARDS:
            print(f"\nDang lay danh sach {board}...")

            result = self.client.get_securities(board)

            if isinstance(result, list):
                data = result
            elif isinstance(result, dict):
                data = result.get("data", [])
            else:
                raise ValueError(
                    f"Phan hoi danh sach {board} khong hop le"
                )

            if not isinstance(data, list):
                raise ValueError(
                    f"Du lieu danh sach {board} khong phai list"
                )

            for item in data:
                if isinstance(item, dict):
                    record = item.copy()
                    record["board"] = board
                    all_securities.append(record)

            print(f"{board}: {len(data)} ban ghi")

            time.sleep(self.delay)

        universe = pd.DataFrame(all_securities)

        if universe.empty:
            raise ValueError("Khong nhan duoc danh sach chung khoan")

        # Lưu danh sách gốc để kiểm tra, đối chiếu
        universe.to_csv(
            RAW_DIR / "securities_universe.csv",
            index=False,
            encoding="utf-8-sig"
        )

        # Phân loại theo trường thực tế SSI trả về
        if "stockType" not in universe.columns:
            raise ValueError(
                "API khong tra ve cot stockType. "
                "Can kiem tra schema truoc khi loc co phieu."
            )

        stock_type = (
            universe["stockType"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.lower()
        )

        stocks = universe.loc[
            stock_type.eq("stock")
        ].copy()

        stocks["symbol"] = (
            stocks["symbol"].astype(str)
            .str.strip().str.upper()
        )

        stocks = stocks[
            stocks["symbol"].str.fullmatch(
                r"[A-Z0-9]{3,10}", na=False
            )
        ]

        stocks = stocks.drop_duplicates(
            subset=["board", "symbol"]
        )

        stocks = stocks.sort_values(
            ["board", "symbol"]
        ).reset_index(drop=True)

        stocks.to_csv(
            PROCESSED_DIR / "stock_universe.csv",
            index=False,
            encoding="utf-8-sig"
        )

        print("\n=== THONG KE CO PHIEU ===")
        print(stocks.groupby("board").size())
        print("Tong so:", len(stocks))

        return stocks

    def get_ohlc_history(
        self, symbol, from_date, to_date, page_size=100
    ):
        """Lấy OHLCV lịch sử và tự động phân trang."""

        records = []

        for page in range(1, 21):
            result = self.client.get(
                "/api/v3/data/ohlc",
                {
                    "symbol": symbol,
                    "from": from_date,
                    "to": to_date,
                    "timeFrame": "1d",
                    "pageIndex": page,
                    "pageSize": page_size
                }
            )

            if isinstance(result, dict):
                data = result.get("data", [])
            elif isinstance(result, list):
                data = result
            else:
                raise ValueError(
                    f"Phan hoi OHLC khong hop le: {symbol}"
                )

            if not isinstance(data, list):
                raise ValueError(
                    f"Du lieu OHLC khong phai list: {symbol}"
                )

            if not data:
                break

            records.extend(data)

            if len(data) < page_size:
                break

            time.sleep(self.delay)

        else:
            raise RuntimeError(
                f"{symbol}: Vuot gioi han 20 trang"
            )

        return pd.DataFrame(records)

    def normalize_ohlc(self, df, board):
        """Chuẩn hóa dữ liệu OHLCV."""

        columns = [
            "symbol", "tradingDate", "open", "high",
            "low", "close", "volume", "value"
        ]

        if df.empty:
            return pd.DataFrame(
                columns=["board"] + columns
            )

        missing = set(columns) - set(df.columns)

        if missing:
            raise ValueError(
                f"Thieu cot OHLCV: {sorted(missing)}"
            )

        df = df[columns].copy()

        df["board"] = board

        df["tradingDate"] = pd.to_datetime(
            df["tradingDate"],
            format="%Y/%m/%d",
            errors="coerce"
        )

        numeric_columns = [
            "open", "high", "low",
            "close", "volume", "value"
        ]

        for col in numeric_columns:
            df[col] = pd.to_numeric(
                df[col], errors="coerce"
            )

        df = df.dropna(
            subset=[
                "tradingDate", "close", "volume"
            ]
        )

        df = df.drop_duplicates(
            subset=["board", "symbol", "tradingDate"]
        )

        return df.sort_values(
            ["board", "symbol", "tradingDate"]
        ).reset_index(drop=True)

    def collect(
        self,
        from_date,
        to_date,
        max_symbols_per_board=5
    ):
        """Thu thập và lưu dữ liệu lịch sử."""

        stocks = self.get_stock_universe()

        all_data = []
        errors = []

        for board in BOARDS:

            board_stocks = stocks[
                stocks["board"] == board
            ]

            if max_symbols_per_board is not None:
                board_stocks = board_stocks.head(
                    max_symbols_per_board
                )

            print(f"\n=== THU THAP {board} ===")

            for symbol in board_stocks["symbol"]:

                try:
                    print(f"Dang lay {symbol}...")

                    raw = self.get_ohlc_history(
                        symbol, from_date, to_date
                    )

                    clean = self.normalize_ohlc(
                        raw, board
                    )

                    if clean.empty:
                        errors.append({
                            "board": board,
                            "symbol": symbol,
                            "error": "Khong co du lieu"
                        })
                    else:
                        all_data.append(clean)

                        print(
                            f"  Thanh cong: {len(clean)} dong"
                        )

                except Exception as exc:
                    print(f"  Loi {symbol}: {exc}")

                    errors.append({
                        "board": board,
                        "symbol": symbol,
                        "error": str(exc)
                    })

                time.sleep(self.delay)

        if all_data:
            final_df = pd.concat(
                all_data, ignore_index=True
            )

            final_df = final_df.sort_values(
                ["board", "symbol", "tradingDate"]
            )

            output = (
                PROCESSED_DIR / "market_ohlcv.csv"
            )

            final_df.to_csv(
                output,
                index=False,
                encoding="utf-8-sig"
            )

            print(f"\nDa luu: {output}")
            print("Tong dong:", len(final_df))
            print(
                "So ma:",
                final_df["symbol"].nunique()
            )
        else:
            print("\nKhong thu thap duoc du lieu OHLCV")

        if errors:
            error_df = pd.DataFrame(errors)

            error_df.to_csv(
                PROCESSED_DIR / "collection_errors.csv",
                index=False,
                encoding="utf-8-sig"
            )

            print(
                f"So ma can kiem tra: {len(errors)}"
            )
        else:
            error_path = (
                PROCESSED_DIR / "collection_errors.csv"
            )
            if error_path.exists():
                error_path.unlink()

        return len(all_data), len(errors)
