
from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
PROCESSED = DATA_DIR / "processed"
RAW = DATA_DIR / "raw"

KEYS = ["board", "symbol", "tradingDate"]


def read_data(path, required):
    """Đọc CSV và kiểm tra các cột bắt buộc."""

    if not path.exists():
        raise FileNotFoundError(
            f"Khong tim thay file: {path}"
        )

    df = pd.read_csv(
        path,
        dtype={"board": "string", "symbol": "string"}
    )

    missing = set(required) - set(df.columns)

    if missing:
        raise ValueError(
            f"{path.name} thieu cot: {sorted(missing)}"
        )

    df["board"] = (
        df["board"].str.strip().str.upper()
    )

    df["symbol"] = (
        df["symbol"].str.strip().str.upper()
    )


    if "tradingDate" in df.columns:

        # Chuyển về chuỗi và loại khoảng trắng
        raw_dates = (
            df["tradingDate"]
            .astype("string")
            .str.strip()
        )

        # Chuẩn hóa dấu phân cách
        normalized_dates = (
            raw_dates
            .str.replace("/", "-", regex=False)
            .str.slice(0, 10)
        )

        # Chuyển sang kiểu datetime
        parsed_dates = pd.to_datetime(
            normalized_dates,
            format="%Y-%m-%d",
            errors="coerce"
        )

        # In ra các giá trị ngày không hợp lệ
        invalid = parsed_dates.isna()

        if invalid.any():
            print("\nSo dong thieu ngay theo san:")
            print(
                df.loc[invalid]
                .groupby("board")
                .size()
            )

            print("\nTy le thieu ngay theo san (%):")
            missing_rate = (
                df.assign(missing_date=invalid)
                .groupby("board")["missing_date"]
                .mean() * 100
            )
            print(missing_rate.round(2))

            print(
                f"\n=== INVALID DATES: {path.name} ==="
            )

            print("So dong loi:", int(invalid.sum()))

            print(
                df.loc[
                    invalid, ["board", "symbol", "tradingDate"]
                ].head(20).to_string(index=False)
            )

            raise ValueError(
                f"{path.name}: co ngay giao dich khong hop le"
            )

        df["tradingDate"] = parsed_dates.dt.normalize()

    if df[["board", "symbol"]].isna().any().any():
        raise ValueError(
            f"{path.name}: thieu board hoac symbol"
        )

    return df


def check_duplicates(df, name):
    """Không ghép nếu khóa bị trùng."""

    duplicates = df.duplicated(
        subset=KEYS,
        keep=False
    )

    if duplicates.any():
        examples = df.loc[
            duplicates, KEYS
        ].head(10)

        raise ValueError(
            f"{name} co {duplicates.sum()} dong "
            f"trung khoa:\n{examples}"
        )


