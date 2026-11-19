"""EOD matched turnover by legacy ICB level 1 and SSI foreign net flow.

Missing observations are never interpreted as zero. Units are preserved from SSI.
"""
import numpy as np
import pandas as pd


# SSI's four-digit codes follow the legacy ten-industry ICB structure.
# https://research.ftserussell.com/products/downloads/icbstructure-eng.pdf
ICB_LEVEL1_LEGACY = {
    "0": ("0001", "Dầu khí"),
    "1": ("1000", "Nguyên vật liệu"),
    "2": ("2000", "Công nghiệp"),
    "3": ("3000", "Hàng tiêu dùng"),
    "4": ("4000", "Y tế"),
    "5": ("5000", "Dịch vụ tiêu dùng"),
    "6": ("6000", "Viễn thông"),
    "7": ("7000", "Tiện ích cộng đồng"),
    "8": ("8000", "Tài chính"),
    "9": ("9000", "Công nghệ thông tin"),
}
# Current industry identifiers. This is a taxonomy, not a crosswalk from SSI's
# legacy codes or an official current classification of individual companies.
# https://www.lseg.com/en/ftse-russell/industry-classification-benchmark-icb
ICB_LEVEL1_CURRENT = {
    "10": ("Technology", "Công nghệ"),
    "15": ("Telecommunications", "Viễn thông"),
    "20": ("Health Care", "Chăm sóc sức khỏe"),
    "30": ("Financials", "Tài chính"),
    "35": ("Real Estate", "Bất động sản"),
    "40": ("Consumer Discretionary", "Hàng tiêu dùng không thiết yếu"),
    "45": ("Consumer Staples", "Hàng tiêu dùng thiết yếu"),
    "50": ("Industrials", "Công nghiệp"),
    "55": ("Basic Materials", "Nguyên vật liệu cơ bản"),
    "60": ("Energy", "Năng lượng"),
    "65": ("Utilities", "Tiện ích"),
}
FOREIGN_FIELDS = {
    "totalForeignBuy": "foreign_buy_volume",
    "totalForeignSell": "foreign_sell_volume",
    "totalForeignBuyValue": "foreign_buy_value",
    "totalForeignSellValue": "foreign_sell_value",
}
KEYS = ["board", "symbol", "tradingDate"]


def normalize_foreign(frame):
    frame = frame.copy()
    for source, target in FOREIGN_FIELDS.items():
        raw = frame[source] if source in frame else pd.Series(pd.NA, index=frame.index)
        numeric = pd.to_numeric(raw, errors="coerce").astype(float)
        valid = np.isfinite(numeric) & numeric.ge(0)
        if target.endswith("volume"):
            valid &= numeric.eq(np.floor(numeric))
        missing = raw.isna() | raw.astype("string").str.strip().eq("").fillna(False)
        frame[target] = numeric.where(valid)
        frame[target + "_status"] = np.select([valid, missing], ["VALID", "MISSING"], default="INVALID")
    frame["foreign_net_value"] = frame.foreign_buy_value - frame.foreign_sell_value
    frame["foreign_net_volume"] = frame.foreign_buy_volume - frame.foreign_sell_volume
    return frame


def attach_legacy_icb_level1(frame, universe):
    """Interpret only the legacy SSI taxonomy; never imply current ICB membership."""
    mapping = universe[["symbol", "icbCode", "icbName"]].copy()
    if mapping.symbol.duplicated().any():
        raise ValueError("Ambiguous industry mapping for symbol")
    code = mapping.icbCode.astype("string").str.strip()
    valid = code.str.fullmatch(r"[0-9]{4}").fillna(False)
    mapping["icb_level1_code"] = code.str[0].map({k: v[0] for k, v in ICB_LEVEL1_LEGACY.items()}).where(valid, "UNKNOWN")
    mapping["icb_level1_name"] = code.str[0].map({k: v[1] for k, v in ICB_LEVEL1_LEGACY.items()}).where(valid, "Chưa xác định")
    result = frame.merge(mapping, on="symbol", how="left", validate="many_to_one")
    result["icb_level1_code"] = result.icb_level1_code.fillna("UNKNOWN")
    result["icb_level1_name"] = result.icb_level1_name.fillna("Chưa xác định")
    result["industry_mapping_source"] = "SSI_LEGACY_ICB_CURRENT_UNIVERSE_SNAPSHOT"
    result["icb_schema"] = "LEGACY_10_INDUSTRIES"
    return result


def aggregate_flows(stocks, by_industry=False):
    """Complete totals are null on partial coverage; observed totals remain explicit.

    Sector turnover share uses the full board/day, including UNKNOWN sectors.
    Foreign value sums use only records with both buy and sell value available.
    """
    if stocks.empty or stocks.duplicated(KEYS).any():
        raise ValueError("Stock observations must be nonempty and unique")
    if stocks.board.eq("ALL").any():
        raise ValueError("Input must contain individual boards only")
    expanded = pd.concat([stocks, stocks.assign(board="ALL")], ignore_index=True)
    groups = ["board", "tradingDate"]
    if by_industry:
        groups += ["icb_level1_code", "icb_level1_name"]
    rows = []
    for key, group in expanded.groupby(groups, dropna=False, sort=True):
        row = dict(zip(groups, key))
        row["n_stocks"] = n = len(group)
        turnover = pd.to_numeric(group.totalMatchValue, errors="coerce")
        turnover = turnover.where(np.isfinite(turnover) & turnover.ge(0))
        valid = turnover.notna()
        row["n_turnover_valid"] = int(valid.sum())
        row["turnover_coverage_pct"] = valid.mean() * 100
        row["observed_matched_value"] = turnover.sum(min_count=1)
        row["matched_value"] = row["observed_matched_value"] if valid.all() else np.nan
        for kind in ("value", "volume"):
            buy, sell = group["foreign_buy_" + kind], group["foreign_sell_" + kind]
            valid = buy.notna() & sell.notna()
            row["n_foreign_" + kind + "_valid"] = int(valid.sum())
            row["foreign_" + kind + "_coverage_pct"] = valid.mean() * 100
            for side, values in (("buy", buy), ("sell", sell), ("net", buy - sell)):
                name = "foreign_" + side + "_" + kind
                row["observed_" + name] = values.where(valid).sum(min_count=1)
                row[name] = row["observed_" + name] if valid.all() else np.nan
        row["n_icb_unknown"] = int(group.icb_level1_code.eq("UNKNOWN").sum())
        rows.append(row)
    result = pd.DataFrame(rows)
    if by_industry:
        denominators = aggregate_flows(stocks)[["board", "tradingDate", "matched_value"]].rename(
            columns={"matched_value": "scope_matched_value"})
        result = result.merge(denominators, on=["board", "tradingDate"], validate="many_to_one")
        result["turnover_share_pct"] = result.matched_value.div(
            result.scope_matched_value.where(result.scope_matched_value.gt(0))) * 100
    return result
