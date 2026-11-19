
from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "processed"
INPUT_FILE = DATA_DIR / "market_ohlcv.csv"

KEYS = ["board", "symbol", "tradingDate"]
PRICES = ["open", "high", "low", "close"]


def run_quality_checks():
    """Bước 1: Kiểm tra chất lượng dữ liệu."""

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Khong tim thay file: {INPUT_FILE}"
        )

    df = pd.read_csv(
        INPUT_FILE,
        dtype={"board": str, "symbol": str}
    )

    required = KEYS + PRICES + ["volume", "value"]
    missing_cols = set(required) - set(df.columns)

    if missing_cols:
        raise ValueError(
            f"Thieu cot: {sorted(missing_cols)}"
        )

    # Chuẩn hóa kiểu dữ liệu
    for col in ["board", "symbol"]:
        df[col] = df[col].astype("string").str.strip()

    df["tradingDate"] = pd.to_datetime(
        df["tradingDate"], errors="coerce"
    ).dt.normalize()

    for col in PRICES + ["volume", "value"]:
        df[col] = pd.to_numeric(
            df[col], errors="coerce"
        )

    # Các điều kiện chất lượng cơ bản
    df["duplicate"] = df.duplicated(
        subset=KEYS, keep=False
    )

    df["missing_required"] = df[
        KEYS + PRICES + ["volume"]
    ].isna().any(axis=1)

    df["invalid_price"] = (
        (df[PRICES] <= 0).any(axis=1)
        | (df["high"] < df[["open", "close", "low"]].max(axis=1))
        | (df["low"] > df[["open", "close", "high"]].min(axis=1))
    )

    df["invalid_volume"] = df["volume"] < 0
    df["invalid_value"] = df["value"] < 0

    df["volume_value_conflict"] = (
        (df["volume"] == 0)
        & (df["value"] > 0)
    )

    # Chỉ số cảnh báo bất thường, không tự xóa dữ liệu
    df = df.sort_values(KEYS).reset_index(drop=True)

    group = df.groupby(
        ["board", "symbol"], dropna=False
    )

    df["previous_close"] = group["close"].shift(1)

    df["price_change_pct"] = (
        df["close"] / df["previous_close"] - 1
    ) * 100

    df["price_spike_warning"] = (
        df["price_change_pct"].abs() > 40
    )

    # Volume spike so với trung vị khối lượng dương
    positive_volume = df["volume"].where(
        df["volume"] > 0
    )

    df["median_volume"] = positive_volume.groupby(
        [df["board"], df["symbol"]]
    ).transform("median")

    df["observation_count"] = group[
        "tradingDate"
    ].transform("count")

    df["volume_spike_warning"] = (
        (df["observation_count"] >= 8)
        & (df["median_volume"] > 0)
        & (df["volume"] > 5 * df["median_volume"])
    )

    # Cờ lỗi nghiêm trọng
    critical_cols = [
        "duplicate",
        "missing_required",
        "invalid_price",
        "invalid_volume",
        "invalid_value",
        "volume_value_conflict"
    ]

    df["critical_error"] = df[
        critical_cols
    ].any(axis=1)

    # Ghi chi tiết mọi loại lỗi và cảnh báo
    issue_cols = critical_cols + [
        "price_spike_warning",
        "volume_spike_warning"
    ]

    issues = []

    for col in issue_cols:
        problem = df.loc[
            df[col], KEYS + [col]
        ].copy()

        problem["issue_type"] = col
        issues.append(
            problem[KEYS + ["issue_type"]]
        )

    issue_df = pd.concat(
        issues, ignore_index=True
    )

    issue_df.to_csv(
        DATA_DIR / "quality_issues.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # Thống kê chất lượng theo từng mã
    summary = df.groupby(
        ["board", "symbol"], dropna=False
    ).agg(
        observations=("tradingDate", "count"),
        first_date=("tradingDate", "min"),
        last_date=("tradingDate", "max"),
        critical_rows=("critical_error", "sum"),
        duplicate_rows=("duplicate", "sum"),
        missing_rows=("missing_required", "sum"),
        zero_volume_rows=(
            "volume",
            lambda s: int((s == 0).sum())
        ),
        price_spikes=("price_spike_warning", "sum"),
        volume_spikes=("volume_spike_warning", "sum")
    ).reset_index()

    summary.to_csv(
        DATA_DIR / "symbol_quality_summary.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n=== DATA QUALITY ===")
    print("Tong dong:", len(df))
    print("So ma:", df["symbol"].nunique())
    print("Dong loi nghiem trong:",
          int(df["critical_error"].sum()))
    print("So canh bao / loi:",
          len(issue_df))

    return df, summary


def run_breadth_eligibility(df):
    """Bước 2: Kiểm tra điều kiện Market Breadth."""

    df = df.copy()
    df = df.sort_values(KEYS).reset_index(drop=True)


    # Chuẩn hóa dữ liệu
    df["tradingDate"] = pd.to_datetime(
        df["tradingDate"]
    ).dt.normalize()

    df = df.sort_values(
        ["board", "symbol", "tradingDate"]
    ).reset_index(drop=True)

    # Xác định phiên trước trong lịch quan sát của từng sàn
    df["expected_previous_date"] = pd.NaT

    for board in df["board"].dropna().unique():

        mask = df["board"].eq(board)

        dates = sorted(
            pd.Timestamp(d)
            for d in df.loc[mask, "tradingDate"]
            .dropna().unique()
        )

        previous_map = {
            dates[i]: dates[i - 1]
            for i in range(1, len(dates))
        }

        df.loc[mask, "expected_previous_date"] = (
            df.loc[mask, "tradingDate"]
            .map(previous_map)
        )

    df["expected_previous_date"] = pd.to_datetime(
        df["expected_previous_date"]
    )

    # Lấy ngày và giá đóng cửa ở bản ghi trước của từng mã
    group = df.groupby(
        ["board", "symbol"], sort=False
    )

    df["previous_observed_date"] = (
        group["tradingDate"].shift(1)
    )

    df["previous_close"] = group["close"].shift(1)

    df["previous_critical_error"] = (
        group["critical_error"]
        .shift(1)
        .fillna(True)
        .astype(bool)
    )

    # Kiểm tra dữ liệu của hai phiên liên tiếp
    df["has_previous_session"] = (
        df["expected_previous_date"].notna()
        & (
            df["previous_observed_date"]
            == df["expected_previous_date"]
        )
    )

    # Điều kiện đủ để phân loại tăng/giảm/đứng giá
    df["eligible"] = (
        ~df["critical_error"]
        & ~df["previous_critical_error"]
        & df["has_previous_session"]
        & df["previous_close"].gt(0)
        & df["close"].gt(0)
        & df["volume"].gt(0)
    )

    # Chẩn đoán từng điều kiện
    print("\n=== ELIGIBILITY DIAGNOSTICS ===")
    print(
        "Co gia dong cua phien truoc:",
        int(df["previous_close"].notna().sum())
    )
    print(
        "Khop phien truoc:",
        int(df["has_previous_session"].sum())
    )
    print(
        "Khoi luong duong:",
        int(df["volume"].gt(0).sum())
    )
    print(
        "Du dieu kien:",
        int(df["eligible"].sum())
    )

    # Phân loại trạng thái
    df["breadth_status"] = "INSUFFICIENT_DATA"

    no_trade = (
        ~df["critical_error"]
        & df["volume"].eq(0)
    )

    df.loc[no_trade, "breadth_status"] = "NO_TRADE"

    df.loc[
        df["critical_error"],
        "breadth_status"
    ] = "DATA_ERROR"

    valid = df["eligible"]

    df.loc[
        valid & (df["close"] > df["previous_close"]),
        "breadth_status"
    ] = "ADVANCE"

    df.loc[
        valid & (df["close"] < df["previous_close"]),
        "breadth_status"
    ] = "DECLINE"

    df.loc[
        valid & (df["close"] == df["previous_close"]),
        "breadth_status"
    ] = "UNCHANGED"

    # Xuất kết quả theo từng mã và ngày
    output_cols = [
        "board", "symbol", "tradingDate",
        "previous_observed_date",
        "expected_previous_date",
        "previous_close", "close", "volume",
        "eligible", "breadth_status",
        "critical_error"
    ]

    df[output_cols].to_csv(
        DATA_DIR / "breadth_eligibility.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # Tổng hợp độ rộng thị trường theo ngày và sàn
    counts = pd.crosstab(
        [
            df["tradingDate"],
            df["board"]
        ],
        df["breadth_status"]
    )

    for status in [
        "ADVANCE", "DECLINE", "UNCHANGED",
        "NO_TRADE", "INSUFFICIENT_DATA",
        "DATA_ERROR"
    ]:
        if status not in counts.columns:
            counts[status] = 0

    counts = counts.reset_index()

    counts["AD_Ratio"] = (
        counts["ADVANCE"]
        / counts["DECLINE"].replace(0, np.nan)
    )

    counts["eligible_count"] = (
        counts["ADVANCE"]
        + counts["DECLINE"]
        + counts["UNCHANGED"]
    )

    counts.to_csv(
        DATA_DIR / "daily_breadth_preview.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n=== MARKET BREADTH ELIGIBILITY ===")
    print(df["breadth_status"].value_counts())
    print("\nDa luu breadth_eligibility.csv")
    print("Da luu daily_breadth_preview.csv")

    return df, counts
