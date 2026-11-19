from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

KEYS = ["board", "symbol", "tradingDate"]
BOARDS = ["HOSE", "HNX", "UPCOM"]


def read_csv(path):
    if not path.exists():
        raise FileNotFoundError(str(path))
    return pd.read_csv(path, dtype={
        "board": "string", "symbol": "string"
    })


def normalize_keys(df):
    df = df.copy()
    df["board"] = df["board"].str.strip().str.upper()
    df["symbol"] = df["symbol"].str.strip().str.upper()

    if "tradingDate" in df.columns:
        dates = (
            df["tradingDate"].astype("string")
            .str.replace("/", "-", regex=False)
            .str.slice(0, 10)
        )
        df["tradingDate"] = pd.to_datetime(
            dates, format="%Y-%m-%d", errors="raise"
        )
    return df


def unique_keys(df, name):
    if df.duplicated(KEYS).any():
        raise ValueError(f"{name}: trung khoa {KEYS}")


def build_panel():
    """Tao bang day du theo ma va ngay quan sat."""

    stocks = normalize_keys(
        read_csv(PROCESSED / "stock_universe.csv")
    )[["board", "symbol"]].drop_duplicates()

    stocks = stocks[stocks["board"].isin(BOARDS)]

    master = normalize_keys(
        read_csv(RAW / "masterdata.csv")
    )

    ohlcv = normalize_keys(
        read_csv(PROCESSED / "market_ohlcv_full.csv")
    )

    master = master[master["board"].isin(BOARDS)].copy()
    ohlcv = ohlcv[ohlcv["board"].isin(BOARDS)].copy()

    unique_keys(master, "Master Data")
    unique_keys(ohlcv, "OHLCV")

    # 1. Tao lich ngay co Master Data tren tung san
    calendar = (
        master[["board", "tradingDate"]]
        .drop_duplicates()
        .sort_values(["board", "tradingDate"])
        .reset_index(drop=True)
    )

    calendar["calendar_source"] = "MASTERDATA_OBSERVED"
    calendar["officially_verified"] = False

    calendar["previous_session"] = (
        calendar.groupby("board")["tradingDate"].shift(1)
    )

    calendar.to_csv(
        PROCESSED / "trading_calendar.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # 2. Tao luoi ma x ngay theo tung san
    panel = stocks.merge(
        calendar[["board", "tradingDate"]],
        on="board",
        how="inner",
        validate="many_to_many"
    )

    # 3. Kiem tra su hien dien cua Master Data
    master_cols = KEYS + ["refPrice", "ceiling", "floor"]

    panel = panel.merge(
        master[master_cols],
        on=KEYS,
        how="left",
        validate="one_to_one",
        indicator="master_merge"
    )

    panel["master_present"] = (
        panel["master_merge"] == "both"
    )
    panel = panel.drop(columns="master_merge")

    # 4. Ghep OHLCV, khong loai bo ma thieu du lieu
    ohlcv_cols = KEYS + [
        "open", "high", "low", "close", "volume", "value"
    ]

    panel = panel.merge(
        ohlcv[ohlcv_cols],
        on=KEYS,
        how="left",
        validate="one_to_one",
        indicator="ohlcv_merge"
    )

    panel["ohlcv_present"] = (
        panel["ohlcv_merge"] == "both"
    )
    panel = panel.drop(columns="ohlcv_merge")

    # 5. Chuan hoa cac truong so
    numeric = [
        "refPrice", "ceiling", "floor",
        "open", "high", "low", "close",
        "volume", "value"
    ]

    for col in numeric:
        panel[col] = pd.to_numeric(
            panel[col], errors="coerce"
        )

    return panel, calendar


def attach_corporate_actions(panel):
    """Gan co su kien doanh nghiep theo ngay GDKHQ."""

    panel = panel.copy()
    panel["has_corporate_action"] = False
    panel["corporate_action_title"] = ""
    panel["action_check_status"] = "NOT_CHECKED"

    coverage_file = RAW / "corporate_action_coverage.csv"
    actions_file = RAW / "corporate_actions.csv"

    if coverage_file.exists():
        checked = pd.read_csv(coverage_file)

        dates = pd.to_datetime(
            checked["tradingDate"], errors="coerce"
        )

        checked_dates = set(
            dates.loc[
                checked["action_api_checked"]
                .astype(str).str.lower().eq("true")
            ].dropna()
        )

        panel.loc[
            panel["tradingDate"].isin(checked_dates),
            "action_check_status"
        ] = "CHECKED"

    if not actions_file.exists():
        return panel

    actions = pd.read_csv(
        actions_file, dtype="string"
    )

    if actions.empty:
        return panel

    actions = actions.rename(
        columns={"exchange": "board"}
    )

    required = [
        "board", "symbol", "exrightDate", "eventTitle"
    ]

    if any(c not in actions.columns for c in required):
        raise ValueError("Corporate Actions thieu cot")

    actions["board"] = (
        actions["board"].str.strip().str.upper()
    )
    actions["symbol"] = (
        actions["symbol"].str.strip().str.upper()
    )

    actions["tradingDate"] = pd.to_datetime(
        actions["exrightDate"].str.replace(
            "/", "-", regex=False
        ),
        errors="coerce"
    )

    # Su kien chua co ngay GDKHQ khong duoc gan bua
    events = actions.dropna(
        subset=["tradingDate"]
    ).copy()

    if events.empty:
        return panel

    grouped = events.groupby(KEYS).agg(
        corporate_action_title=(
            "eventTitle",
            lambda s: " | ".join(
                sorted(set(s.dropna().astype(str)))
            )
        )
    ).reset_index()

    panel = panel.drop(
        columns="corporate_action_title"
    )

    panel = panel.merge(
        grouped,
        on=KEYS,
        how="left",
        validate="one_to_one"
    )

    panel["has_corporate_action"] = (
        panel["corporate_action_title"].notna()
    )

    panel["corporate_action_title"] = (
        panel["corporate_action_title"].fillna("")
    )

    return panel


def classify(panel):
    """Phan biet thieu du lieu va trang thai gia."""

    panel = panel.copy()

    # Mac dinh chua du co so xac dinh
    panel["market_status"] = "MISSING_MASTER"

    has_master = panel["master_present"]
    has_ohlcv = panel["ohlcv_present"]

    panel.loc[
        has_master & ~has_ohlcv,
        "market_status"
    ] = "MISSING_OHLCV"

    # Kiem tra gia va khoi luong
    valid = (
        has_master
        & has_ohlcv
        & panel["refPrice"].gt(0)
        & panel["close"].gt(0)
        & panel["volume"].ge(0)
        & panel["value"].ge(0)
        & panel["ceiling"].ge(panel["floor"])
        & panel["refPrice"].between(
            panel["floor"], panel["ceiling"]
        )
        & panel["close"].between(
            panel["floor"], panel["ceiling"]
        )
    )

    panel.loc[
        has_master & has_ohlcv,
        "market_status"
    ] = "DATA_ERROR"

    # Volume = 0 chua du chung minh khong giao dich
    panel.loc[
        valid & panel["volume"].eq(0),
        "market_status"
    ] = "ZERO_VOLUME_UNVERIFIED"

    traded = valid & panel["volume"].gt(0)

    panel.loc[
        traded & panel["close"].gt(panel["refPrice"]),
        "market_status"
    ] = "ADVANCE"

    panel.loc[
        traded & panel["close"].lt(panel["refPrice"]),
        "market_status"
    ] = "DECLINE"

    panel.loc[
        traded & panel["close"].eq(panel["refPrice"]),
        "market_status"
    ] = "UNCHANGED"

    panel["eligible"] = panel["market_status"].isin(
        ["ADVANCE", "DECLINE", "UNCHANGED"]
    )

    panel["return_pct"] = np.nan

    panel.loc[panel["eligible"], "return_pct"] = (
        panel.loc[panel["eligible"], "close"]
        / panel.loc[panel["eligible"], "refPrice"]
        - 1
    ) * 100

    return panel


def calculate_breadth(panel):
    """Tinh do rong theo ngay, san va toan thi truong."""

    statuses = [
        "ADVANCE", "DECLINE", "UNCHANGED",
        "MISSING_OHLCV", "MISSING_MASTER",
        "ZERO_VOLUME_UNVERIFIED", "DATA_ERROR"
    ]

    def aggregate(data, group_cols):
        counts = (
            data.groupby(
                group_cols + ["market_status"]
            )
            .size()
            .unstack(fill_value=0)
        )

        counts = counts.reindex(
            columns=statuses, fill_value=0
        ).reset_index()

        totals = data.groupby(group_cols).agg(
            universe_count=("symbol", "size"),
            master_count=("master_present", "sum"),
            eligible_count=("eligible", "sum"),
            average_return_pct=("return_pct", "mean"),
            median_return_pct=("return_pct", "median")
        ).reset_index()

        out = counts.merge(
            totals, on=group_cols, validate="one_to_one"
        )

        a = out["ADVANCE"]
        d = out["DECLINE"]

        out["net_breadth"] = a - d

        # A/D khong chia cho 0
        out["ad_ratio"] = (
            a / d.replace(0, np.nan)
        )

        out["ad_ratio_status"] = np.select(
            [
                d.gt(0),
                d.eq(0) & a.gt(0)
            ],
            [
                "DEFINED",
                "NO_DECLINERS"
            ],
            default="NO_ADVANCERS_OR_DECLINERS"
        )

        out["normalized_net_breadth_pct"] = (
            100 * out["net_breadth"]
            / out["eligible_count"].replace(0, np.nan)
        )

        # Ty le bao phu hai tang
        out["master_coverage_pct"] = (
            100 * out["master_count"]
            / out["universe_count"].replace(0, np.nan)
        )

        out["ohlcv_coverage_pct"] = (
            100 * out["eligible_count"]
            / out["master_count"].replace(0, np.nan)
        )

        out["total_coverage_pct"] = (
            100 * out["eligible_count"]
            / out["universe_count"].replace(0, np.nan)
        )

        # Nguong thu nghiem, khong phai chuan thong ke
        out["quality_flag"] = np.where(
            out["total_coverage_pct"] >= 95,
            "COVERAGE_OK_PROVISIONAL",
            "LOW_COVERAGE"
        )

        return out

    by_board = aggregate(
        panel, ["tradingDate", "board"]
    )

    # Tong hop bang cach dem lai cac ma, khong lay
    # trung binh A/D Ratio cua ba san
    total = panel.copy()
    total["board"] = "ALL"

    all_market = aggregate(
        total, ["tradingDate", "board"]
    )

    result = pd.concat(
        [by_board, all_market],
        ignore_index=True
    )

    return result.sort_values(
        ["tradingDate", "board"]
    )


def run():
    PROCESSED.mkdir(parents=True, exist_ok=True)

    print("=== MARKET BREADTH V2 ===")

    panel, calendar = build_panel()

    panel = attach_corporate_actions(panel)
    panel = classify(panel)

    breadth = calculate_breadth(panel)

    panel.to_csv(
        PROCESSED / "daily_stock_panel.csv",
        index=False,
        encoding="utf-8-sig"
    )

    breadth.to_csv(
        PROCESSED / "market_breadth_daily.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n=== CALENDAR ===")
    print(calendar.groupby("board").size())

    print("\n=== DATA STATUS ===")
    print(panel["market_status"].value_counts())

    print("\n=== CORPORATE ACTIONS ===")
    print(
        "Ban ghi co su kien:",
        int(panel["has_corporate_action"].sum())
    )
    print(panel["action_check_status"].value_counts())

    print("\n=== LATEST MARKET BREADTH ===")
    latest = breadth[
        breadth["tradingDate"]
        == breadth["tradingDate"].max()
    ]

    columns = [
        "board", "ADVANCE", "DECLINE", "UNCHANGED",
        "ad_ratio", "net_breadth",
        "total_coverage_pct", "quality_flag"
    ]

    print(latest[columns].to_string(index=False))
    print("\nHoan thanh Market Breadth V2.")


if __name__ == "__main__":
    run()
