
import numpy as np
import pandas as pd


KEYS = ["board", "symbol", "tradingDate"]
OFFICIAL_RETURN_METHOD = "current_reference_fallback"


def prepare_market_data(ohlcv, summary, masterdata=None):
    """Chuẩn hóa mã–phiên theo phương pháp chính thức current_reference_fallback.

    Ưu tiên tỷ lệ SSI; chỉ bù bằng priceChange/refPrice hữu hạn, refPrice > 0.
    close chỉ dùng chẩn đoán. return_pct không mặc nhiên là tổng lợi suất đầu tư.
    """

    ohlcv = ohlcv.copy()
    summary = summary.copy()

    # Chuẩn hóa tên sàn, mã và ngày
    inputs = [ohlcv, summary]
    if masterdata is not None:
        masterdata = masterdata[KEYS + ["refPrice"]].copy()
        inputs.append(masterdata)
    for df in inputs:
        for col in ("board", "symbol"):
            df[col] = df[col].astype("string").str.strip().str.upper()

        df["tradingDate"] = pd.to_datetime(
            df["tradingDate"], errors="coerce"
        ).dt.normalize()

        if df[KEYS].isna().any().any():
            raise ValueError("Có giá trị thiếu trong khóa ghép dữ liệu.")

        if df.duplicated(KEYS).any():
            raise ValueError("Có bản ghi trùng khóa trong dữ liệu SSI.")

    # OHLCV là nguồn chính cho giá và kiểm tra dữ liệu
    price = ohlcv[KEYS + ["close"]].copy()

    # Summary là nguồn chính cho % thay đổi và giá trị khớp lệnh
    detail = summary[
        KEYS + ["priceChange", "priceChangePercentage", "totalMatchValue"]
    ].copy()

    df = price.merge(
        detail,
        on=KEYS,
        how="left",
        validate="one_to_one",
        indicator=True
    )

    print("Kết quả ghép dữ liệu:")
    print(df["_merge"].value_counts())

    if (df["_merge"] != "both").any():
        raise ValueError("OHLCV và Summary chưa khớp hoàn toàn.")

    df = df.drop(columns="_merge")

    if masterdata is not None:
        df = df.merge(masterdata, on=KEYS, how="left", validate="one_to_one")
    else:
        df["refPrice"] = np.nan

    for col in ("close", "priceChange", "priceChangePercentage", "totalMatchValue", "refPrice"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df.loc[~np.isfinite(df[col]), col] = np.nan

    df = df.sort_values(["board", "symbol", "tradingDate"])
    df = add_return_diagnostics(df)

    # Phương pháp chính thức: current_reference_fallback.
    # Không bù bằng close/previous_close hoặc close/refPrice.
    df["return_pct"] = df[
        "priceChangePercentage"
    ].combine_first(df["reference_return_pct"])

    df["return_source"] = np.select(
        [
            df["priceChangePercentage"].notna(),
            df["priceChangePercentage"].isna()
            & df["reference_return_pct"].notna()
        ],
        ["SSI", "SSI_CHANGE_REFERENCE"],
        default="MISSING"
    )

    # Loại giá trị giao dịch âm; không tự động thay missing bằng 0
    df.loc[
        df["totalMatchValue"] < 0, "totalMatchValue"
    ] = np.nan

    # Xác định hướng thay đổi giá
    df["direction"] = np.select(
        [
            df["return_pct"] > 0,
            df["return_pct"] < 0,
            df["return_pct"] == 0
        ],
        ["UP", "DOWN", "FLAT"],
        default="UNKNOWN"
    )

    return df


def add_return_diagnostics(stock_data, threshold=0.1):
    """Tách kiểm tra tỷ lệ SSI khỏi chẩn đoán cơ sở giá close (đơn vị pp).

    priceChange/refPrice kiểm tra nhất quán các trường SSI, không phải
    kiểm chứng độc lập giá khớp lệnh. Không suy ngược refPrice từ tỷ lệ SSI.
    """
    df = stock_data.sort_values(KEYS).copy()
    ref = pd.to_numeric(df["refPrice"], errors="coerce")
    ref = ref.where(np.isfinite(ref) & ref.gt(0))
    df["reference_return_pct"] = df["priceChange"] / ref * 100
    df["reference_return_pct"] = df["reference_return_pct"].where(
        np.isfinite(df["reference_return_pct"])
    )
    df["close_reference_return_pct"] = (df["close"] / ref - 1) * 100
    previous = df.groupby(["board", "symbol"])["close"].shift(1)
    df["close_to_close_return_pct"] = (
        (df["close"] / previous.where(previous.gt(0)) - 1) * 100
    )
    df["return_difference"] = (
        df["priceChangePercentage"] - df["reference_return_pct"]
    ).abs()
    df["close_reference_difference"] = (
        df["priceChangePercentage"] - df["close_reference_return_pct"]
    ).abs()
    df["close_to_close_difference"] = (
        df["priceChangePercentage"] - df["close_to_close_return_pct"]
    ).abs()
    df["reference_source"] = np.where(ref.notna(), "SSI_MASTERDATA", "MISSING")
    df["return_validation_status"] = np.select(
        [
            df["priceChangePercentage"].isna(),
            ref.isna(),
            df["priceChange"].isna(),
            df["return_difference"].gt(threshold),
        ],
        ["MISSING_SSI_RETURN", "MISSING_REFERENCE", "MISSING_PRICE_CHANGE", "MISMATCH"],
        default="MATCH",
    )
    return df


def calculate_one_day(group):
    """Tính 7 chỉ báo đơn phiên ở Tầng 1 cho một sàn hoặc toàn thị trường."""

    valid = group[np.isfinite(group["return_pct"])]
    returns = valid["return_pct"]

    up = valid[valid["direction"] == "UP"]
    down = valid[valid["direction"] == "DOWN"]
    flat = valid[valid["direction"] == "FLAT"]

    n_up = len(up)
    n_down = len(down)
    n_flat = len(flat)
    n_valid = len(valid)

    net_advance = n_up - n_down

    net_breadth = (
        net_advance / n_valid * 100
        if n_valid > 0 else np.nan
    )

    ad_ratio = (
        n_up / n_down
        if n_down > 0 else np.nan
    )

    # Giá trị giao dịch của các cổ phiếu có lợi suất hợp lệ
    up_value = up["totalMatchValue"].sum(min_count=1) if n_up else 0.0
    down_value = down["totalMatchValue"].sum(min_count=1) if n_down else 0.0
    flat_value = flat["totalMatchValue"].sum(min_count=1) if n_flat else 0.0

    value_complete = valid["totalMatchValue"].notna().all()

    if not value_complete or n_valid == 0:
        up_value = down_value = flat_value = np.nan

    total_value = (
        up_value + down_value + flat_value
        if value_complete and n_valid > 0 else np.nan
    )

    ud_ratio = (
        up_value / down_value
        if pd.notna(down_value) and down_value > 0
        else np.nan
    )

    net_value_share = (
        (up_value - down_value) / total_value * 100
        if pd.notna(total_value) and total_value > 0
        else np.nan
    )

    return pd.Series({
        "n_total": len(group),
        "n_valid": n_valid,
        "n_up": n_up,
        "n_down": n_down,
        "n_flat": n_flat,
        "net_advance": net_advance,
        "net_breadth_pct": net_breadth,
        "median_return_pct": returns.median(),
        "ew_return_pct": returns.mean(),
        "ad_ratio": ad_ratio,
        "avg_absolute_return_pct": returns.abs().mean(),
        # Độ lệch chuẩn chéo của tập mã hợp lệ trong phiên, không annualize.
        "return_dispersion_pct": returns.std(ddof=0),
        "up_value": up_value,
        "down_value": down_value,
        "flat_value": flat_value,
        "up_down_value_ratio": ud_ratio,
        "net_trading_value_share": net_value_share,
        "coverage_pct": n_valid / len(group) * 100,
        "value_coverage_pct": (
            valid["totalMatchValue"].notna().mean() * 100
            if n_valid else np.nan
        )
    })


def calculate_market_indicators(stock_data):
    """Tính 9 chỉ báo Tầng 1 (8 chỉ báo cũ và Return Dispersion)."""

    frames = []

    # Tính riêng cho từng sàn
    for (board, date), group in stock_data.groupby(
        ["board", "tradingDate"], sort=True
    ):
        result = calculate_one_day(group).to_dict()
        result["board"] = board
        result["tradingDate"] = date
        frames.append(result)

    # Tính tổng hợp 3 sàn
    for date, group in stock_data.groupby("tradingDate", sort=True):
        result = calculate_one_day(group).to_dict()
        result["board"] = "ALL"
        result["tradingDate"] = date
        frames.append(result)

    daily = pd.DataFrame(frames)

    daily = daily.sort_values(
        ["board", "tradingDate"]
    ).reset_index(drop=True)

    # Chỉ báo thứ 7: Net Breadth MA5
    daily["net_breadth_ma5"] = (
        daily.groupby("board")["net_breadth_pct"]
        .transform(lambda x: x.rolling(
            window=5, min_periods=5
        ).mean())
    )

    # Chỉ báo thứ 8: Cumulative A/D Line
    daily["ad_line"] = (
        daily.groupby("board")["net_advance"].cumsum()
    )

    return daily