def merge_market_data():

    print("=== MARKET DATA MERGER ===")

    # 1. Đọc danh sách cổ phiếu
    stocks = read_data(
        PROCESSED / "stock_universe.csv",
        ["board", "symbol"]
    )

    stocks = stocks[
        ["board", "symbol"]
    ].drop_duplicates()

    print("So ma trong universe:", len(stocks))

    # 2. Đọc OHLCV
    ohlcv = read_data(
        PROCESSED / "market_ohlcv_full.csv",
        KEYS + [
            "open", "high", "low",
            "close", "volume", "value"
        ]
    )

    print("So dong OHLCV ban dau:", len(ohlcv))

    # 3. Lọc OHLCV theo danh sách cổ phiếu
    ohlcv = ohlcv.merge(
        stocks,
        on=["board", "symbol"],
        how="inner",
        validate="many_to_one"
    )

    print("So dong OHLCV sau loc:", len(ohlcv))

    if ohlcv.empty:
        raise ValueError(
            "Khong co OHLCV khop stock universe"
        )

    check_duplicates(ohlcv, "OHLCV")

    # 4. Đọc Master Data
    master = read_data(
        RAW / "masterdata.csv",
        KEYS + ["refPrice", "ceiling", "floor"]
    )

    print("So dong Master Data ban dau:", len(master))

    # 5. Lọc Master Data theo danh sách cổ phiếu
    master = master.merge(
        stocks,
        on=["board", "symbol"],
        how="inner",
        validate="many_to_one"
    )

    print("So dong Master Data sau loc:", len(master))

    check_duplicates(master, "Master Data")

    # 6. Chuẩn hóa dữ liệu số
    for col in ["open", "high", "low", "close",
                "volume", "value"]:
        ohlcv[col] = pd.to_numeric(
            ohlcv[col],
            errors="coerce"
        )

    for col in ["refPrice", "ceiling", "floor"]:
        master[col] = pd.to_numeric(
            master[col],
            errors="coerce"
        )

    # 7. Ghép OHLCV với Master Data
    merged = ohlcv.merge(
        master[
            KEYS + ["refPrice", "ceiling", "floor"]
        ],
        on=KEYS,
        how="left",
        validate="one_to_one",
        indicator=True
    )

    merged["master_matched"] = (
        merged["_merge"] == "both"
    )

    merged = merged.drop(columns=["_merge"])

    # 8. Kiểm tra điều kiện dữ liệu cơ bản
    merged["valid_price"] = (
        merged["close"].gt(0)
        & merged["refPrice"].gt(0)
        & merged["floor"].gt(0)
        & merged["ceiling"].ge(merged["floor"])
        & merged["refPrice"].between(
            merged["floor"], merged["ceiling"]
        )
        & merged["close"].between(
            merged["floor"], merged["ceiling"]
        )
    )

    merged["valid_volume"] = (
        merged["volume"].ge(0)
        & merged["volume"].notna()
    )

    # 9. Tính biến động giá với bản ghi hợp lệ
    valid = (
        merged["master_matched"]
        & merged["valid_price"]
        & merged["valid_volume"]
        & merged["volume"].gt(0)
    )

    merged["return_pct"] = np.nan

    merged.loc[valid, "return_pct"] = (
        (
            merged.loc[valid, "close"]
            / merged.loc[valid, "refPrice"]
            - 1
        ) * 100
    )

    # 10. Phân loại trạng thái sơ bộ
    merged["market_status"] = "DATA_ERROR"

    merged.loc[
        ~merged["master_matched"],
        "market_status"
    ] = "MISSING_REF"

    missing_price = (
        merged["master_matched"]
        & ~merged["valid_price"]
    )

    merged.loc[
        missing_price, "market_status"
    ] = "INVALID_PRICE"

    merged.loc[
        merged["master_matched"]
        & merged["valid_price"]
        & ~merged["valid_volume"],
        "market_status"
    ] = "INVALID_VOLUME"

    zero_volume = (
        merged["master_matched"]
        & merged["valid_price"]
        & merged["volume"].eq(0)
    )

    merged.loc[
        zero_volume, "market_status"
    ] = "NO_TRADE_CANDIDATE"

    merged.loc[
        valid & merged["close"].gt(merged["refPrice"]),
        "market_status"
    ] = "ADVANCE"

    merged.loc[
        valid & merged["close"].lt(merged["refPrice"]),
        "market_status"
    ] = "DECLINE"

    merged.loc[
        valid & merged["close"].eq(merged["refPrice"]),
        "market_status"
    ] = "UNCHANGED"

    # 11. Kiểm tra độ bao phủ giá tham chiếu
    coverage = merged.groupby(
        ["tradingDate", "board"]
    ).agg(
        ohlcv_rows=("symbol", "size"),
        matched_rows=("master_matched", "sum"),
        valid_returns=("return_pct", "count")
    ).reset_index()

    coverage["ref_coverage_pct"] = (
        coverage["matched_rows"]
        / coverage["ohlcv_rows"] * 100
    )

    coverage["return_coverage_pct"] = (
        coverage["valid_returns"]
        / coverage["ohlcv_rows"] * 100
    )

    # 12. Sắp xếp và xuất CSV
    merged = merged.sort_values(KEYS)

    PROCESSED.mkdir(
        parents=True, exist_ok=True
    )

    output = PROCESSED / "market_enriched.csv"

    merged.to_csv(
        output,
        index=False,
        encoding="utf-8-sig"
    )

    coverage.to_csv(
        PROCESSED / "masterdata_coverage.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # 13. Báo cáo kết quả
    print("\n=== MERGE RESULT ===")

    print("Tong dong:", len(merged))
    print(
        "Khop Master Data:",
        int(merged["master_matched"].sum())
    )
    print(
        "Thieu gia tham chieu:",
        int((~merged["master_matched"]).sum())
    )

    print("\n=== MARKET STATUS ===")
    print(merged["market_status"].value_counts())

    print("\n=== COVERAGE BY DATE & BOARD ===")
    print(coverage.tail(10).to_string(index=False))

    print("\nDa luu:", output)

    return merged, coverage
